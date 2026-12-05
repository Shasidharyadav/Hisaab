"""Gemini Live runs scoped business functions directly through the shared registry."""

import asyncio
import json
import os
import time

from app.observability import emit, model_usage, observed, record_telemetry_safely
from hisaab_agent.adk_tools import function_tool
from hisaab_agent.agent import MAX_TOOL_CALLS, POLICY
from hisaab_agent.tools import ToolRegistry

MAX_SESSION_TOOL_CALLS = 32
MAX_TOOL_RESULT_BYTES = 16_000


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

    async def _run(self, calls):
        responses = []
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
                    memory = await asyncio.to_thread(self.store.load_agent_context)
                    self.registry = ToolRegistry(
                        self.store, channel='voice', memory=memory,
                        max_calls=MAX_TOOL_CALLS, single_draft=True,
                    )
                if call.name in self.registry.interactive_tools():
                    await self.ws.send_json({'type': 'workflow_progress', 'data': {
                        'tool': call.name, 'status': 'running',
                    }})
                    steps_before = len(self.registry.trace)
                    try:
                        result = await self.registry.invoke_async(call.name, dict(call.args or {}))
                        if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_TOOL_RESULT_BYTES:
                            result = {'error': 'Result exceeds the voice limit. Ask a narrower question.'}
                    except Exception:
                        emit('agent_tool', operation=call.name, channel='voice', status='error')
                        result = {'error': 'Business tool failed. Try again or use manual entry.'}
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
        self.pending = asyncio.create_task(self._run(calls))

    async def finish(self, after_draft_sent):
        if self.pending:
            await self.pending
            self.pending = None
        registry = self.registry
        self.turn_ids.clear()
        if registry is None:
            return
        if registry.draft:
            await self.ws.send_json({'type': 'draft', 'data': registry.draft})
            after_draft_sent()
        # The UI has received its reviewable draft. It owns subsequent cancel or approve.
        self.registry = None
        record = await asyncio.to_thread(registry.finish)
        await self.ws.send_json({'type': 'workflow', 'data': record})

    async def discard(self):
        if self.pending:
            self.pending.cancel()
            await asyncio.gather(self.pending, return_exceptions=True)
            self.pending = None
        registry, self.registry = self.registry, None
        self.turn_ids.clear()
        if registry is not None:
            await asyncio.to_thread(registry.discard_pending)
            await asyncio.to_thread(registry.finish, 'cancelled')

    def is_cancelled_by(self, call_ids):
        return bool(self.turn_ids.intersection(call_ids))


@observed('provider', 'gemini_live_session')
async def bridge(ws, store):
    await ws.accept()
    tasks = []
    client = None
    workflows = None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            vertexai=True, project=os.environ['GOOGLE_CLOUD_PROJECT'],
            location=os.getenv('GOOGLE_CLOUD_LOCATION', 'us-central1'),
        )
        model = os.environ['GEMINI_LIVE_MODEL']
        config = {
            'response_modalities': ['AUDIO'],
            'input_audio_transcription': {},
            'output_audio_transcription': {},
            'system_instruction': POLICY + (
                ' Call the business functions directly. For routine work choose one high-level function. '
                'Keep the original quantity, unit and amount when preparing a draft. '
                'Describe a draft as awaiting review. Ask before guessing an ambiguous identity. '
                'When a search finds no exact record, explain the result and ask for clarification. '
                'Do not repeat searches with slight variations or retry draft preparation silently.'
            ),
            'tools': [types.Tool(function_declarations=live_declarations(ToolRegistry(store), model))],
        }
        async with client.aio.live.connect(model=model, config=config) as session:
            async def send_responses(responses):
                await session.send_tool_response(function_responses=[
                    types.FunctionResponse(id=call_id, name=name, response=result)
                    for call_id, name, result in responses
                ])

            workflows = LiveWorkflows(ws, store, send_responses)
            await ws.send_json({'type': 'ready'})
            started = time.perf_counter()
            sent_bytes = 0
            last_end = first_audio = first_draft = None
            usage = None

            def elapsed():
                return round((time.perf_counter() - last_end) * 1000, 2) if last_end is not None else None

            def mark_draft():
                nonlocal first_draft
                first_draft = elapsed()

            async def receive_client():
                nonlocal sent_bytes, last_end, first_audio, first_draft, usage
                while True:
                    message = await ws.receive()
                    if message['type'] == 'websocket.disconnect':
                        return
                    if (data := message.get('bytes')) is not None:
                        sent_bytes += len(data)
                        if len(data) % 2 or len(data) > 65536 or sent_bytes > 32000 * 300:
                            raise ValueError('Audio session limit')
                        await session.send_realtime_input(
                            audio=types.Blob(data=data, mime_type='audio/pcm;rate=16000'),
                        )
                    elif message.get('text'):
                        control = json.loads(message['text'])
                        if isinstance(control, dict) and control.get('type') == 'end_audio':
                            last_end = time.perf_counter()
                            first_audio = first_draft = usage = None
                            await session.send_realtime_input(audio_stream_end=True)

            async def receive_model():
                nonlocal first_audio, usage
                while True:
                    async for message in session.receive():
                        sc = message.server_content
                        if sc and sc.interrupted:
                            await ws.send_json({'type': 'interrupted'})
                            await workflows.discard()
                            continue
                        cancellation = getattr(message, 'tool_call_cancellation', None)
                        if cancellation and workflows.is_cancelled_by(cancellation.ids or []):
                            await workflows.discard()
                        if message.tool_call:
                            await workflows.start(message.tool_call.function_calls)
                        if message.data:
                            if first_audio is None:
                                first_audio = elapsed()
                            await ws.send_bytes(message.data)
                        if message.usage_metadata:
                            usage = message.usage_metadata.model_dump(mode='json', exclude_none=True)
                        if not sc:
                            continue
                        for key in ('input_transcription', 'output_transcription'):
                            transcript = getattr(sc, key, None)
                            if transcript and transcript.text:
                                await ws.send_json({'type': key, 'text': transcript.text})
                        if sc.turn_complete:
                            await workflows.finish(mark_draft)
                            metric = {
                                'kind': 'gemini_live_turn', 'model': model,
                                'server_end_to_first_audio_ms': first_audio,
                                'server_end_to_draft_ms': first_draft,
                                'session_input_audio_seconds': sent_bytes / 32000,
                                'session_elapsed_ms': round((time.perf_counter() - started) * 1000, 2),
                            }
                            if usage:
                                metric['provider_usage'] = usage
                            emit('provider', operation='gemini_live_turn', channel='voice',
                                 first_audio_ms=first_audio, first_draft_ms=first_draft,
                                 audio_seconds=sent_bytes / 32000, **model_usage([usage] if usage else []))
                            await ws.send_json({'type': 'turn_complete', 'metric': metric})
                            await asyncio.to_thread(record_telemetry_safely, store, metric)

            tasks = [asyncio.create_task(receive_client()), asyncio.create_task(receive_model())]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await workflows.discard()
    except Exception:
        emit('provider', operation='gemini_live_failure', status='error', channel='voice')
        try:
            await ws.send_json({'type': 'error', 'text': 'Live connection failed. Check Cloud project, model entitlement and ADC.'})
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
