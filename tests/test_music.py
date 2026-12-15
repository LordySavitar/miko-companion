import asyncio
import base64

import numpy as np

from app import main
from app.music import MAX_CHUNK_BYTES, SAMPLE_RATE, MusicDetector


def _click_track(bpm: float, seconds: float, amp: float = 0.6) -> np.ndarray:
    size = int(SAMPLE_RATE * seconds)
    samples = np.zeros(size, dtype=np.float32)
    period = 60.0 / bpm
    click_len = int(SAMPLE_RATE * 0.035)
    cursor = 0.0
    while cursor < seconds:
        index = int(cursor * SAMPLE_RATE)
        if index + click_len <= size:
            t = np.arange(click_len, dtype=np.float32) / SAMPLE_RATE
            env = np.exp(-t * 45.0)
            burst = (
                np.sin(2 * np.pi * 880 * t) * env * amp
                + np.sin(2 * np.pi * 90 * t) * env * amp * 0.5
            )
            samples[index : index + click_len] += burst.astype(np.float32)
        cursor += period
    return np.clip(samples, -1.0, 1.0)


def _pcm_bytes(samples: np.ndarray, chunk: int = 4000) -> list[bytes]:
    chunks = []
    for start in range(0, len(samples), chunk):
        piece = np.clip(samples[start : start + chunk], -1.0, 1.0)
        chunks.append((piece * 32767).astype("<i2").tobytes())
    return chunks


def _feed_signal(
    samples: np.ndarray, *, sensitivity: float = 1.0
) -> list[dict]:
    detector = MusicDetector(sensitivity=sensitivity)
    return [
        detector.feed(chunk, sensitivity=sensitivity)
        for chunk in _pcm_bytes(samples)
    ]


def _band_track(bpm: float, seconds: float = 8.0, syncopated: bool = False) -> np.ndarray:
    """Batida com bumbo/caixa/chimbal + acorde sustentado, mais perto de música real."""
    n = int(SAMPLE_RATE * seconds)
    out = np.zeros(n, dtype=np.float32)
    beat = 60.0 / bpm
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    chord = (
        np.sin(2 * np.pi * 220 * t)
        + np.sin(2 * np.pi * 277.18 * t)
        + np.sin(2 * np.pi * 329.63 * t)
    ) * 0.035
    out += chord.astype(np.float32)

    def add(sample: np.ndarray, start: float) -> None:
        index = int(start * SAMPLE_RATE)
        if index >= n:
            return
        length = min(len(sample), n - index)
        out[index : index + length] += sample[:length]

    def tone(freq: float, dur: float, amp: float, decay: float) -> np.ndarray:
        tt = np.arange(int(dur * SAMPLE_RATE), dtype=np.float32) / SAMPLE_RATE
        return (
            np.sin(2 * np.pi * freq * tt) * np.exp(-tt * decay) * amp
        ).astype(np.float32)

    rng = np.random.default_rng(int(bpm))

    def noise_burst(dur: float, amp: float, decay: float, seed: int) -> np.ndarray:
        local = np.random.default_rng(seed)
        size = int(dur * SAMPLE_RATE)
        tt = np.arange(size, dtype=np.float32) / SAMPLE_RATE
        return (
            local.normal(0, 1, size).astype(np.float32) * np.exp(-tt * decay) * amp
        )

    kick = tone(70, 0.22, 0.55, 18.0)
    snare = noise_burst(0.12, 0.22, 30.0, 3) + tone(190, 0.12, 0.1, 28.0)
    hat = noise_burst(0.035, 0.06, 90.0, 7)
    for index in range(int(seconds / beat) + 1):
        start = index * beat
        if syncopated:
            if index % 4 in (0, 2):
                add(kick, start)
            elif index % 4 == 1:
                add(kick * 0.7, start + beat * 0.5)
            if index % 2 == 1:
                add(snare, start)
        else:
            if index % 4 in (0, 2):
                add(kick, start)
            elif index % 2 == 1:
                add(snare, start)
        add(hat * (1.0 if index % 2 == 0 else 0.65), start)
        add(hat * 0.55, start + beat * 0.5)
    out += rng.normal(0, 0.006, n).astype(np.float32)
    return np.clip(out, -1.0, 1.0)


