"""Route a free-text chat message to new query / follow-up / correction / clarification.

Deterministic rules first, then a structured model classification restricted to
the operations the current state allows, then deterministic validation. Anything
unvalidated becomes an explicit user choice; no conversation state changes then.
"""
import asyncio
import re

from .diagnostics import log_failure
from .location_models import ChatResponse, RouteOutput

PENDING_LOCATION_STAGES = {'confirm_addresses', 'failed_geocoding', 'confirm_candidates'}
CORRECTION = re.compile(r'^\s*(?:location\s+)?([AB])\s*(?:should\s+be|is\s+actually|is|=|:|->|→)\s*\S', re.I)


def allowed_operations(pending, context):
    """Operations that are meaningful in the current state."""
    allowed = ['new_query']
    active = pending is not None and pending.stage not in {'complete', 'cancelled'}
    if active and pending.locations and (pending.stage in PENDING_LOCATION_STAGES or
                                          (pending.stage == 'clarify' and pending.address_clarification)):
        allowed.append('correction')
    if active and pending.stage == 'clarify':
        allowed.append('clarification')
    if context and not active:
        allowed.append('followup')
    return allowed


def state_summary(pending, context, allowed):
    """Bounded state for the classifier: user text and validated scope only."""
    state = {'allowed_operations': allowed}
    if pending is not None and pending.stage not in {'complete', 'cancelled'}:
        state['pending'] = {'stage': pending.stage, 'original_question': pending.question[:600],
            'assistant_message': (pending.reply.message if pending.reply else '')[:300],
            'locations': [{'id': a.id, 'text': a.location_text or a.source_quote} for a in pending.locations]}
    if context and context.get('mode') == 'viewport' and 'followup' in allowed:
        state['completed_analysis'] = {'kind': 'current map view summary', 'filters': context.get('filters')}
    elif context and 'followup' in allowed:
        request, plan = context.get('request', {}), context.get('plan', {})
        state['completed_analysis'] = {'question': (request.get('question') or '')[:600], 'tools': plan.get('tools'),
            'radius_meters': request.get('radius_meters'), 'time_range': request.get('time_range')}
    return state


def choice_reply(pending, session_id, allowed, diagnostic):
    return ChatResponse(status='needs_clarification', routing_choices=list(allowed),
        message='Should this start a new investigation, or change the current one? Choose an option below.',
        conversation_id=session_id or (pending.id if pending else None), session_id=session_id,
        revision=pending.revision if pending else None, diagnostic_codes=['routing_ambiguous:' + diagnostic])


def validate(output: RouteOutput, message, allowed, pending):
    """Return the validated operation or None."""
    from .map_analysis import requests_viewport
    op = output.operation
    if op == 'ambiguous' or op not in allowed:
        return None
    quote = output.evidence_quote
    quoted = bool(quote and quote.strip() and quote in message)
    if op == 'new_query' and not (quoted or requests_viewport(message)):
        return None  # a new investigation must carry its own location
    if op == 'correction':
        ids = [a.id for a in pending.locations]
        if not quoted or (output.target_location_id and output.target_location_id not in ids):
            return None
    return op


async def route(agent, turn, *, pending, context, session_id=None):
    """Return (routed ChatTurn, None) or (None, ChatResponse choice reply)."""
    message = (turn.message or '').strip()
    allowed = allowed_operations(pending, context)
    operation, diagnostic = None, None
    if allowed == ['new_query']:
        operation = 'new_query'
    elif 'correction' in allowed and (m := CORRECTION.match(message)) and m[1].upper() in {a.id for a in pending.locations}:
        operation = 'correction'
    else:
        classify = getattr(agent.model, 'classify_turn', None)
        if classify is None:
            diagnostic = 'classifier_unavailable'
        else:
            try:
                raw = await asyncio.wait_for(classify(message, state_summary(pending, context, allowed)),
                                             agent.settings.llm_timeout_seconds)
                output = RouteOutput.model_validate(raw.model_dump())
                operation = validate(output, message, allowed, pending)
                diagnostic = None if operation else 'unvalidated_' + output.operation
            except Exception as exc:
                log_failure('turn_routing_failed', exc, stage='turn_routing', secrets=(agent.settings.openai_api_key,))
                diagnostic = 'classifier_failed'
    if operation is None:
        return None, choice_reply(pending, session_id, allowed, diagnostic or 'unknown')
    return apply(turn, operation, pending), None


def apply(turn, operation, pending):
    """Map a validated operation onto the existing explicit actions."""
    if operation == 'new_query':
        return turn.model_copy(update={'action': 'ask', 'operation': 'new_query', 'revision': None})
    if operation == 'followup':
        return turn.model_copy(update={'action': 'ask', 'operation': 'followup', 'revision': None})
    action = 'correct' if operation == 'correction' else 'clarify'
    return turn.model_copy(update={'action': action, 'operation': None, 'revision': pending.revision})
