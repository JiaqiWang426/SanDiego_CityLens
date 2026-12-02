"""Bounded pending conversation state used by the existing Agent graph.

Process-local memory, opaque IDs, revision checks, per-conversation locks and
30-minute expiry. No database writes or coordinate generation by a model.
"""
import asyncio
from dataclasses import dataclass,field
from datetime import datetime
import re
import time
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from ..census_addresses import census_street
from .diagnostics import LOGGER,log_failure,model_failure_code
from .location_models import (AddressCorrectionOutput,ChatResponse,InterpretationOutput)
from .models import Plan,QueryRequest,TimeRange
from .llm import ModelNotConfigured
from .dimensions import chat_preferences


# Unsupported topics a user may name explicitly (see models.UnsupportedDimension).
UNSUPPORTED_TOPICS=re.compile(r"\b(?:crimes?|criminal|safe|safety|dangerous|commut\w*|amenit\w*|develop\w*|rent\w*|rank\w*|categor\w*|status\w*)\b",re.I)
# A generic "what has been reported / what happened near X" question names no
# single dataset; it means every supported source.
GENERIC_REPORTS=re.compile(r"\b(?:reported|reports?|happen(?:ed|ing|s)?|going\s+on)\b",re.I)


def street_readings(id,formatted_address):
    """Street-address proposals parsed from a provider's formatted address
    ("4106 Sorrento Valley Blvd, San Diego, CA 92121, USA"); [] if not a
    conventional numbered street address. Tried as stated, then as San Diego."""
    from .location_models import AddressProposal
    from .user_locations import STREET_SUFFIXES,DIRECTION_WORDS
    parts=[p.strip() for p in formatted_address.split(',')]
    street=re.sub(r'\s+(?:#|ste\.?|suite|unit|apt\.?)\s*\S+$','',parts[0],flags=re.I) if parts else ''
    match=re.fullmatch(r'([1-9]\d{0,6})\s+(.+)',street)
    if not match or len(parts)<3:
        return []
    tokens=match[2].split()
    suffix=post=direction=None
    if len(tokens)>1 and tokens[-1].upper() in DIRECTION_WORDS:
        post=tokens.pop()
    if len(tokens)>1 and tokens[-1].upper().rstrip('.') in STREET_SUFFIXES:
        suffix=tokens.pop().rstrip('.')
    if len(tokens)>1 and tokens[0].upper() in DIRECTION_WORDS:
        direction=tokens.pop(0)
    if not tokens:
        return []
    city=parts[1]
    zip_match=re.search(r'\b(\d{5})\b',parts[2])
    readings=[]
    for c,z in [(city,zip_match[1] if zip_match else None),('San Diego',None)]:
        if c.upper() not in {'SAN DIEGO','LA JOLLA'}:
            continue
        proposal=AddressProposal(id=id,source_quote=parts[0],house_number=match[1],street_name=' '.join(tokens),
            street_suffix=suffix,direction=direction,post_direction=post,city=c,state='CA',postal_code=z,
            entity_type='street_address',location_text=parts[0])
        if proposal.model_dump() not in [r.model_dump() for r in readings]:
            readings.append(proposal)
    return readings


class LocationRejected(ValueError):
    """A deterministic location-validation rejection with a safe field/reason.

    The message is a fixed local string (never model or user text), so it may
    be shown to the user and logged."""
    def __init__(self,message,*,field,reason):
        super().__init__(message)
        self.field,self.reason=field,reason


def rejection_codes(stage,exc):
    """Structured, value-free diagnostics for a rejected interpretation."""
    from pydantic import ValidationError
    codes=['location_interpretation_rejected','rejected_stage:'+stage]
    if isinstance(exc,LocationRejected):
        codes+=['rejected_field:'+exc.field,'rejected_reason:'+exc.reason]
    elif isinstance(exc,ValidationError):
        # Field paths and error types only; input values are never included.
        for error in exc.errors(include_input=False,include_url=False)[:5]:
            codes.append('rejected_field:'+'.'.join(str(p) for p in error['loc'])+':'+error['type'])
    elif isinstance(exc,ValueError):
        text=str(exc)
        # Fixed local messages become slugs; anything quoting a value does not.
        codes.append('rejected_reason:'+('value_error' if re.search(r'[\'"0-9]',text) else
            re.sub(r'[^a-z0-9]+','_',text.lower()).strip('_')[:80]))
    return codes