def _dense_rock(bpm: float, seconds: float = 8.0) -> np.ndarray:
    """Mix denso/roque sintético: guitarra distorcida, baixo, bateria e ruído."""
    rng = np.random.default_rng(int(bpm))
    size = int(SAMPLE_RATE * seconds)
    out = np.zeros(size, dtype=np.float32)
    beat = 60.0 / bpm
    roots = (110.0, 123.47, 82.41, 98.0)
    for index in range(int(seconds / beat) + 1):
        start = int(index * beat * SAMPLE_RATE)
        end = min(size, int((index + 1) * beat * SAMPLE_RATE))
        if start >= size:
            break
        root = roots[(index // 4) % len(roots)]
        seg_t = np.arange(end - start, dtype=np.float32) / SAMPLE_RATE
        wave = np.zeros(end - start, dtype=np.float32)
        for freq, gain in ((root, 1.0), (root * 1.5, 0.7), (root * 2.0, 0.5)):
            for harmonic in range(1, 9):
                wave += gain * np.sin(
                    2 * np.pi * freq * harmonic * seg_t + harmonic * 0.7
                ) / (harmonic**0.8)
        out[start:end] += np.tanh(wave * 2.2).astype(np.float32) * 0.14
        out[start:end] += (
            np.sin(2 * np.pi * (root / 2) * seg_t) * 0.22
        ).astype(np.float32)
    time = np.arange(size, dtype=np.float32) / SAMPLE_RATE
    out += (
        np.sin(2 * np.pi * 330 * time) * 0.03
        + np.sin(2 * np.pi * 495 * time) * 0.02
    ).astype(np.float32)

    def add(sample: np.ndarray, start: float) -> None:
        index = int(start * SAMPLE_RATE)
        if index >= size:
            return
        length = min(len(sample), size - index)
        out[index : index + length] += sample[:length]

    def tone(freq: float, dur: float, amp: float, decay: float) -> np.ndarray:
        tt = np.arange(int(dur * SAMPLE_RATE), dtype=np.float32) / SAMPLE_RATE
        return (
            np.sin(2 * np.pi * freq * tt) * np.exp(-tt * decay) * amp
        ).astype(np.float32)

    def noise(dur: float, amp: float, decay: float, seed: int) -> np.ndarray:
        local = np.random.default_rng(seed)
        count = int(dur * SAMPLE_RATE)
        tt = np.arange(count, dtype=np.float32) / SAMPLE_RATE
        return (
            local.normal(0, 1, count).astype(np.float32) * np.exp(-tt * decay) * amp
        )

    kick = tone(65, 0.25, 0.55, 16)
    snare = noise(0.12, 0.32, 22, 5) + tone(200, 0.12, 0.15, 25)
    hat = noise(0.04, 0.12, 70, 9)
    crash = noise(0.8, 0.18, 4, 11)
    for index in range(int(seconds / beat) + 1):
        start = index * beat
        add(kick, start)
        if index % 2 == 1:
            add(snare, start)
        add(hat, start)
        add(hat * 0.7, start + beat * 0.5)
        if index % 8 == 0:
            add(crash, start)
    out += rng.normal(0, 0.015, size).astype(np.float32)
    peak = float(np.max(np.abs(out)))
    return np.clip(out / max(1.0, peak / 0.98), -1.0, 1.0)


def _speech_like(seconds: float = 5.0) -> np.ndarray:
    rng = np.random.default_rng(3)
    size = int(SAMPLE_RATE * seconds)
    samples = np.zeros(size, dtype=np.float32)
    cursor = 0.1
    while cursor < seconds - 0.4:
        duration = float(rng.uniform(0.08, 0.28))
        index = int(cursor * SAMPLE_RATE)
        length = int(duration * SAMPLE_RATE)
        t = np.arange(length, dtype=np.float32) / SAMPLE_RATE
        f0 = float(rng.uniform(110, 220))
        signal = (
            np.sin(2 * np.pi * f0 * t)
            + 0.5 * np.sin(2 * np.pi * f0 * 2 * t)
            + 0.2 * rng.normal(0, 1, length)
        )
        env = np.hanning(length)
        samples[index : index + length] += (signal * env * 0.25).astype(np.float32)
        cursor += duration + float(rng.uniform(0.03, 0.35))
    return samples


def test_detects_beat_tracks_and_mood():
    fast = _feed_signal(_click_track(120, 5.0))
    last = fast[-1]
    assert last["active"] is True
    assert abs(last["bpm"] - 120) <= 5
    assert last["mood"] == "happy"
    assert last["confidence"] >= 0.4
    assert last["energy"] > 0

    ninety = _feed_signal(_click_track(90, 5.0))[-1]
    assert ninety["active"] is True
    assert abs(ninety["bpm"] - 90) <= 5
    assert ninety["mood"] == "happy"

    slow = _feed_signal(_click_track(70, 5.0, amp=0.45))[-1]
    assert slow["active"] is True
    assert abs(slow["bpm"] - 70) <= 5
    assert slow["mood"] == "relaxed"


def test_polyphonic_and_syncopated_tracks_keep_accurate_bpm():
    for bpm, syncopated, expected_mood in (
        (72, False, "relaxed"),
        (110, False, "happy"),
        (128, True, "happy"),
        (155, True, "happy"),
    ):
        states = _feed_signal(_band_track(bpm, syncopated=syncopated))
        last = states[-1]
        assert last["active"] is True, (bpm, syncopated)
        assert abs(last["bpm"] - bpm) <= 3.0, (bpm, last["bpm"])
        assert last["mood"] == expected_mood, (bpm, last["mood"])
        assert 0.0 <= last["beat_phase"] <= 1.0
        assert any(state["beat"] for state in states), bpm


def test_dense_rock_mix_detects_tempo_70_to_170():
    for bpm, expected_mood in (
        (70, "relaxed"),
        (96, "happy"),
        (128, "happy"),
        (144, "happy"),
        (160, "happy"),
        (170, "happy"),
    ):
        states = _feed_signal(_dense_rock(bpm))
        last = states[-1]
        assert last["active"] is True, (bpm, last["debug"])
        assert abs(last["bpm"] - bpm) <= 3.0, (bpm, last["bpm"])
        assert last["mood"] == expected_mood, (bpm, last["mood"])
        debug = last["debug"]
        assert debug["frames"] > 0
        assert debug["sustain"] >= 0.6
        assert any(state["beat"] for state in states), bpm


def test_debug_diagnostics_fields():
    last = _feed_signal(_click_track(120, 3.0))[-1]
    debug = last["debug"]
    for key in (
        "rms",
        "raw_bpm",
        "confidence",
        "alignment",
        "sustain",
        "condition",
        "reason",
        "gates",
        "frames",
    ):
        assert key in debug, key
    assert set(debug["gates"]) == {"energy", "confidence", "alignment"}
    assert debug["reason"] in {"ok", "confirming"}


def test_ignores_silence_noise_and_speech_like_signal():
    silence = _feed_signal(np.zeros(SAMPLE_RATE * 4, dtype=np.float32))[-1]
    assert silence["active"] is False
    assert silence["mood"] == "neutral"

    noise_samples = (
        np.random.default_rng(2).normal(0, 0.15, SAMPLE_RATE * 5).astype(np.float32)
    )
    noise = _feed_signal(noise_samples)[-1]
    assert noise["active"] is False

    speech = _feed_signal(_speech_like())[-1]
    assert speech["active"] is False


def test_hysteresis_start_and_stop():
    detector = MusicDetector()
    chunks = _pcm_bytes(_click_track(120, 3.0))
    states = [detector.feed(chunk) for chunk in chunks]
    # 1 s (4 blocos) ainda não ativa
    assert states[3]["active"] is False
    assert states[-1]["active"] is True

    silence = np.zeros(4000, dtype="<i2").tobytes()
    after_1s = [detector.feed(silence) for _ in range(4)]
    assert after_1s[-1]["active"] is True  # histerese de saída
    after_5s = [detector.feed(silence) for _ in range(16)]
    assert after_5s[-1]["active"] is False


def test_sensitivity_changes_trigger_threshold():
    low_amp = _click_track(120, 4.0, amp=0.12)
    low = _feed_signal(low_amp, sensitivity=0.4)[-1]
    high = _feed_signal(low_amp, sensitivity=1.6)[-1]
    assert low["active"] is False
    assert high["active"] is True


def test_reset_clears_state():
    detector = MusicDetector()
    for chunk in _pcm_bytes(_click_track(120, 3.5)):
        detector.feed(chunk)
    assert detector.active is True
    detector.reset()
    assert detector.active is False
    assert detector.feed(b"")["active"] is False


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


def test_websocket_music_protocol(monkeypatch):
    calls = {"llm": 0}

    async def fail_complete(*args, **kwargs):
        calls["llm"] += 1
        raise AssertionError("música não deve chamar a LLM")

    monkeypatch.setattr(main.llm, "complete", fail_complete)
    conn = main.Connection(_FakeWS(), "music-session")
    counts = {"chunks": 0}

    async def scenario():
        chunks = _pcm_bytes(_click_track(120, 3.0))
        counts["chunks"] = len(chunks)
        for seq, chunk in enumerate(chunks):
            await conn.handle_music(
                {
                    "type": "music_audio",
                    "pcm": base64.b64encode(chunk).decode("ascii"),
                    "seq": seq,
                    "sensitivity": 1.0,
                }
            )
        # frame inválido é ignorado
        before = len(conn.ws.sent)
        await conn.handle_music({"type": "music_audio", "pcm": "lixo!"})
        await conn.handle_music(
            {
                "type": "music_audio",
                "pcm": base64.b64encode(b"\x00" * (MAX_CHUNK_BYTES + 2)).decode(),
            }
        )
        assert len(conn.ws.sent) == before

        await conn.handle_music({"type": "music_stop"})
        await conn.handle_music({"type": "music_audio", "pcm": ""})

    asyncio.run(scenario())
    states = [item for item in conn.ws.sent if item.get("type") == "music_state"]
    assert states and states[-1]["active"] is False
    assert states[-1]["seq"] is None
    assert states[-1]["debug"]["reason"] == "stopped"
    assert states[-1]["frames_received"] == counts["chunks"]
    assert conn.music_frames_received == 0
    assert any(item.get("active") is True for item in states[:-1])
    assert all(item.get("seq") is not None for item in states[:-1])
    assert all(item.get("frames_received") for item in states[:-1])
    assert all("debug" in item for item in states[:-1])
    assert calls["llm"] == 0
    assert not any(item.get("type") == "usage" for item in conn.ws.sent)
