"""Gemini Live runs scoped business functions directly through the shared registry."""

import asyncio
import json
import os
import time
from dataclasses import dataclass, field

from app.observability import emit, model_usage, number, observed, record_telemetry_safely
from hisaab_agent.adk_tools import function_tool
from hisaab_agent.agent import MAX_TOOL_CALLS, POLICY
from hisaab_agent.tools import ToolRegistry
from hisaab_agent.live_input import AudioTurnInput, manual_endpointing

MAX_SESSION_TOOL_CALLS = 32
MAX_TOOL_RESULT_BYTES = 16_000
# Bound waiting after Stop, separately from the overall socket lifetime.
VOICE_TURN_TIMEOUT_SECONDS = 20.0
LIVE_INSTRUCTION = POLICY + (
    ' Call the business functions directly. For a clear actionable sale, received stock or customer repayment, call the matching preparation tool before speaking a result. '
    'If a customer paid or repaid money, use prepare_repayment_by_name with the spoken customer name and rupee amount; do not merely acknowledge payment. '
    'For a multi-item bill with a cash/credit split use prepare_sale_by_name once with all items, the spoken customer name and cash amount. '
    'These high-level functions resolve names and validate the ledger themselves: do not search first if the supplied details are sufficient. '
    'Pass English catalogue product names. '
    'Preparing a draft is review only, not approval. If details are genuinely unclear or the tool reports a problem, ask a focused question instead of guessing. '
    'Keep the original quantity, unit and amount when preparing a draft. '
    'After any successful draft, say only a brief review instruction (one short sentence in the merchant language). Do not repeat all line items or totals unless asked. '
    'Speak any issue that blocks approval and mention any credit-limit warning. Ask before guessing an ambiguous identity. '
    'When a search finds no exact record, explain the result and ask for clarification, unless the owner is clearly naming a new customer '
    '(then use add_customer_by_name) or asking to add a new product (then use add_product_by_name). '
    'For a new product with opening stock, call add_product_by_name once with the opening stock; it prepares the stock receipt itself. '
    'Do not repeat searches with slight variations or retry draft preparation silently.'
)


class VoiceTurnTimeout(TimeoutError):
    pass


@dataclass
class LiveTurn:
    index: int
    end_at: float | None = None
    first_audio_at: float | None = None
    first_tool_at: float | None = None
    draft_ready_at: float | None = None
    preview_sent_at: float | None = None
    complete_at: float | None = None
    draft_sent_at: float | None = None
    context_load_ms: float | None = None
    tool_work_ms: float | None = None
    usage: dict | None = None
    catalogue_index_lookups: int = 0
    catalogue_cache_hits: int = 0
    reported_stages: set[str] = field(default_factory=set)

    def metrics(self):
        def duration(start, end):
            return round((end - start) * 1000, 2) if start is not None and end is not None and end >= start else None

        return {
            'turn_index': self.index,
            'server_end_to_first_audio_ms': duration(self.end_at, self.first_audio_at),
            'server_end_to_first_tool_ms': duration(self.end_at, self.first_tool_at),
            'server_context_load_ms': self.context_load_ms,
            'server_tool_work_ms': round(self.tool_work_ms, 2) if self.tool_work_ms is not None else None,
            'server_end_to_preview_ms': duration(self.end_at, self.preview_sent_at),
            'server_draft_ready_to_turn_complete_ms': duration(self.draft_ready_at, self.complete_at),
            'server_turn_complete_to_draft_ms': duration(self.complete_at, self.draft_sent_at),
            'server_end_to_draft_ms': duration(self.end_at, self.draft_sent_at),
            'catalogue_index_lookups': self.catalogue_index_lookups,
            'catalogue_cache_hits': self.catalogue_cache_hits,
        }


def live_declarations(registry, model):
    declarations = [function_tool(fn)._get_declaration() for fn in registry.interactive_tools().values()]
    if model.rsplit('/', 1)[-1] == 'gemini-3.8-live':
        from google.genai import types

        # The Live provider can cancel blocking calls when it receives new user input.
        for declaration in declarations:
            declaration.behavior = types.Behavior.BLOCKING
    return declarations


