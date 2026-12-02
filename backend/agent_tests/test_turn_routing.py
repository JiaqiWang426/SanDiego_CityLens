"""P0 regressions: Sorrento Valley rejection, and new query vs follow-up vs
correction routing in one chat. Mock model, tools and geocoder; the Postgres
case uses the disposable session database (AGENT_TEST_DOCKER=1)."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from backend.agent.location_models import AddressProposal, ChatTurn, GeocodedCandidate, InterpretationOutput, RouteOutput
from backend.agent.models import Location, Plan
from backend.agent.settings import Settings
from backend.agent.sessions import SessionStore
from backend.agent.user_geocoding import AddressResolution
from backend.agent.workflow import Agent
from backend.agent_tests.helpers import FakeModel, FakeTools
from backend.agent_tests.test_integration import isolated_db  # noqa: F401
from backend.agent_tests.test_sessions import patch as followup_patch, run, session_db  # noqa: F401

SORRENTO = ('Count Get It Done service requests within 800 meters of 4106 Sorrento Valley Blvd, '
            'San Diego, CA 92121, during March 2026.')
REGENTS = 'What has been reported near Regents La Jolla?'
REGENTS_RD = 'Count traffic collisions near 9237 Regents Rd in 2026.'
MARCH = dict(start='2026-03-01T00:00:00-08:00', end='2026-04-01T00:00:00-07:00', calendar_timezone='America/Los_Angeles')


def street(quote, number, name, suffix, **extra):
    return AddressProposal(id='A', source_quote=quote, house_number=number, street_name=name, street_suffix=suffix,
                           direction=extra.pop('direction', None), city='San Diego', state='CA', **extra)


def interpretation(location, plan, time_range=None, clarification=None):
    return InterpretationOutput.model_validate(dict(locations=[location.model_dump()], time_range=time_range,
        radius_meters=None, plan=plan.model_dump(), clarification=clarification, unsupported_filters=[]))


def outputs(regents_clarification=None):
    return {
        # Live model behavior reproduced: it invents direction "S" for this address.
        SORRENTO: interpretation(street('4106 Sorrento Valley Blvd', '4106', 'Sorrento Valley', 'Blvd',
                                        direction='S', postal_code='92121'),
                                 Plan(intent='location_summary', tools=['count_service_requests']), MARCH),
        REGENTS: interpretation(AddressProposal(id='A', source_quote='Regents La Jolla', location_text='Regents La Jolla',
                                                entity_type='building_or_poi', house_number=None, street_name=None,
                                                street_suffix=None, direction=None, city='San Diego', state='CA'),
                                Plan(intent='location_summary', tools=['count_service_requests']),
                                clarification=regents_clarification),
        REGENTS_RD: interpretation(street('9237 Regents Rd', '9237', 'Regents', 'Rd'),
                                   Plan(intent='location_summary', tools=['aggregate_traffic_collisions'])),
    }


class ScriptedModel(FakeModel):
    def __init__(self, interpretations, routes=()):
        super().__init__()
        self.interpretations, self.routes = interpretations, list(routes)
        self.interpreted, self.classified, self.corrections = [], [], 0
        self.followup = AsyncMock(side_effect=AssertionError('follow-up must not run'))

    async def interpret_locations(self, question, defaults, reference_time):
        self.interpreted.append(question)
        return self.interpretations[question].model_copy(deep=True)

    async def correct_locations(self, message, current):
        self.corrections += 1
        from backend.agent.location_models import AddressCorrectionOutput
        return AddressCorrectionOutput(locations=[street('9253 Regents Rd', '9253', 'Regents', 'Rd')], clarification=None)

    async def classify_turn(self, message, state):
        self.classified.append((message, state['allowed_operations']))
        route = self.routes.pop(0)
        if isinstance(route, Exception):
            raise route
        return route


class PlaceGeocoder:
    """Regents La Jolla has no independent match unless told otherwise."""
    def __init__(self, regents='no_match'):
        self.regents, self.calls = regents, []

    def resolve(self, address):
        self.calls.append(address.model_copy())
        status = self.regents if address.entity_type == 'building_or_poi' else 'resolved'
        latitude = 32.90 if 'Sorrento' in address.display else 32.86
        candidate = GeocodedCandidate(candidate_id='c_' + address.id + str(len(self.calls)), matched_address=address.display,
            location=Location(id=address.id, label=address.display, latitude=latitude, longitude=-117.22),
            requires_confirmation=status == 'needs_confirmation')
        return AddressResolution(status, [candidate] if status in {'resolved', 'needs_confirmation'} else [])


def make(routes=(), regents='no_match', regents_clarification=None):
    return Agent(ScriptedModel(outputs(regents_clarification), routes), FakeTools(), Settings(),
                 geocoder=PlaceGeocoder(regents))


def message(text, after=None):
    return ChatTurn(action='message', message=text, confirmation_policy='conditional',
                    conversation_id=after.conversation_id if after else None, revision=after.revision if after else None)


NEW_SORRENTO = RouteOutput(operation='new_query', target_location_id=None, evidence_quote='4106 Sorrento Valley Blvd')


def test_problem1_exact_input_completes_in_a_new_conversation():
    current = make()
    reply = asyncio.run(current.chat(message(SORRENTO)))
    assert reply.status == 'complete', reply.diagnostic_codes
    assert reply.operation == 'new_query' and current.model.classified == []  # no prior state: no classifier
    assert 'location_component_dropped:locations.A.direction' in reply.diagnostic_codes
    assert current.conversations.geocoder.calls[0].direction is None  # the invented "S" never reaches the geocoder
    call = current.tools.calls[0]
    assert call.name == 'count_service_requests' and call.radius_meters == 800
    assert (call.time_range.start.isoformat(), call.time_range.end.isoformat()) == (MARCH['start'], MARCH['end'])


def test_rejection_reports_stage_and_field_not_a_generic_message():
    current = make()
    bad = outputs()[SORRENTO].model_copy(deep=True)
    bad.locations[0].street_name = 'Sorrento Mesa'  # not in the user's quote
    current.model.interpretations[SORRENTO] = bad
    reply = asyncio.run(current.chat(message(SORRENTO)))
    assert reply.status == 'needs_clarification' and not current.tools.calls and not current.conversations.geocoder.calls
    assert reply.diagnostic_codes == ['location_interpretation_rejected', 'rejected_stage:address_validation',
                                      'rejected_field:locations.A.street_name', 'rejected_reason:street_name_not_in_quote']
    assert 'Street name is not supported by the user quote' in reply.message


@pytest.mark.parametrize('first_state,kwargs,first_question,allowed', [
    ('complete', {}, REGENTS_RD, ['new_query', 'followup']),
    ('geocoding_failed', {}, REGENTS, ['new_query', 'correction']),
    ('needs_candidate_confirmation', {'regents': 'needs_confirmation'}, REGENTS, ['new_query', 'correction']),
    ('needs_clarification', {'regents_clarification': 'Which dataset do you mean?'}, REGENTS,
     ['new_query', 'correction', 'clarification']),
])
def test_complete_new_question_starts_an_independent_query(first_state, kwargs, first_question, allowed):
    async def scenario():
        current = make([NEW_SORRENTO], **kwargs)
        first = await current.chat(message(first_question))
        assert first.status == ('complete' if first_state == 'complete' else first_state)
        before = first.model_dump()
        calls_before = len(current.tools.calls)
        second = await current.chat(message(SORRENTO, first))
        assert current.model.classified == [(SORRENTO, allowed)]
        assert second.status == 'complete' and second.operation == 'new_query'
        assert current.model.corrections == 0 and not current.model.followup.called
        assert current.model.interpreted == [first_question, SORRENTO]
        assert second.conversation_id != first.conversation_id
        new_calls = current.tools.calls[calls_before:]
        assert [c.name for c in new_calls] == ['count_service_requests']
        assert new_calls[0].location.latitude == 32.90 and new_calls[0].time_range.start.month == 3
        assert first.model_dump() == before  # the earlier answer is not overwritten
    asyncio.run(scenario())


def test_location_correction_is_deterministic_and_keeps_scope():
    async def scenario():
        current = make()
        failed = await current.chat(message(REGENTS))
        assert failed.status == 'geocoding_failed'
        fixed = await current.chat(message('A should be 9253 Regents Rd', failed))
        assert current.model.classified == [] and current.model.corrections == 1
        assert fixed.operation == 'correction' and fixed.conversation_id == failed.conversation_id
        assert fixed.status == 'complete' and fixed.time_range == failed.time_range
    asyncio.run(scenario())


def test_followup_after_completed_analysis_changes_only_named_constraint():
    async def scenario():
        current = make([RouteOutput(operation='followup', target_location_id=None, evidence_quote=None)])
        done = await current.chat(message(REGENTS_RD))
        current.model.followup = AsyncMock(return_value=followup_patch(
            Plan(intent='location_summary', tools=['aggregate_traffic_collisions']),
            radius_meters=400, radius_quote='within 400 meters'))
        reply = await current.chat(message('Now within 400 meters', done))
        assert reply.operation == 'followup' and reply.status == 'complete' and reply.radius_meters == 400
        assert reply.time_range == done.time_range and current.model.interpreted == [REGENTS_RD]
    asyncio.run(scenario())


@pytest.mark.parametrize('route', [
    RouteOutput(operation='new_query', target_location_id=None, evidence_quote='Somewhere not in the message'),
    RouteOutput(operation='ambiguous', target_location_id=None, evidence_quote=None),
    RouteOutput(operation='followup', target_location_id=None, evidence_quote=None),  # not allowed while pending
    TimeoutError()])
def test_unvalidated_routing_offers_a_choice_and_changes_nothing(route):
    async def scenario():
        current = make([route])
        failed = await current.chat(message(REGENTS))
        pending = current.conversations.pending[failed.conversation_id]
        state = (pending.stage, pending.revision, list(pending.locations))
        choice = await current.chat(message('Sorrento Valley then', failed))
        assert choice.status == 'needs_clarification' and choice.routing_choices == ['new_query', 'correction']
        assert choice.diagnostic_codes[0].startswith('routing_ambiguous:')
        assert (pending.stage, pending.revision, list(pending.locations)) == state
        assert current.model.interpreted == [REGENTS] and current.model.corrections == 0 and not current.tools.calls
        # The user's explicit choice is honored without re-classification.
        explicit = await current.chat(ChatTurn(action='ask', operation='new_query', message=SORRENTO,
            conversation_id=failed.conversation_id, confirmation_policy='conditional'))
        assert explicit.status == 'complete' and current.model.interpreted == [REGENTS, SORRENTO]
    asyncio.run(scenario())


def test_postgres_session_routes_new_query_followup_and_keeps_history(session_db):
    async def scenario():
        store = SessionStore(session_db[2])
        await store.open()
        try:
            session_id = (await store.create())['session_id']
            current = make([NEW_SORRENTO, RouteOutput(operation='followup', target_location_id=None, evidence_quote=None)])

            def turn(text):
                return ChatTurn(action='message', message=text, confirmation_policy='conditional', session_id=session_id)
            failed = await store.turn(session_id, 'chat', turn(REGENTS), current)
            assert failed['status'] == 'geocoding_failed' and failed['operation'] == 'new_query'
            new = await store.turn(session_id, 'chat', turn(SORRENTO), current)
            assert new['status'] == 'complete' and new['operation'] == 'new_query', new['diagnostic_codes']
            assert current.model.corrections == 0
            current.model.followup = AsyncMock(return_value=followup_patch(
                Plan(intent='location_summary', tools=['count_service_requests']),
                radius_meters=400, radius_quote='within 400 meters'))
            follow = await store.turn(session_id, 'chat', turn('Now within 400 meters'), current)
            assert follow['operation'] == 'followup' and follow['radius_meters'] == 400
            assert follow['time_range']['start'].startswith('2026-03-01')
            saved = await store.retrieve(session_id, current)
            assert [m['content'] for m in saved['messages'] if m['role'] == 'user'] == [REGENTS, SORRENTO, 'Now within 400 meters']
            assert [m['response']['operation'] for m in saved['messages'] if m['role'] == 'assistant'] == ['new_query', 'new_query', 'followup']
            assert saved['query_context']['request']['locations'][0]['latitude'] == 32.90
            assert saved['query_context']['request']['radius_meters'] == 400
            await store.delete(session_id)
        finally:
            await store.close()
    run(scenario())


class NoDatasetModel(ScriptedModel):
    """The live planner often returns no tools plus the catch-all placeholder."""
    async def interpret_locations(self, question, defaults, reference_time):
        self.interpreted.append(question)
        tools = ['count_service_requests'] if 'Clarification:' in question else []
        return interpretation(street('9237 Regents Rd', '9237', 'Regents', 'Rd'),
            Plan(intent='location_summary', tools=tools) if tools else
            Plan(intent='unsupported_dimension', tools=[], unsupported_dimensions=['unavailable_dimension']))


def test_generic_reported_question_uses_every_supported_dataset():
    current = Agent(NoDatasetModel({}), FakeTools(), Settings(), geocoder=PlaceGeocoder())
    reply = asyncio.run(current.chat(message('What has been reported near 9237 Regents Rd in 2026?')))
    assert reply.status == 'complete' and 'plan_defaulted:all_supported_datasets' in reply.diagnostic_codes
    assert [c.name for c in current.tools.calls] == ['aggregate_traffic_collisions', 'count_service_requests']


def test_question_without_a_dataset_asks_before_geocoding_then_clarification_resumes():
    async def scenario():
        current = Agent(NoDatasetModel({}, [RouteOutput(operation='clarification', target_location_id=None, evidence_quote=None)]),
                        FakeTools(), Settings(), geocoder=PlaceGeocoder())
        asked = await current.chat(message('Tell me about 9237 Regents Rd.'))
        assert asked.status == 'needs_clarification' and asked.diagnostic_codes == ['dataset_clarification_required']
        assert 'traffic collisions, Get It Done service requests, or both' in asked.message
        assert not current.conversations.geocoder.calls and not current.tools.calls
        answered = await current.chat(message('Service requests', asked))
        assert current.model.classified[0][1] == ['new_query', 'clarification']
        assert answered.operation == 'clarification' and answered.status == 'complete'
        assert [c.name for c in current.tools.calls] == ['count_service_requests']
    asyncio.run(scenario())


# ---- Automatic Google Places discovery (mocked network; real search tokens) ----
PLACES_PAYLOAD = {'places': [{'id': 'ChIJregents', 'displayName': {'text': 'Regents La Jolla'},
    'formattedAddress': '9253 Regents Rd, La Jolla, CA 92037, USA', 'googleMapsUri': 'https://maps.google.com/?cid=1',
    'attributions': []}]}


@pytest.fixture
def places(monkeypatch):
    from backend.agent.places import PlacesDiscovery
    calls = []

    def search(self, text, key, with_location=False):
        calls.append((text, key))
        return self.present(PLACES_PAYLOAD, text, with_location)
    monkeypatch.setattr(PlacesDiscovery, 'search', search)
    return calls


def places_agent(routes=()):
    return Agent(ScriptedModel(outputs(), routes), FakeTools(), Settings(google_places_api_key='server-only-test-key'),
                 geocoder=PlaceGeocoder())


def test_unresolved_building_triggers_automatic_places_lookup_identity_only(places):
    reply = asyncio.run(places_agent().chat(message(REGENTS)))
    assert places == [('Regents La Jolla', 'server-only-test-key')]
    assert reply.status == 'geocoding_failed' and 'Google Maps found the places listed below' in reply.message
    found = reply.place_candidates['A']
    assert [c['formatted_address'] for c in found['candidates']] == ['9253 Regents Rd, La Jolla, CA 92037, USA']
    assert 'places_lookup:A:1_candidates' in reply.diagnostic_codes
    text = json.dumps(found)
    assert not any(k in text for k in ('latitude', 'longitude', '"location"', 'viewport', 'server-only-test-key'))


def test_places_choice_from_automatic_lookup_keeps_scope_and_needs_independent_coordinates(places):
    async def scenario():
        current = places_agent()
        failed = await current.chat(message(REGENTS))
        choice = failed.place_candidates['A']
        chosen = await current.chat(ChatTurn(action='choose_place', conversation_id=failed.conversation_id, revision=failed.revision,
            confirmation_policy='conditional', place_choices={'A': {'place_id': choice['candidates'][0]['place_id'],
                                                                    'search_token': choice['search_token']}}))
        assert chosen.status == 'geocoding_failed' and chosen.selected_place_ids == {'A': 'ChIJregents'}
        assert chosen.time_range == failed.time_range and not chosen.resolved_locations and not current.tools.calls
        # The user then supplies an independently geocodable street address.
        fixed = await current.chat(message('A should be 9253 Regents Rd', chosen))
        assert fixed.status == 'complete' and fixed.time_range == failed.time_range
        assert fixed.resolved_locations[0].provider == 'US Census Geocoder'
    asyncio.run(scenario())


def test_places_lookup_skips_street_addresses_and_unconfigured_key(places):
    class Missing(PlaceGeocoder):
        def resolve(self, address):
            return AddressResolution('no_match', [])
    current = Agent(ScriptedModel(outputs()), FakeTools(), Settings(google_places_api_key='k'), geocoder=Missing())
    reply = asyncio.run(current.chat(message(REGENTS_RD)))
    assert reply.status == 'geocoding_failed' and not reply.place_candidates and places == []
    unconfigured = asyncio.run(make().chat(message(REGENTS)))
    assert unconfigured.status == 'geocoding_failed' and not unconfigured.place_candidates and places == []


def test_places_outage_falls_back_to_the_existing_options(monkeypatch):
    from fastapi import HTTPException
    from backend.agent.places import PlacesDiscovery

    def down(self, text, key, with_location=False):
        raise HTTPException(503, 'unavailable')
    monkeypatch.setattr(PlacesDiscovery, 'search', down)
    reply = asyncio.run(places_agent().chat(message(REGENTS)))
    assert reply.status == 'geocoding_failed' and not reply.place_candidates
    assert 'places_lookup_unavailable:A:503' in reply.diagnostic_codes and 'pick the point on the map' in reply.message


def test_postgres_session_returns_places_candidates_but_never_persists_them(session_db, places):
    async def scenario():
        store = SessionStore(session_db[2])
        await store.open()
        try:
            session_id = (await store.create())['session_id']
            current = places_agent()
            reply = await store.turn(session_id, 'chat', ChatTurn(action='message', message=REGENTS,
                confirmation_policy='conditional', session_id=session_id), current)
            assert reply['place_candidates']['A']['candidates'][0]['name'] == 'Regents La Jolla'
            saved = await store.retrieve(session_id, current)
            assert '9253 Regents Rd, La Jolla' not in json.dumps(saved, default=str)
            assert 'place_candidates' not in json.dumps(saved['latest_response'])
            token = reply['place_candidates']['A']['search_token']
            chosen = await store.turn(session_id, 'chat', ChatTurn(action='choose_place', session_id=session_id,
                revision=reply['revision'], place_choices={'A': {'place_id': 'ChIJregents', 'search_token': token}}), current)
            assert chosen['selected_place_ids'] == {'A': 'ChIJregents'}  # only the place_id is kept
            assert '9253 Regents Rd, La Jolla' not in json.dumps(await store.retrieve(session_id, current), default=str)
            await store.delete(session_id)
        finally:
            await store.close()
    run(scenario())


@pytest.mark.parametrize('dimension', ['unavailable_dimension', 'safety'])
def test_generic_reported_question_overrides_a_topic_the_user_never_named(dimension):
    """Live: the planner sometimes maps "What has been reported near X?" to an
    unsupported topic (e.g. safety) the user never mentioned."""
    class Model(ScriptedModel):
        async def interpret_locations(self, question, defaults, reference_time):
            return interpretation(street('9237 Regents Rd', '9237', 'Regents', 'Rd'),
                Plan(intent='unsupported_dimension', tools=[], unsupported_dimensions=[dimension]))
    current = Agent(Model({}), FakeTools(), Settings(), geocoder=PlaceGeocoder())
    reply = asyncio.run(current.chat(message('What has been reported near 9237 Regents Rd in 2026?')))
    assert reply.status == 'complete' and 'plan_defaulted:all_supported_datasets' in reply.diagnostic_codes
    assert [c.name for c in current.tools.calls] == ['aggregate_traffic_collisions', 'count_service_requests']


def test_explicitly_named_unsupported_topic_keeps_the_honest_unavailable_result():
    class Model(ScriptedModel):
        async def interpret_locations(self, question, defaults, reference_time):
            return interpretation(street('9237 Regents Rd', '9237', 'Regents', 'Rd'),
                Plan(intent='unsupported_dimension', tools=[], unsupported_dimensions=['crime']))
    current = Agent(Model({}), FakeTools(), Settings(), geocoder=PlaceGeocoder())
    reply = asyncio.run(current.chat(message('What crime was reported near 9237 Regents Rd in 2026?')))
    assert not current.tools.calls and reply.result.status == 'unsupported'
    assert 'plan_defaulted:all_supported_datasets' not in reply.diagnostic_codes


# ---- Development Google Places analysis mode (CITYLENS_DEV_GOOGLE_PLACES_ANALYSIS) ----
BASTYR = 'Count service requests near Bastyr University San Diego, CA 92121 on March, 2026'
BASTYR_SD = {'id': 'ChIJbastyrSD', 'displayName': {'text': 'Bastyr University San Diego'},
             'formattedAddress': '4106 Sorrento Valley Blvd, San Diego, CA 92121, USA',
             'location': {'latitude': 32.9031, 'longitude': -117.2213}, 'googleMapsUri': 'https://maps.google.com/?cid=2'}
BASTYR_CLINIC = {'id': 'ChIJbastyrClinic', 'displayName': {'text': 'Bastyr University Clinic'},
                 'formattedAddress': '4110 Sorrento Valley Blvd, San Diego, CA 92121, USA',
                 'location': {'latitude': 32.9033, 'longitude': -117.2210}}
BASTYR_SEATTLE = {'id': 'ChIJbastyrWA', 'displayName': {'text': 'Bastyr University Seattle'},
                  'formattedAddress': '14500 Juanita Dr NE, Kenmore, WA 98028, USA',
                  'location': {'latitude': 47.73, 'longitude': -122.24}}


def bastyr_output():
    return interpretation(AddressProposal(id='A', source_quote='Bastyr University', location_text='Bastyr University',
        entity_type='building_or_poi', house_number=None, street_name=None, street_suffix=None, direction=None,
        city='San Diego', state='CA'), Plan(intent='location_summary', tools=['count_service_requests']), MARCH)


@pytest.fixture
def google(monkeypatch):
    """Scripted Places responses (network mocked); real tokens and filtering."""
    from backend.agent.places import PlacesDiscovery
    state = {'places': [BASTYR_SD], 'calls': [], 'error': None}

    def search(self, text, key, with_location=False):
        state['calls'].append((text, with_location))
        if state['error']:
            from fastapi import HTTPException
            raise HTTPException(state['error'], 'provider error')
        places = [dict(p) for p in state['places']]
        if not with_location:
            for p in places:
                p.pop('location', None)
        return self.present({'places': places}, text, with_location)
    monkeypatch.setattr(PlacesDiscovery, 'search', search)
    return state


def dev_agent(geocoder=None, dev=True, routes=()):
    return Agent(ScriptedModel({BASTYR: bastyr_output(), **outputs()}, routes), FakeTools(),
                 Settings(google_places_api_key='server-only', dev_google_places_analysis=dev),
                 geocoder=geocoder or PlaceGeocoder())


class NoStreetMatch(PlaceGeocoder):
    def resolve(self, address):
        self.calls.append(address.model_copy())
        return AddressResolution('no_match', [])


def test_bastyr_single_candidate_auto_selects_and_runs_sql_with_independent_address(google):
    current = dev_agent()
    reply = asyncio.run(current.chat(message(BASTYR)))
    assert google['calls'] == [('Bastyr University, San Diego, CA 92121', True)]
    assert reply.status == 'complete', (reply.message, reply.diagnostic_codes)
    call = current.tools.calls[0]
    assert call.name == 'count_service_requests' and call.radius_meters == 800
    assert (call.time_range.start.isoformat(), call.time_range.end.isoformat()) == (MARCH['start'], MARCH['end'])
    assert call.location.latitude == 32.90  # the independent (Census/SanGIS) point, not Google's 32.9031
    meta = reply.resolved_locations[0].metadata
    assert meta['google_place_id'] == 'ChIJbastyrSD' and meta['original_text'] == 'Bastyr University'
    assert meta['user_confirmed'] is False and meta['selection_rule'] == 'single_san_diego_candidate_name_and_zip_match'
    assert meta['address_source'] == 'google_places_formatted_address'
    assert 'places_resolved:A:independent_address' in reply.diagnostic_codes
    assert reply.result.evidence and reply.result.status in {'ok', 'partial'}


def test_google_coordinates_are_the_development_fallback_with_provenance(google):
    current = dev_agent(NoStreetMatch())
    reply = asyncio.run(current.chat(message(BASTYR)))
    assert reply.status == 'complete'
    resolved = reply.resolved_locations[0]
    assert resolved.provider == 'Google Places (development only)' and resolved.precision == 'google_place_point'
    assert resolved.metadata['coordinate_source'] == 'google_places_dev' and resolved.metadata['license_review_required'] is True
    assert (current.tools.calls[0].location.latitude, current.tools.calls[0].location.longitude) == (32.9031, -117.2213)


def test_multiple_candidates_require_selection_then_resume_sql(google):
    google['places'] = [BASTYR_SD, BASTYR_CLINIC, BASTYR_SEATTLE]
    async def scenario():
        current = dev_agent()
        pending = await current.chat(message(BASTYR))
        assert pending.status == 'geocoding_failed' and not current.tools.calls
        found = pending.place_candidates['A']
        assert [c['name'] for c in found['candidates']] == ['Bastyr University San Diego', 'Bastyr University Clinic']
        assert found['excluded_outside_san_diego'] == 1 and 'latitude' not in json.dumps(found)
        assert 'Select the one you mean and I will run the analysis' in pending.message
        done = await current.chat(ChatTurn(action='choose_place', conversation_id=pending.conversation_id,
            revision=pending.revision, place_choices={'A': {'place_id': 'ChIJbastyrSD', 'search_token': found['search_token']}}))
        assert done.status == 'complete' and done.resolved_locations[0].metadata['user_confirmed'] is True
        assert done.time_range == pending.time_range and done.radius_meters == 800
        assert [c.name for c in current.tools.calls] == ['count_service_requests']
    asyncio.run(scenario())


def test_selected_place_without_usable_coordinates_is_not_claimed_resolved(google):
    google['places'] = [dict(BASTYR_CLINIC, location={'latitude': float('nan'), 'longitude': -117.2})]
    async def scenario():
        current = dev_agent(NoStreetMatch())
        pending = await current.chat(message(BASTYR))
        # Name rule fails ("Clinic" is still a superset, but the fallback point is invalid) -> nothing resolved.
        assert pending.status == 'geocoding_failed' and not current.tools.calls and not pending.resolved_locations
        if pending.place_candidates:
            found = pending.place_candidates['A']
            chosen = await current.chat(ChatTurn(action='choose_place', conversation_id=pending.conversation_id,
                revision=pending.revision, place_choices={'A': {'place_id': found['candidates'][0]['place_id'],
                                                                'search_token': found['search_token']}}))
            assert chosen.status == 'geocoding_failed' and not chosen.resolved_locations and not current.tools.calls
            assert 'places_unresolved:A:no_usable_coordinates' in chosen.diagnostic_codes
            assert 'no usable location for analysis' in chosen.message
    asyncio.run(scenario())


def test_no_san_diego_candidates_is_a_genuine_no_match(google):
    google['places'] = [BASTYR_SEATTLE]
    reply = asyncio.run(dev_agent().chat(message(BASTYR)))
    assert reply.status == 'geocoding_failed' and not reply.place_candidates
    assert 'found no San Diego match' in reply.message and 'found the places' not in reply.message


def test_places_provider_error_is_reported_with_fallbacks(google):
    google['error'] = 503
    reply = asyncio.run(dev_agent().chat(message(BASTYR)))
    assert reply.status == 'geocoding_failed' and not reply.place_candidates
    assert 'Google Places is unavailable right now' in reply.message and 'places_lookup_unavailable:A:503' in reply.diagnostic_codes


def test_default_mode_never_uses_google_location_data(google):
    current = dev_agent(dev=False)
    reply = asyncio.run(current.chat(message(BASTYR)))
    assert google['calls'] == [('Bastyr University, San Diego, CA 92121', False)]  # no places.location requested
    assert reply.status == 'geocoding_failed' and not current.tools.calls
    found = reply.place_candidates['A']
    chosen = asyncio.run(current.chat(ChatTurn(action='choose_place', conversation_id=reply.conversation_id,
        revision=reply.revision, place_choices={'A': {'place_id': 'ChIJbastyrSD', 'search_token': found['search_token']}})))
    assert chosen.status == 'geocoding_failed' and not chosen.resolved_locations and not current.tools.calls


def test_dev_google_point_is_refused_when_the_flag_is_off():
    from backend.agent.location_models import GeocodedCandidate
    from backend.agent.user_locations import analytical_candidate
    point = GeocodedCandidate(candidate_id='g', matched_address='x', location=Location(id='A', latitude=32.9, longitude=-117.2),
        provider='Google Places (development only)', metadata={'coordinate_source': 'google_places_dev', 'license_review_required': True})
    with pytest.raises(ValueError):
        analytical_candidate(point)
    assert analytical_candidate(point, allow_google_dev=True).provider == 'Google Places (development only)'


def test_places_query_scope_filter_and_auto_rule():
    from backend.agent.places import places_query, auto_selectable, valid_point, in_scope
    from backend.agent_tests.test_agent_ux import entity
    bastyr = bastyr_output().locations[0]
    assert places_query(bastyr, BASTYR) == 'Bastyr University, San Diego, CA 92121'
    assert places_query(entity('Regents La Jolla'), 'What has been reported near Regents La Jolla in 2026?') == 'Regents La Jolla'
    sd = dict(name='Bastyr University San Diego', formatted_address='4106 Sorrento Valley Blvd, San Diego, CA 92121, USA')
    assert auto_selectable([sd], bastyr, BASTYR) == sd
    assert auto_selectable([sd, sd], bastyr, BASTYR) is None  # more than one candidate
    assert auto_selectable([dict(sd, formatted_address='4106 Sorrento Valley Blvd, San Diego, CA 92130, USA')], bastyr, BASTYR) is None  # ZIP mismatch
    assert auto_selectable([dict(sd, name='Sorrento Valley Clinic')], bastyr, BASTYR) is None  # name mismatch
    assert valid_point({'latitude': float('nan'), 'longitude': 1}) is None and valid_point({'latitude': 47.7, 'longitude': -122.2}) is None
    assert not in_scope(dict(formatted_address='14500 Juanita Dr NE, Kenmore, WA 98028, USA'))


def test_postgres_dev_places_conversation_followup_keeps_place_scope(session_db, google):
    async def scenario():
        store = SessionStore(session_db[2])
        await store.open()
        try:
            session_id = (await store.create())['session_id']
            current = dev_agent(routes=[RouteOutput(operation='followup', target_location_id=None, evidence_quote=None)])
            done = await store.turn(session_id, 'chat', ChatTurn(action='message', message=BASTYR,
                confirmation_policy='conditional', session_id=session_id), current)
            assert done['status'] == 'complete' and done['resolved_locations'][0]['metadata']['google_place_id'] == 'ChIJbastyrSD'
            current.model.followup = AsyncMock(return_value=followup_patch(
                Plan(intent='location_summary', tools=['count_service_requests']), radius_meters=400, radius_quote='within 400 meters'))
            follow = await store.turn(session_id, 'chat', ChatTurn(action='message', message='Now within 400 meters',
                confirmation_policy='conditional', session_id=session_id), current)
            assert follow['operation'] == 'followup' and follow['radius_meters'] == 400
            assert follow['time_range']['start'].startswith('2026-03-01')
            assert [c.location.latitude for c in current.tools.calls] == [32.90, 32.90]
            saved = await store.retrieve(session_id, current)
            assert saved['query_context']['request']['radius_meters'] == 400
            await store.delete(session_id)
        finally:
            await store.close()
    run(scenario())


def test_frontend_pages_and_scripts_always_revalidate():
    """Root cause of the invisible candidate list: /assets had no Cache-Control,
    so a browser could keep running an outdated investigation.js."""
    from fastapi.testclient import TestClient
    from backend.main import app
    client = TestClient(app)
    for path in ['/', '/assets/investigation.js', '/assets/investigation.css', '/agent']:
        assert client.get(path).headers.get('cache-control') == 'no-cache', path
