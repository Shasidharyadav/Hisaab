"""Explicit push-to-talk boundaries for Developer API Gemini 3.8 Live."""

def manual_endpointing(provider, model):
    # One mic press is one turn. Verified on Vertex (asia-south1) and the Developer API for
    # gemini-3.8-live: automatic detection answered mid-utterance at a pause, then again.
    return provider in ('developer', 'vertex') and model.rsplit('/', 1)[-1] == 'gemini-3.8-live'


class AudioTurnInput:
    def __init__(self, session, types, *, manual):
        self.session = session
        self.types = types
        self.manual = manual
        self.active = False

    async def send(self, pcm):
        if not pcm:
            return
        if not self.active:
            if self.manual:
                await self.session.send_realtime_input(activity_start=self.types.ActivityStart())
            self.active = True
        await self.session.send_realtime_input(
            audio=self.types.Blob(data=pcm, mime_type='audio/pcm;rate=16000'))

    async def end(self):
        if not self.active:
            return
        self.active = False
        if self.manual:
            await self.session.send_realtime_input(activity_end=self.types.ActivityEnd())
        else:
            await self.session.send_realtime_input(audio_stream_end=True)
