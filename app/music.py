"""Detecção local de música ambiente (DSP com NumPy, sem LLM/nuvem).

Recebe blocos curtos de PCM 16 kHz mono do navegador, calcula energia, brilho,
planicidade e fluxo espectral (onsets), estima BPM por autocorrelação da
envelope de onsets e aplica histerese para distinguir música de fala/ruído.
Nenhum áudio é gravado: o histórico fica só na memória do processo.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Any

import numpy as np

SAMPLE_RATE = 16000
FRAME_SIZE = 400  # 25 ms
HOP_SIZE = 160  # 10 ms
FRAME_RATE = SAMPLE_RATE / HOP_SIZE  # 100 quadros/s
BPM_MIN = 60.0
BPM_MAX = 180.0
ACTIVATE_SECONDS = 2.0
DEACTIVATE_SECONDS = 3.5
MAX_CHUNK_BYTES = 8000  # 250 ms em int16 mono
HISTORY_SECONDS = 8.0


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


class MusicDetector:
    def __init__(self, sensitivity: float = 1.0) -> None:
        self.sample_rate = SAMPLE_RATE
        self.sensitivity = _clamp(sensitivity or 1.0, 0.3, 3.0)
        self._window = np.hanning(FRAME_SIZE).astype(np.float32)
        self._freqs = np.fft.rfftfreq(FRAME_SIZE, d=1.0 / SAMPLE_RATE)
        self.reset()

    def reset(self) -> None:
        self._buffer = np.empty(0, dtype=np.float32)
        self._prev_mag = np.zeros(FRAME_SIZE // 2 + 1, dtype=np.float32)
        max_frames = int(FRAME_RATE * HISTORY_SECONDS)
        recent_frames = int(FRAME_RATE * 1.2)
        self._onset: deque[float] = deque(maxlen=max_frames)
        self._rms: deque[float] = deque(maxlen=recent_frames)
        self._flat: deque[float] = deque(maxlen=recent_frames)
        self._centroid: deque[float] = deque(maxlen=recent_frames)
        self._on_time = 0.0
        self._off_time = 0.0
        self.active = False
        self._last_bpm = 0.0
        self._last_mood = "neutral"
        self._last_energy = 0.0
        self._last_confidence = 0.0
        self._last_phase = 0.0

    # ------------------------------------------------------------------ frames

    def _process_frame(self, frame: np.ndarray) -> None:
        rms = float(np.sqrt(np.mean(frame * frame)))
        spectrum = np.abs(np.fft.rfft(frame * self._window))
        mag_sum = float(np.sum(spectrum)) + 1e-6
        flux = float(
            np.sum(np.maximum(0.0, spectrum - self._prev_mag)) / mag_sum
        )
        self._prev_mag = spectrum
        centroid = float(np.sum(self._freqs * spectrum) / mag_sum)
        probabilities = spectrum / mag_sum + 1e-9
        flatness = float(
            np.exp(np.mean(np.log(probabilities))) / (np.mean(probabilities) + 1e-9)
        )
        onset = max(0.0, flux) * min(1.0, rms * 10.0)
        self._onset.append(onset)
        self._rms.append(rms)
        self._flat.append(flatness)
        self._centroid.append(centroid)

    # ----------------------------------------------------------------- análise

    def _analyze(self) -> tuple[float, float, float, float, float, float]:
        rms_arr = np.asarray(self._rms, dtype=np.float32)
        flat_arr = np.asarray(self._flat, dtype=np.float32)
        centroid_arr = np.asarray(self._centroid, dtype=np.float32)
        mean_rms = float(np.mean(rms_arr)) if rms_arr.size else 0.0
        mean_centroid = float(np.mean(centroid_arr)) if centroid_arr.size else 0.0
        mean_flat = float(np.mean(flat_arr)) if flat_arr.size else 1.0
        brightness = _clamp(mean_centroid / 4000.0, 0.0, 1.0)

        env = np.asarray(self._onset, dtype=np.float32)
        bpm = 0.0
        periodicity = 0.0
        phase = 0.0
        if env.size >= 32:
            centered = env - float(np.mean(env))
            energy_env = float(np.dot(centered, centered))
            min_lag = max(2, round(FRAME_RATE * 60.0 / BPM_MAX))
            max_lag = min(
                round(FRAME_RATE * 60.0 / BPM_MIN),
                centered.size - 8,
            )
            correlations: dict[int, float] = {}
            if max_lag >= min_lag and energy_env > 1e-9:
                for lag in range(min_lag, max_lag + 1):
                    left = centered[:-lag]
                    right = centered[lag:]
                    denom = math.sqrt(
                        float(np.dot(left, left)) * float(np.dot(right, right))
                    )
                    if denom > 1e-9:
                        correlations[lag] = float(np.dot(left, right) / denom)
            if correlations:
                best_lag = max(correlations, key=correlations.__getitem__)
                best_corr = correlations[best_lag]
                # Evita escolher o dobro do período (ex.: 60 em vez de 120 BPM).
                half = best_lag // 2
                if (
                    best_lag % 2 == 0
                    and half in correlations
                    and correlations[half] >= best_corr * 0.82
                ):
                    best_lag = half
                    best_corr = correlations[best_lag]
                bpm = 60.0 * FRAME_RATE / best_lag
                periodicity = _clamp(best_corr, 0.0, 1.0)
                raw_env = env[-best_lag:]
                if raw_env.size:
                    peak = int(np.argmax(raw_env))
                    frames_since = best_lag - 1 - peak
                    phase = _clamp(frames_since / max(1, best_lag), 0.0, 1.0)

        flat_factor = _clamp(1.0 - mean_flat * 0.55, 0.35, 1.0)
        energy = _clamp(mean_rms / 0.185, 0.0, 1.0)
        return (
            bpm,
            periodicity * flat_factor,
            energy,
            brightness,
            phase,
            mean_rms,
        )

    def _state(self) -> dict[str, Any]:
        energy = self._last_energy if self.active else 0.0
        confidence = self._last_confidence if self.active else 0.0
        bpm = self._last_bpm if self.active else 0.0
        mood = self._last_mood if self.active else "neutral"
        phase = self._last_phase if self.active else 0.0
        beat = bool(self.active and phase <= 0.18)
        return {
            "active": bool(self.active),
            "bpm": round(float(bpm), 1),
            "energy": round(float(energy), 3),
            "confidence": round(float(confidence), 3),
            "mood": mood,
            "beat": beat,
            "beat_phase": round(float(phase), 3),
        }

    def feed(self, pcm: bytes, *, sensitivity: float | None = None) -> dict[str, Any]:
        """Processa um bloco PCM int16le mono e devolve o estado atual."""
        if sensitivity is not None:
            self.sensitivity = _clamp(sensitivity, 0.3, 3.0)
        if not pcm:
            return self._state()
        if isinstance(pcm, (bytearray, memoryview)):
            pcm = bytes(pcm)
        if len(pcm) % 2:
            pcm = pcm[:-1]
        if not pcm:
            return self._state()
        samples = (
            np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        )
        duration = float(samples.size) / float(self.sample_rate)
        self._buffer = np.concatenate((self._buffer, samples))
        frames_done = 0
        while self._buffer.size >= FRAME_SIZE:
            frame = self._buffer[:FRAME_SIZE]
            self._process_frame(frame)
            self._buffer = self._buffer[HOP_SIZE:]
            frames_done += 1
        if frames_done == 0:
            return self._state()

        bpm, periodicity, energy, brightness, phase, mean_rms = self._analyze()
        factor = _clamp(self.sensitivity, 0.3, 3.0)
        energy_gate = 0.004 / math.sqrt(factor)
        period_gate = 0.36 / factor
        condition = (
            mean_rms >= energy_gate
            and bpm >= BPM_MIN - 2
            and bpm <= BPM_MAX + 2
            and periodicity >= period_gate
        )
        if not self.active:
            if condition:
                self._on_time += duration
            else:
                self._on_time = max(0.0, self._on_time - duration * 0.5)
            if self._on_time >= ACTIVATE_SECONDS:
                self.active = True
                self._on_time = 0.0
                self._off_time = 0.0
        else:
            if condition:
                self._off_time = 0.0
            else:
                self._off_time += duration
            if self._off_time >= DEACTIVATE_SECONDS:
                self.active = False
                self._off_time = 0.0
                self._on_time = 0.0

        if bpm > 0:
            self._last_bpm = bpm
        if self.active:
            self._last_energy = energy
            self._last_confidence = periodicity
            self._last_phase = phase
            if (self._last_bpm < 80 and energy < 0.45) or (
                self._last_bpm < 78 and brightness < 0.5
            ):
                self._last_mood = "relaxed"
            else:
                self._last_mood = "happy"
        else:
            self._last_energy = 0.0
            self._last_confidence = 0.0
            self._last_phase = 0.0
            self._last_bpm = 0.0
            self._last_mood = "neutral"
        return self._state()
