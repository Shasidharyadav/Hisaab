"""Audio boundary protocol tests without a provider connection."""
import asyncio
from types import SimpleNamespace

import pytest

from hisaab_agent.live_input import AudioTurnInput, manual_endpointing


@pytest.mark.parametrize('manual', [True, False])
def test_two_turns_and_empty_end(manual):
    calls = []

    class Session:
        async def send_realtime_input(self, **kwargs):
            calls.append(kwargs)

    types = SimpleNamespace(ActivityStart=lambda: 'start',
                            ActivityEnd=lambda: 'end',
                            Blob=lambda **kwargs: kwargs)

    async def run():
        audio = AudioTurnInput(Session(), types, manual=manual)
        await audio.end()
        await audio.send(b'')
        for _ in range(2):
            await audio.send(b'12')
            await audio.send(b'34')
            assert audio.active
            await audio.end()
            await audio.end()
            assert not audio.active

    asyncio.run(run())
    first = {'audio': {'data': b'12', 'mime_type': 'audio/pcm;rate=16000'}}
    second = {'audio': {'data': b'34', 'mime_type': 'audio/pcm;rate=16000'}}
    expected = ([{'activity_start': 'start'}, first, second, {'activity_end': 'end'}]
                if manual else [first, second, {'audio_stream_end': True}])
    assert calls == expected * 2


def test_endpointing_scope():
    assert manual_endpointing('developer', 'gemini-3.8-live')
    assert manual_endpointing('developer', 'models/gemini-3.8-live')
    # Verified 2026-12-06 on Vertex asia-south1: one activity window gives one complete turn,
    # while automatic detection answered mid-utterance at a pause.
    assert manual_endpointing('vertex', 'gemini-3.8-live')
    assert manual_endpointing('vertex', 'projects/p/locations/l/publishers/google/models/gemini-3.8-live')
    assert not manual_endpointing('developer', 'other-live-model')
