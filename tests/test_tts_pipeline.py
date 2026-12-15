import asyncio
import base64

from app import main


class FakeWS:
    def __init__(self):
        self.payloads = []

    async def send_json(self, payload):
        self.payloads.append(payload)


def _connection():
    return main.Connection(FakeWS(), "pipeline-test")


def test_speaker_sends_audio_in_order(monkeypatch):
    monkeypatch.setattr(main.tts, "backend", "auto")
    monkeypatch.setattr(main.settings.offline, "force_local", False)

    async def fake_synth(text, **kwargs):
        await asyncio.sleep(0.01)
        return text.encode(), "audio/wav"

    monkeypatch.setattr(main.tts, "synth", fake_synth)
    conn = _connection()
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def run():
        for sentence in ("A", "B", "C"):
            queue.put_nowait(sentence)
        queue.put_nowait(None)
        await conn._speaker(queue)

    asyncio.run(run())

    audio = [
        base64.b64decode(item["data"]).decode()
        for item in conn.ws.payloads
        if item["type"] == "audio"
    ]
    assert audio == ["A", "B", "C"]
    assert conn.ws.payloads[-1]["type"] == "done"


def test_speaker_skips_empty_sentences_and_survives_errors(monkeypatch):
    monkeypatch.setattr(main.tts, "backend", "auto")
    monkeypatch.setattr(main.settings.offline, "force_local", False)

    async def fake_synth(text, **kwargs):
        if text == "B":
            raise RuntimeError("falha simulada")
        return text.encode(), "audio/wav"

    monkeypatch.setattr(main.tts, "synth", fake_synth)
    conn = _connection()
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def run():
        for sentence in ("A", "*sorri*", "B", "C"):
            queue.put_nowait(sentence)
        queue.put_nowait(None)
        await conn._speaker(queue)

    asyncio.run(run())

    audio = [
        base64.b64decode(item["data"]).decode()
        for item in conn.ws.payloads
        if item["type"] == "audio"
    ]
    assert audio == ["A", "C"]
    assert conn.ws.payloads[-1]["type"] == "done"


def test_speaker_audio_carries_seq_and_emotion(monkeypatch):
    monkeypatch.setattr(main.tts, "backend", "auto")
    monkeypatch.setattr(main.settings.offline, "force_local", False)

    async def fake_synth(text, **kwargs):
        return text.encode(), "audio/wav"

    monkeypatch.setattr(main.tts, "synth", fake_synth)
    conn = _connection()
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def run():
        for sentence in ("Que bom!", "Sinto muito.", "(sorri) Deixa comigo."):
            queue.put_nowait(sentence)
        queue.put_nowait(None)
        await conn._speaker(queue)

    asyncio.run(run())

    audio = [item for item in conn.ws.payloads if item["type"] == "audio"]
    assert [item["seq"] for item in audio] == [0, 1, 2]
    assert [item["emotion"] for item in audio] == ["happy", "sad", "happy"]