class LiveWorkflows:
    """Track one approval per provider turn and hold it until turn completion."""

    def __init__(self, ws, store, send_responses):
        self.ws = ws
        self.store = store
        self.send_responses = send_responses
        self.registry = None
        self.pending = None
        self.turn_ids = set()
        self.seen_ids = set()
        self.attempts = 0
        self.turn = LiveTurn(1)
        self.previous_turn = None
        self.turn_changed = asyncio.Event()
        self.turn_timeout = VOICE_TURN_TIMEOUT_SECONDS

    def mark_end_audio(self):
        # Repeated Stop controls must never extend the deadline.
        if self.turn.end_at is not None:
            return False
        self.turn.end_at = time.perf_counter()
        self.turn_changed.set()
        return True

    def deadline_reached(self, turn):
        return (turn.end_at is not None and
                time.perf_counter() - turn.end_at >= self.turn_timeout)

    async def wait_for_turn_timeout(self):
        while True:
            self.turn_changed.clear()
            turn = self.turn
            if turn.end_at is None:
                await self.turn_changed.wait()
                continue
            remaining = self.turn_timeout - (time.perf_counter() - turn.end_at)
            if remaining <= 0:
                return turn
            try:
                await asyncio.wait_for(self.turn_changed.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                if self.turn is turn:
                    return turn

    def _advance_turn(self):
        turn = self.turn
        self.previous_turn = turn
        self.turn = LiveTurn(turn.index + 1)
        self.turn_changed.set()
        return turn

    async def _run(self, calls):
        responses = []
        turn = self.turn
        for call in calls:
            result = {'error': 'Tool unavailable.'}
            if self.attempts >= MAX_SESSION_TOOL_CALLS:
                result = {'error': 'Session tool budget reached. Start a new voice session.'}
            elif call.id and call.id in self.seen_ids:
                result = {'error': 'This tool call was already handled.'}
            else:
                self.attempts += 1
                if call.id:
                    self.seen_ids.add(call.id)
                if self.registry is None:
                    started = time.perf_counter()
                    memory = await asyncio.to_thread(self.store.load_agent_context)
                    turn.context_load_ms = round((time.perf_counter() - started) * 1000, 2)
                    self.registry = ToolRegistry(
                        self.store, channel='voice', memory=memory,
                        max_calls=MAX_TOOL_CALLS, single_draft=True,
                    )
                if call.name in self.registry.interactive_tools():
                    await self.ws.send_json({'type': 'workflow_progress', 'data': {
                        'tool': call.name, 'status': 'running',
                    }})
                    steps_before = len(self.registry.trace)
                    started = time.perf_counter()
                    try:
                        result = await self.registry.invoke_for_model_async(call.name, dict(call.args or {}))
                        if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_TOOL_RESULT_BYTES:
                            result = {'error': 'Result exceeds the voice limit. Ask a narrower question.'}
                    except Exception:
                        emit('agent_tool', operation=call.name, channel='voice', status='error')
                        result = {'error': 'Business tool failed. Try again or use manual entry.'}
                    finished = time.perf_counter()
                    turn.tool_work_ms = (turn.tool_work_ms or 0) + (finished - started) * 1000
                    turn.catalogue_index_lookups = self.registry.catalogue_index_lookups
                    turn.catalogue_cache_hits = self.registry.catalogue_cache_hits
                    draft = self.registry.draft
                    if draft and turn.draft_ready_at is None:
                        turn.draft_ready_at = finished
                        if draft.get('kind') != 'movement' and turn.complete_at is None:
                            # Publish only display fields. The identifier and token stay in the registry
                            # until the provider completes the turn.
                            sale = draft['preview']
                            preview = {key: sale[key] for key in (
                                'customer', 'total', 'cash', 'credit', 'new_balance', 'credit_limit', 'issues',
                                'warnings',
                            )}
                            preview['items'] = [
                                {key: line[key] for key in ('name', 'quantity', 'unit', 'amount')}
                                for line in sale['items']
                            ]
                            preview['can_confirm'] = False
                            turn.preview_sent_at = time.perf_counter()
                            await self.ws.send_json({'type': 'draft_preview', 'turn_index': turn.index, 'data': preview})
                    if len(self.registry.trace) > steps_before:
                        await self.ws.send_json({'type': 'workflow_progress', 'data': self.registry.trace[-1]})
            responses.append((call.id, call.name, result))
        await self.send_responses(responses)

    async def start(self, calls):
        if not calls:
            return
        if len(calls) > MAX_TOOL_CALLS:
            raise ValueError('Live tool batch exceeds allowed size')
        if self.pending is not None:
            if not self.pending.done():
                raise ValueError('Overlapping Live tool batches')
            self.pending.result()
        if self.attempts < MAX_SESSION_TOOL_CALLS:
            self.turn_ids.update(call.id for call in calls if call.id and call.id not in self.seen_ids)
        if self.turn.first_tool_at is None:
            self.turn.first_tool_at = time.perf_counter()
        self.pending = asyncio.create_task(self._run(calls))

    async def finish(self):
        turn = self.turn
        turn.complete_at = time.perf_counter()
        if self.pending:
            # Cancelling the receiver must not repeatedly cancel a storage worker.
            await asyncio.shield(self.pending)
            self.pending = None
        if self.deadline_reached(turn):
            raise VoiceTurnTimeout('Voice response deadline reached.')
        registry = self.registry
        self.turn_ids.clear()
        if registry is not None:
            if registry.draft:
                turn.draft_sent_at = time.perf_counter()
                await self.ws.send_json({'type': 'draft', 'turn_index': turn.index, 'data': registry.draft})
            if registry.undo_candidate:
                # Opens the app's Undo dialog; the owner still confirms with a reason.
                await self.ws.send_json({'type': 'undo_candidate', 'turn_index': turn.index,
                                         'data': registry.undo_candidate})
            # The UI now owns the subsequent cancel or approve.
            self.registry = None
            record = await asyncio.to_thread(registry.finish)
            await self.ws.send_json({'type': 'workflow', 'data': record})
        return self._advance_turn()

    async def discard(self, *, notify=True, interrupted=False, status='cancelled'):
        pending = self.pending
        if pending and not pending.done() and not pending.cancelling():
            pending.cancel()
        turn = self.turn
        try:
            if interrupted:
                await self.ws.send_json({'type': 'interrupted'})
            elif turn.preview_sent_at is not None and notify:
                await self.ws.send_json({'type': 'draft_preview_cleared', 'turn_index': turn.index})
        finally:
            if pending:
                await asyncio.shield(asyncio.gather(pending, return_exceptions=True))
                self.pending = None
            self.turn_ids.clear()
            registry = self.registry
            if registry is not None:
                await asyncio.to_thread(registry.discard_pending)
                self.registry = None
                await asyncio.to_thread(registry.finish, status)
            self._advance_turn()
        if turn.end_at is not None or turn.first_tool_at is not None:
            emit('provider', operation='gemini_live_turn', status=status, channel='voice', **turn.metrics())

    def report_client_timing(self, control):
        index = control.get('turn_index')
        stage = control.get('stage')
        elapsed_ms = control.get('elapsed_ms')
        if type(index) is not int or stage not in ('preview', 'draft') or not number(elapsed_ms) or elapsed_ms > 300_000:
            return
        for turn in (self.turn, self.previous_turn):
            if turn is None or turn.index != index:
                continue
            sent_at = turn.preview_sent_at if stage == 'preview' else turn.draft_sent_at
            if sent_at is not None and stage not in turn.reported_stages:
                turn.reported_stages.add(stage)
                emit('client_event', operation='voice_' + stage + '_rendered', channel='voice', turn_index=index,
                     client_duration_ms=elapsed_ms, elapsed_ms=(time.perf_counter() - sent_at) * 1000)
            return

    def is_cancelled_by(self, call_ids):
        return bool(self.turn_ids.intersection(call_ids))


@observed('provider', 'gemini_live_session')
async def bridge(ws, store):
    await ws.accept()
    tasks = []
    client = None
    workflows = None
    try:
        from google.genai import types
        from hisaab_agent.provider import create_client, live_model, provider

        client = create_client()
        model = live_model()
        manual = manual_endpointing(provider(), model)
        config = {
            'response_modalities': ['AUDIO'],
            'input_audio_transcription': {},
            'output_audio_transcription': {},
            'system_instruction': LIVE_INSTRUCTION,
            'tools': [types.Tool(function_declarations=live_declarations(ToolRegistry(store), model))],
        }
        if manual:
            config['realtime_input_config'] = {'automatic_activity_detection': {'disabled': True}}
        async with client.aio.live.connect(model=model, config=config) as session:
            audio_input = AudioTurnInput(session, types, manual=manual)
            async def send_responses(responses):
                await session.send_tool_response(function_responses=[
                    types.FunctionResponse(id=call_id, name=name, response=result)
                    for call_id, name, result in responses
                ])

            workflows = LiveWorkflows(ws, store, send_responses)
            await ws.send_json({'type': 'ready'})
            started = time.perf_counter()
            sent_bytes = 0

            async def receive_client():
                nonlocal sent_bytes
                while True:
                    message = await ws.receive()
                    if message['type'] == 'websocket.disconnect':
                        return
                    if (data := message.get('bytes')) is not None:
                        sent_bytes += len(data)
                        if len(data) % 2 or len(data) > 65536 or sent_bytes > 32000 * 300:
                            raise ValueError('Audio session limit')
                        await audio_input.send(data)
                    elif message.get('text'):
                        control = json.loads(message['text'])
                        if not isinstance(control, dict):
                            continue
                        if control.get('type') == 'end_audio':
                            if audio_input.active and workflows.mark_end_audio():
                                await audio_input.end()
                        elif control.get('type') == 'client_timing':
                            workflows.report_client_timing(control)

            async def receive_model():
                while True:
                    async for message in session.receive():
                        sc = message.server_content
                        if sc and sc.interrupted:
                            await workflows.discard(interrupted=True)
                            continue
                        cancellation = getattr(message, 'tool_call_cancellation', None)
                        if cancellation and workflows.is_cancelled_by(cancellation.ids or []):
                            await workflows.discard()
                        if message.tool_call:
                            await workflows.start(message.tool_call.function_calls)
                        if message.data:
                            if workflows.turn.first_audio_at is None:
                                workflows.turn.first_audio_at = time.perf_counter()
                            await ws.send_bytes(message.data)
                        if message.usage_metadata:
                            workflows.turn.usage = message.usage_metadata.model_dump(mode='json', exclude_none=True)
                        if not sc:
                            continue
                        for key in ('input_transcription', 'output_transcription'):
                            transcript = getattr(sc, key, None)
                            if transcript and transcript.text:
                                await ws.send_json({'type': key, 'text': transcript.text})
                        if sc.turn_complete:
                            turn = await workflows.finish()
                            metric = {
                                'kind': 'gemini_live_turn', 'model': model,
                                **turn.metrics(),
                                'session_input_audio_seconds': sent_bytes / 32000,
                                'session_elapsed_ms': round((time.perf_counter() - started) * 1000, 2),
                            }
                            if turn.usage:
                                metric['provider_usage'] = turn.usage
                            emit('provider', operation='gemini_live_turn', channel='voice',
                                 first_audio_ms=metric['server_end_to_first_audio_ms'],
                                 first_draft_ms=metric['server_end_to_draft_ms'],
                                 audio_seconds=sent_bytes / 32000, **turn.metrics(),
                                 **model_usage([turn.usage] if turn.usage else []))
                            await ws.send_json({'type': 'turn_complete', 'metric': metric})
                            await asyncio.to_thread(record_telemetry_safely, store, metric)

            receive_input = asyncio.create_task(receive_client())
            receive_output = asyncio.create_task(receive_model())
            deadline = asyncio.create_task(workflows.wait_for_turn_timeout())
            tasks = [receive_input, receive_output, deadline]
            timed_out = False
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                if receive_input not in done:
                    timed_out = deadline in done or (
                        receive_output in done and not receive_output.cancelled()
                        and isinstance(receive_output.exception(), VoiceTurnTimeout)
                    )
                if not timed_out:
                    for task in done:
                        task.result()
            finally:
                # Stop both receivers before sending the terminal notice, so no
                # unpublished approval can reach the client after a timeout.
                for task in tasks:
                    if not task.done():
                        task.cancel()
                if timed_out:
                    pending = workflows.pending
                    if pending and not pending.done() and not pending.cancelling():
                        pending.cancel()
                    try:
                        await asyncio.wait_for(ws.send_json({
                            'type': 'error', 'code': 'turn_timeout',
                            'text': 'Voice request timed out. Retry or use manual entry.',
                        }), timeout=2)
                        await asyncio.wait_for(ws.close(code=1011), timeout=2)
                    except Exception:
                        pass
                await asyncio.gather(*tasks, return_exceptions=True)
                await workflows.discard(notify=False, status='timeout' if timed_out else 'cancelled')
    except Exception:
        emit('provider', operation='gemini_live_failure', status='error', channel='voice')
        try:
            await ws.send_json({'type': 'error', 'text': 'Live connection failed. Check configured credentials, model access and quota.'})
            await ws.close(code=1011)
        except Exception:
            pass
    finally:
        if client is not None:
            try:
                await client.aio.aclose()
            except Exception:
                emit('provider', operation='gemini_live_cleanup', status='error')
            try:
                client.close()
            except Exception:
                pass