@dataclass
class PendingRequest:
    id: str
    question: str
    preferences: list
    revision: int=1
    updated: float=field(default_factory=time.monotonic)
    lock: asyncio.Lock=field(default_factory=asyncio.Lock)
    stage: str='clarify'
    analysis_question: str=''
    source_text: str=''
    locations: list=field(default_factory=list)
    radius: float=800
    time_range: TimeRange | None=None
    plan: Plan | None=None
    candidates: dict=field(default_factory=dict)
    resolved: dict=field(default_factory=dict)
    reply: ChatResponse | None=None
    diagnostic_codes: list=field(default_factory=list)
    address_clarification: bool=False
    geocoding_diagnostics: dict=field(default_factory=dict)
    viewport_context: dict | None=None
    confirmation_policy: str='always'
    verified_locations: dict=field(default_factory=dict)
    selected_place_ids: dict=field(default_factory=dict)
    confirmation_edits: dict | None=None
    query_context: dict | None=None


class LocationConversations:
    def __init__(self,geocoder,ttl=1800,capacity=200):
        self.geocoder,self.ttl,self.capacity=geocoder,ttl,capacity
        self.pending={}

    def session(self,turn):
        now=time.monotonic()
        for key,value in list(self.pending.items()):
            if now-value.updated>self.ttl and not value.lock.locked():
                del self.pending[key]
        if turn.action=='ask':
            if not turn.message or not turn.message.strip():
                raise HTTPException(422,'A question is required')
            if len(self.pending)>=self.capacity:
                raise HTTPException(503,'Conversation capacity reached; try again later')
            session=PendingRequest('conversation_'+uuid4().hex,turn.message,list(turn.preferences),
                analysis_question=turn.message,source_text=turn.message,radius=turn.radius_meters,time_range=turn.time_range,
                confirmation_policy=turn.confirmation_policy)
            self.pending[session.id]=session
            return session
        session=self.pending.get(turn.conversation_id)
        if session is None:
            raise HTTPException(409,'No valid pending request; submit the full question again')
        return session

    def reply(self,session,status,message):
        return ChatResponse(status=status,message=message,conversation_id=session.id,revision=session.revision,
            original_question=session.question,locations=session.locations,candidates=session.candidates,
            resolved_locations=[session.resolved[a.id] for a in session.locations if a.id in session.resolved],radius_meters=session.radius,
            time_range=session.time_range,proposed_plan=session.plan,diagnostic_codes=session.diagnostic_codes,
            geocoding_diagnostics=session.geocoding_diagnostics,selected_place_ids=session.selected_place_ids,
            confirmation_edits=session.confirmation_edits)

    def check_addresses(self,proposals,source,repairs=None):
        repairs=[] if repairs is None else repairs
        if not 1<=len(proposals)<=2 or len({a.id for a in proposals})!=len(proposals):
            raise LocationRejected('Provide one or two distinct location references',field='locations',reason='location_count')
        if [a.id for a in proposals]!=['A','B'][:len(proposals)]:
            raise LocationRejected('Location identifiers must be A then B',field='locations',reason='location_ids')
        ready=True
        for address in proposals:
            field=lambda name:f'locations.{address.id}.{name}'
            if not address.source_quote or not address.source_quote.strip() or address.source_quote not in source:
                raise LocationRejected('Address interpretation lacks an exact user quote',field=field('source_quote'),reason='quote_not_in_user_text')
            from .user_locations import normalized_number_quote, coordinate_candidate
            if (address.entity_type == 'street_address' and normalized_number_quote(address.source_quote) != address.source_quote
                    and not re.search(r'\b(?:street address|address is)\b|\baddress\s*:',source,re.I)):
                # "One Miramar Street" may name a building. Treat it as a named
                # place; its numbered-street reading is offered only for confirmation.
                address.entity_type='building_or_poi'
                address.location_text=address.source_quote
            if address.entity_type != 'street_address':
                if address.location_text and address.location_text != address.source_quote:
                    raise LocationRejected('The original location expression must be preserved.',field=field('location_text'),reason='expression_changed')
                # A named place is searched by its original expression only.
                # Discard (never use) components a model invented for it.
                for name in ('house_number','street_name','street_suffix','direction','post_direction','postal_code'):
                    setattr(address,name,None)
                if address.entity_type == 'coordinates':coordinate_candidate(address)
                continue
            source_quote=normalized_number_quote(address.source_quote)
            if source_quote != address.source_quote and not re.search(r'\b(?:street address|address is)\b|\baddress\s*:',source,re.I):
                raise LocationRejected('A written-number expression may be a building name; classify it before assuming a house number.',
                    field=field('house_number'),reason='spelled_number_unclassified')
            if not address.house_number or not address.street_name:
                ready=False
                continue
            if (not re.fullmatch(r'[1-9][0-9]{0,6}',address.house_number)
                    or not re.match(r'\s*'+re.escape(address.house_number)+r'\b',source_quote)):
                raise LocationRejected('A positive house number must appear at the start of its quoted address',
                    field=field('house_number'),reason='house_number_not_in_quote')
            # Protect the actual name; suffix typo interpretation remains the LLM's
            # proposed edit, shown to the user before any geographic request.
            source_street=census_street(re.sub(r'^\s*'+re.escape(address.house_number)+r'\s+',
                '',source_quote.split(',')[0]))
            name=census_street(address.street_name)
            quote=source_street
            if not re.search(r'\b'+re.escape(name)+r'\b',quote):
                raise LocationRejected('Street name is not supported by the user quote',field=field('street_name'),reason='street_name_not_in_quote')
            # The user's quote is authoritative. A model sometimes adds a
            # direction the user never wrote ("4106 Sorrento Valley Blvd" ->
            # direction "S"). Drop such an unsupported component instead of
            # rejecting a valid address; a direction the user DID write stays.
            words=source_street.split()
            if address.direction and (not words or words[0]!=census_street(address.direction)):
                address.direction=None
                repairs.append(field('direction'))
            if address.post_direction and (len(words)<2 or words[-1]!=census_street(address.post_direction)):
                address.post_direction=None
                repairs.append(field('post_direction'))
            prefix=census_street(' '.join(x for x in [address.direction,address.street_name] if x))
            if not re.match(re.escape(prefix)+r'(?:\s|$)',source_street):
                raise LocationRejected('A direction or street-name component was added or discarded',
                    field=field('direction' if words and words[0] in {'N','S','E','W','NE','NW','SE','SW'} else 'street_name'),
                    reason='street_prefix_mismatch')
            remainder=source_street[len(prefix):].strip()
            if address.post_direction:
                post=census_street(address.post_direction)
                if not remainder or remainder.split()[-1]!=post:
                    raise LocationRejected('A post-direction was added or changed',field=field('post_direction'),reason='post_direction_mismatch')
                remainder=' '.join(remainder.split()[:-1])
            if bool(address.street_suffix)!=bool(remainder) or len(remainder.split())>1:
                raise LocationRejected('A suffix or meaningful address component was added or discarded',
                    field=field('street_suffix'),reason='street_suffix_mismatch')
            if (address.state or 'CA').upper()!='CA' or (address.city or 'San Diego').upper() not in {'SAN DIEGO','LA JOLLA'}:
                raise LocationRejected('Only San Diego or La Jolla, CA addresses are supported',field=field('city'),reason='unsupported_city')
            # San Diego is the application default. Another postal city changes
            # provider lookups, so it must come from the user, never from
            # branding such as "Axiom La Jolla" or a remembered neighborhood.
            city=' '.join((address.city or 'San Diego').split())
            if city.upper()!='SAN DIEGO' and not re.search(r'\b'+r'\s+'.join(map(re.escape,city.split()))+r'\b',source,re.I):
                raise LocationRejected('A non-default postal city must be supported by user text',field=field('city'),reason='city_not_in_user_text')
            if address.postal_code and not re.search(r'\b'+re.escape(address.postal_code)+r'\b',source):
                raise LocationRejected('A ZIP code must be supported by user text',field=field('postal_code'),reason='postal_code_not_in_user_text')
        return ready

    @staticmethod
    def can_auto_resolve(session):
        from .user_geocoding import interactive_street
        for address in session.locations:
            if address.entity_type != 'street_address':continue
            original=address.source_quote.split(',')[0]
            if interactive_street(original) != interactive_street(address.house_number+' '+address.street):
                return False
        return bool(session.locations)

    @staticmethod
    def apply_confirmation_edits(session,turn):
        if not turn.confirmation_edits:return
        if turn.action not in {'confirm','choose_candidates','select_manual_locations'}:
            raise HTTPException(422,'Scope edits require an explicit current-request confirmation.')
        from datetime import datetime,time,timedelta
        edits=turn.confirmation_edits
        if edits.start:
            session.time_range=TimeRange(start=datetime.combine(edits.start,time.min,ZoneInfo('America/Los_Angeles')),
                end=datetime.combine(edits.through+timedelta(days=1),time.min,ZoneInfo('America/Los_Angeles')))
        if edits.radius_meters is not None:session.radius=edits.radius_meters
        session.confirmation_edits=edits.model_dump(mode='json')

    async def interpret(self,agent,session,turn,correction=False):
        session.diagnostic_codes=[]
        defaulted=[]
        session.address_clarification=False
        stage='provider'
        try:
            if correction:
                raw=await asyncio.wait_for(agent.model.correct_locations(turn.message,session.locations),agent.settings.llm_timeout_seconds)
                stage='interpretation_schema'
                output=AddressCorrectionOutput.model_validate(raw.model_dump())
                if [a.id for a in output.locations]!=[a.id for a in session.locations]:
                    raise LocationRejected('Corrections must preserve existing location identifiers',field='locations',reason='correction_changed_ids')
            else:
                session.preferences=chat_preferences(session.analysis_question,session.preferences)
                defaults=dict(radius_meters=turn.radius_meters,time_range=turn.time_range.model_dump(mode='json') if turn.time_range else None,
                              preferences=session.preferences)
                raw=await asyncio.wait_for(agent.model.interpret_locations(session.analysis_question,defaults,
                    datetime.now(ZoneInfo('America/Los_Angeles')).isoformat()),agent.settings.llm_timeout_seconds)
                stage='interpretation_schema'
                output=InterpretationOutput.model_validate(raw.model_dump())
                stage='plan_validation'
                session.plan=Plan.model_validate(output.plan.model_dump())
                stage='time_range_validation'
                session.time_range=TimeRange.model_validate(output.time_range.model_dump()) if output.time_range else turn.time_range
                stage='scope_resolution'
                radius=output.radius_meters if output.radius_meters is not None else turn.radius_meters
                if not 0<=radius<=50000:
                    raise ValueError('Radius must be 0 through 50000 meters')
                session.radius=radius
                from .scope_resolution import resolve_scope
                # Quotes only mask place names from month detection; check_addresses
                # still verifies each quote against the user's text below.
                session.time_range, session.radius = resolve_scope(session.analysis_question, session.time_range, session.radius,
                    system_defaults=session.confirmation_policy == 'conditional',
                    location_quotes=[a.source_quote for a in output.locations if a.source_quote in session.source_text])
                if output.unsupported_filters:
                    session.stage='clarify'
                    return self.reply(session,'needs_clarification','These filters are unavailable and were not applied: '+', '.join(output.unsupported_filters)+'. Revise the question.')
                from .dimensions import mentioned_dimensions
                generic=(GENERIC_REPORTS.search(session.analysis_question) and not mentioned_dimensions(session.analysis_question)
                         and not UNSUPPORTED_TOPICS.search(session.analysis_question))
                if not session.plan.tools and (generic or set(session.plan.unsupported_dimensions)<={'unavailable_dimension'}):
                    # No dataset identified ('unavailable_dimension' is the
                    # planner's catch-all placeholder), or a generic "what has
                    # been reported" question the planner mapped to a topic the
                    # user never named. Topics the user DID name (crime, safety,
                    # ...) keep their existing honest "unavailable" result.
                    if generic:
                        # "What has been reported near X?" asks about every
                        # supported source: run both read-only counts.
                        session.plan=Plan(intent='location_summary',tools=['aggregate_traffic_collisions','count_service_requests'])
                        defaulted=['plan_defaulted:all_supported_datasets']
                    else:
                        session.stage='clarify'
                        session.diagnostic_codes=['dataset_clarification_required']
                        return self.reply(session,'needs_clarification',
                            'Which records should I look at: traffic collisions, Get It Done service requests, or both? '
                            'No geocoding or analysis has run yet.')
            stage='address_validation'
            repairs=[]
            ready=self.check_addresses(output.locations,session.source_text,repairs)
            # Informational: model-added components that were discarded.
            session.diagnostic_codes=['location_component_dropped:'+r for r in repairs]+defaulted
            for old in session.locations:
                if old.id in session.resolved:
                    session.verified_locations[old.display.casefold()] = session.resolved[old.id].model_dump(mode='json')
            session.locations=output.locations
            session.candidates={}
            session.resolved={}
            session.geocoding_diagnostics={}
            if output.clarification or not ready or not session.time_range:
                session.address_clarification=bool(session.time_range and session.plan and
                    (output.clarification or not ready))
                session.stage='clarify'
                return self.reply(session,'needs_clarification',output.clarification or
                    'Please provide a specific street number/name for each location and a time interval.')
            session.stage='confirm_addresses'
            return self.reply(session,'needs_confirmation',
                'Please confirm these proposed address interpretations and query conditions. Addresses have not yet been geographically verified.')
        except Exception as exc:
            session.stage='clarify'
            if stage=='provider':
                code=('openai_not_configured' if isinstance(exc,ModelNotConfigured) else
                    model_failure_code(exc,'location_interpretation',stage))
                log_failure(code,exc,stage=stage,secrets=(agent.settings.openai_api_key,))
                session.diagnostic_codes=[code]
                return self.reply(session,'error',
                    'The language-model interpretation failed. No geocoding or analysis ran. Check diagnostics and retry the full question.')
            # Stage, field and reason are value-free; see rejection_codes().
            session.diagnostic_codes=rejection_codes(stage,exc)
            log_failure('location_interpretation_rejected',exc,stage=stage,secrets=(agent.settings.openai_api_key,))
            LOGGER.warning('location_interpretation_rejected %s',' '.join(session.diagnostic_codes[1:]))
            detail={
                'address_validation':'I could not verify the location as written'+(f' ({exc})' if isinstance(exc,LocationRejected) else '')+'.',
                'interpretation_schema':'The interpretation of your question was malformed.',
                'plan_validation':'The requested analysis could not be mapped to a supported query.',
                'time_range_validation':'The requested time interval could not be validated.',
                'scope_resolution':'The requested time interval or radius is ambiguous or out of range.',
            }.get(stage,'The request could not be validated.')
            return self.reply(session,'needs_clarification',detail+' No geocoding or analysis ran. Please rephrase that part of the question.')

    async def discover_places(self,agent,session,failed_ids):
        """Automatic Google Places Text Search for unresolved building/POI names.

        Returns (found, codes, auto, errors). `found` holds browser-safe identity
        candidates for this response only (never session state). `auto` holds
        a single candidate that passed places.auto_selectable, used only in the
        development Places-analysis mode."""
        key=getattr(agent.settings,'google_places_api_key',None)
        dev=getattr(agent.settings,'dev_google_places_analysis',False)
        if not key:
            return {},[],{},set()
        from .places import discovery,places_query,auto_selectable
        found,codes,auto,errors={},[],{},set()
        for address in session.locations:
            if (address.id not in failed_ids or address.entity_type!='building_or_poi'
                    or address.id in session.selected_place_ids):
                continue
            query=places_query(address,session.source_text)
            try:
                result=await asyncio.to_thread(discovery.search,query,key,dev)
            except HTTPException as exc:
                codes.append(f'places_lookup_unavailable:{address.id}:{exc.status_code}')
                errors.add(address.id)
                continue
            codes.append(f'places_lookup:{address.id}:{len(result["candidates"])}_candidates'
                         +(f'_{result["excluded_outside_san_diego"]}_outside_san_diego' if result['excluded_outside_san_diego'] else ''))
            if not result['candidates']:
                continue
            found[address.id]=result
            pick=auto_selectable(result['candidates'],address,session.source_text) if dev else None
            if pick:
                auto[address.id]=(result['search_token'],pick['place_id'])
        return found,codes,auto,errors

    @staticmethod
    def place_texts(address,source_text):
        from .places import places_query
        return [places_query(address,source_text),address.location_text,address.source_quote]

    async def resolve_place(self,agent,address,record,*,confirmed,rule):
        """DEVELOPMENT MODE: turn a selected Google place into an analytical location.

        1. Its formatted street address through the independent resolver
           (Census, then SanGIS). 2. Otherwise its validated Google coordinates.
        Returns (GeocodedCandidate | None, diagnostic code). Never fabricates."""
        from .location_models import GeocodedCandidate
        from .models import Location
        provenance={'google_place_id':record['place_id'],'original_text':address.source_quote,
            'user_confirmed':confirmed,'selection_rule':rule,'development_google_places':True,
            'google_place_name':record['name'],'google_formatted_address':record['formatted_address']}
        for attempt in street_readings(address.id,record['formatted_address']):
            try:
                resolution=await asyncio.to_thread(self.geocoder.resolve,attempt)
            except Exception as exc:
                log_failure('interactive_geocoder_failed',exc,stage='places_address_geocoding')
                continue
            if resolution.status=='resolved' and len(resolution.candidates)==1 and not resolution.candidates[0].requires_confirmation:
                candidate=resolution.candidates[0]
                candidate.location=candidate.location.model_copy(update={'id':address.id})
                candidate.metadata={**candidate.metadata,**provenance,'address_source':'google_places_formatted_address',
                    'acceptance_rule':'single_independent_match_of_selected_place_address'}
                return candidate,f'places_resolved:{address.id}:independent_address'
        if record.get('point'):
            latitude,longitude=record['point']
            return GeocodedCandidate(candidate_id='gplace_'+uuid4().hex,
                matched_address=f"{record['name']}, {record['formatted_address']}",
                location=Location(id=address.id,label=record['name'],latitude=latitude,longitude=longitude),
                provider='Google Places (development only)',precision='google_place_point',
                metadata={**provenance,'coordinate_source':'google_places_dev','license_review_required':True,
                          'acceptance_rule':'development_google_coordinates'}),f'places_resolved:{address.id}:google_coordinates_dev'
        return None,f'places_unresolved:{address.id}:no_usable_coordinates'

    async def prepare(self,agent,session,turn):
        """Graph node: return a pending reply OR an authoritative pin request."""
        session.updated=time.monotonic()
        if turn.action!='ask' and turn.revision!=session.revision:
            raise HTTPException(409,'This proposal changed; use the latest confirmation revision')
        if session.stage in {'cancelled','complete'}:
            return {'conversation_reply':session.reply}
        self.apply_confirmation_edits(session,turn)
        if turn.action=='cancel':
            session.stage='cancelled'
            session.candidates={}
            session.resolved={}
            session.reply=self.reply(session,'cancelled','Request cancelled. No additional geocoding or analytical query will run.')
            return {'conversation_reply':session.reply}
        if turn.action in {'ask','correct','clarify'}:
            if not turn.message or not turn.message.strip():
                raise HTTPException(422,'A question or correction is required')
            if turn.action!='ask':
                session.revision+=1
                session.source_text+='\n'+turn.message
            address_correction=turn.action=='correct' or (turn.action=='clarify' and session.address_clarification)
            if turn.action=='clarify' and not address_correction:
                session.analysis_question+='\nClarification: '+turn.message
                # Keep established defaults if the clarification supplies no UI scope.
                turn=turn.model_copy(update={'time_range':session.time_range,'radius_meters':session.radius})
            reply=await self.interpret(agent,session,turn,correction=address_correction)
            if session.confirmation_policy == 'conditional' and reply.status == 'needs_confirmation' and self.can_auto_resolve(session):
                turn=turn.model_copy(update={'action':'confirm','revision':session.revision})
            else:
                return {'conversation_reply':reply}
        if turn.action=='select_manual_locations':
            if session.stage not in {'confirm_addresses','failed_geocoding','confirm_candidates','clarify'} or not session.plan or not session.time_range:
                raise HTTPException(409,'Establish the query scope before selecting locations.')
            required={a.id for a in session.locations}-set(session.resolved)
            if not required or set(turn.manual_points)!=required:
                raise HTTPException(422,'Explicitly select and confirm every unresolved location.')
            from .location_models import GeocodedCandidate
            from .models import Location
            from uuid import uuid4
            for key,point in turn.manual_points.items():
                session.resolved[key]=GeocodedCandidate(candidate_id='manual_'+uuid4().hex,
                    matched_address='User-selected point '+key,location=Location(id=key,latitude=point.latitude,longitude=point.longitude),
                    provider='User-selected point',precision='user_selected',metadata={
                        'coordinate_source':point.source,'user_confirmed':True,
                        'original_text':next(a.source_quote for a in session.locations if a.id==key)})
            session.candidates={}
        elif turn.action=='choose_place':
            from .places import discovery
            if session.stage not in {'failed_geocoding','confirm_candidates'} or not turn.place_choices:
                raise HTTPException(409,'No unresolved place search is awaiting selection.')
            dev=getattr(agent.settings,'dev_google_places_analysis',False)
            codes=[]
            for key,choice in turn.place_choices.items():
                original=next((a for a in session.locations if a.id==key),None)
                record=None if original is None else discovery.record(choice.search_token,choice.place_id,
                                                                     self.place_texts(original,session.source_text))
                if key not in {a.id for a in session.locations}-set(session.resolved) or record is None:
                    raise HTTPException(422,'Place selection is expired or does not belong to a fresh search.')
                session.selected_place_ids[key]=choice.place_id
                if dev:
                    candidate,code=await self.resolve_place(agent,original,record,confirmed=True,rule='user_selected')
                    codes.append(code)
                    if candidate is not None:
                        session.resolved[key]=candidate
                        session.candidates.pop(key,None)
            session.diagnostic_codes=[c for c in session.diagnostic_codes if not c.startswith(('places_resolved','places_unresolved'))]+codes
            if not dev or len(session.resolved)!=len(session.locations):
                session.stage='failed_geocoding';session.revision+=1
                return {'conversation_reply':self.reply(session,'geocoding_failed',
                    ('The selected place has no usable location for analysis: neither its address nor its Google location could be '
                     'verified. Enter its street address or pick the point on the map. No analysis has run yet.')
                    if dev and any(c.startswith('places_unresolved') for c in codes) else
                    'Place identity selected. Analytical coordinates still need an independent source. Enter an independently known street address, choose an independent candidate, or pick a point on the separate open map.')}
            # Every location resolved: continue into the existing verified analysis.
        elif turn.action=='confirm':
            if session.stage!='confirm_addresses':
                raise HTTPException(409,'No complete address proposal is awaiting confirmation')
            session.candidates={}
            session.resolved={}
            session.geocoding_diagnostics={}
            failures=[]
            for address in session.locations:
                try:
                    from .user_locations import analytical_candidate
                    from .user_geocoding import AddressResolution
                    from .location_models import GeocodedCandidate
                    reused=session.verified_locations.get(address.display.casefold())
                    if reused:
                        candidate=analytical_candidate(GeocodedCandidate.model_validate(reused),
                            allow_google_dev=getattr(agent.settings,'dev_google_places_analysis',False))
                        candidate.location=candidate.location.model_copy(update={'id':address.id})
                        candidate.metadata={**candidate.metadata,'reused_confirmed_location':True}
                        resolution=AddressResolution('resolved',[candidate],{'provider':candidate.provider})
                    else:
                        resolution=await asyncio.to_thread(self.geocoder.resolve,address)
                        resolution.candidates=[analytical_candidate(c) for c in resolution.candidates]
                except Exception as exc:
                    log_failure('interactive_geocoder_failed',exc,stage='interactive_geocoding')
                    failures.append(address.id+': provider_error')
                    continue
                session.geocoding_diagnostics[address.id]=resolution.metadata
                if resolution.status=='resolved':
                    if len(resolution.candidates)!=1 or resolution.candidates[0].requires_confirmation:
                        raise HTTPException(409,'The provider must return one unambiguous acceptable location.')
                    resolution.candidates[0].metadata['acceptance_rule']='single_independent_match_or_explicit_user_coordinates'
                    session.resolved[address.id]=resolution.candidates[0]
                elif resolution.status=='needs_confirmation':
                    session.candidates[address.id]=resolution.candidates
                else:
                    attempts=resolution.metadata.get('provider_attempts')
                    providers=(', '.join(a['provider']+' '+a['status'] for a in attempts) if attempts
                               else resolution.metadata.get('provider'))
                    if resolution.metadata.get('street_interpretation'):
                        providers=(providers+'; ' if providers else '')+('street reading “'+resolution.metadata['street_interpretation']+
                            '” '+str(resolution.metadata.get('street_interpretation_status')))
                    failures.append(address.id+': '+resolution.status+(' ('+providers+')' if providers else ''))
            places_codes=[]
            if failures:
                from .places import discovery
                names={a.id:a.display for a in session.locations}
                found,places_codes,auto,errors=await self.discover_places(agent,session,{f.split(':')[0] for f in failures})
                for key,(token,place_id) in auto.items():
                    address=next(a for a in session.locations if a.id==key)
                    record=discovery.record(token,place_id,self.place_texts(address,session.source_text))
                    if record is None:
                        continue
                    candidate,code=await self.resolve_place(agent,address,record,confirmed=False,
                                                           rule='single_san_diego_candidate_name_and_zip_match')
                    places_codes.append(code)
                    if candidate is not None:
                        session.resolved[key]=candidate
                        session.selected_place_ids[key]=place_id
                        found.pop(key,None)
                failures=[f for f in failures if f.split(':')[0] not in session.resolved]
            if failures:
                session.stage='failed_geocoding'
                session.revision+=1
                session.diagnostic_codes=['location_unresolved:'+f for f in failures]+places_codes
                failed={f.split(':')[0] for f in failures}
                missing=', '.join('“'+names.get(f.split(':')[0],f)+'”' for f in failures)
                dev=getattr(agent.settings,'dev_google_places_analysis',False)
                if found:
                    reply=self.reply(session,'geocoding_failed',
                        f'Census and SanGIS have no verified location for {missing}. Google Maps found the places listed below. '
                        +('Select the one you mean and I will run the analysis. '
                          if dev else 'Select the one you mean; its location for analysis still needs an independent source '
                                      '(its street address, or a point you pick on the map). ')
                        +'No analysis has run yet.')
                    reply.place_candidates=found
                    return {'conversation_reply':reply}
                searched={c.split(':')[1] for c in places_codes if c.startswith('places_lookup:')}
                if failed & errors:
                    text=(f'Census and SanGIS have no verified location for {missing}, and Google Places is unavailable right now '
                          '(provider error). You can type its street address or pick the point on the map. No analysis has run yet.')
                elif failed & searched:
                    text=(f'Census, SanGIS and Google Maps found no San Diego match for {missing}. Check the name, type its street '
                          'address, or pick the point on the map. No analysis has run yet.')
                else:
                    text=(f'I couldn’t find an independently verified location for {missing}. You can type its street address, '
                          'search Google Places to identify the place, or pick the point on the map. No analysis has run yet.')
                return {'conversation_reply':self.reply(session,'geocoding_failed',text)}
            session.diagnostic_codes=[c for c in session.diagnostic_codes if not c.startswith('places_')]+places_codes
            if session.candidates:
                session.stage='confirm_candidates'
                session.revision+=1
                return {'conversation_reply':self.reply(session,'needs_candidate_confirmation',
                    'A provider returned multiple or materially different locations. Explicitly choose and confirm a candidate for each unresolved location. Property or interpolated points are not verified apartment-unit positions.')}
        elif turn.action=='choose_candidates':
            if session.stage!='confirm_candidates' or set(turn.candidate_choices)!=set(session.candidates):
                raise HTTPException(409,'Select a candidate for every pending location')
            selected_locations={}
            for id,choices in session.candidates.items():
                selected=next((c for c in choices if c.candidate_id==turn.candidate_choices[id]),None)
                if selected is None:
                    raise HTTPException(422,'Candidate does not belong to this pending location')
                selected_locations[id]=selected
                from .user_locations import analytical_candidate
                analytical_candidate(selected)
                selected.requires_confirmation=False
                selected.metadata={**selected.metadata,'user_confirmed':True}
            session.resolved.update(selected_locations)
            session.candidates={}
        else:
            raise HTTPException(409,'Invalid confirmation state')
        if len(session.resolved)!=len(session.locations):
            raise HTTPException(409,'Every required location must be resolved')
        session.stage='executing'
        # Every location is now resolved; earlier "unresolved" codes are stale.
        session.diagnostic_codes=[c for c in session.diagnostic_codes if not c.startswith('location_unresolved:')]
        request=QueryRequest(question=session.analysis_question,locations=[session.resolved[a.id].location for a in session.locations],
            time_range=session.time_range,radius_meters=session.radius,preferences=session.preferences,conversation_id=session.id)
        return {'request':request,'confirmed_plan':session.plan}
