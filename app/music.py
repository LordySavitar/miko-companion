"""Detecção local de música ambiente (DSP v2 com NumPy, sem LLM/nuvem).

Recebe blocos curtos de PCM 16 kHz mono do navegador. O detector usa fluxo
espectral logarítmico em bandas, autocorrelação harmônica com prior de tempo,
alinhamento de fases dos onsets e um beat tracker com fase suavizada. Nenhum
áudio é gravado: o histórico fica só na memória do processo.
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
BPM_MIN = 50.0
BPM_MAX = 200.0
BPM_PRIOR = 118.0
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
        self._low_mask = self._freqs < 250.0
        self._mid_mask = (self._freqs >= 250.0) & (self._freqs < 2000.0)
        self._high_mask = self._freqs >= 2000.0
        self.reset()

    def reset(self) -> None:
        self._buffer = np.empty(0, dtype=np.float32)
        self._prev_log_energy = np.zeros(3, dtype=np.float32)
        self._primed = False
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
        self._last_beat = False
        self._bpm_history: deque[float] = deque(maxlen=7)
        self._frame_count = 0
        self._debug = {
            "rms": 0.0,
            "raw_bpm": 0.0,
            "confidence": 0.0,
            "alignment": 0.0,
            "condition": False,
            "gates": {},
            "frames": 0,
        }

    # ------------------------------------------------------------------ frames

    def _process_frame(self, frame: np.ndarray) -> None:
        self._frame_count += 1
        rms = float(np.sqrt(np.mean(frame * frame)))
        spectrum = np.abs(np.fft.rfft(frame * self._window))
        mag_sum = float(np.sum(spectrum)) + 1e-6

        # Fluxo de energia logarítmica por bandas (grave/médio/agudo): dá mais
        # peso ao bumbo/baixo, o que segura a batida em rock/música densa sem
        # deixar guitarras distorcidas e pratos mascararem o pulso.
        power = spectrum * spectrum
        band_energy = np.array(
            [
                float(np.sum(power[self._low_mask])),
                float(np.sum(power[self._mid_mask])),
                float(np.sum(power[self._high_mask])),
            ],
            dtype=np.float32,
        )
        log_energy = np.log1p(band_energy * 8000.0)
        if not self._primed:
            self._primed = True
            self._prev_log_energy = log_energy
            onset = 0.0
        else:
            diff = np.maximum(0.0, log_energy - self._prev_log_energy)
            self._prev_log_energy = log_energy
            flux = 1.4 * float(diff[0]) + 0.5 * float(diff[1]) + 0.2 * float(diff[2])
            onset = flux * min(1.0, rms * 9.0)

        centroid = float(np.sum(self._freqs * spectrum) / mag_sum)
        probabilities = spectrum / mag_sum + 1e-9
        flatness = float(
            np.exp(np.mean(np.log(probabilities))) / (np.mean(probabilities) + 1e-9)
        )
        self._onset.append(onset)
        self._rms.append(rms)
        self._flat.append(flatness)
        self._centroid.append(centroid)

    # ----------------------------------------------------------------- análise

    @staticmethod
    def _corr_at(corr: dict[int, float], lag: float, min_lag: int, max_lag: int) -> float:
        if lag < min_lag or lag > max_lag:
            return 0.0
        low = math.floor(lag)
        high = min(max_lag, low + 1)
        frac = lag - low
        left = corr.get(low, 0.0)
        if high == low:
            return left
        return left * (1.0 - frac) + corr.get(high, 0.0) * frac

    @staticmethod
    def _alignment_score(env: np.ndarray, period: float) -> tuple[float, float]:
        """Retorna (concentração de fase 0..1, fase do último beat) para um período em quadros."""
        if env.size < 16 or period < 3.0:
            return 0.0, 0.0
        weights = env.astype(np.float64) ** 2
        total = float(np.sum(weights))
        if total <= 1e-12:
            return 0.0, 0.0
        indices = np.arange(env.size, dtype=np.float64)
        angles = (2.0 * math.pi / period) * np.mod(indices, period)
        vector = np.sum(weights * np.exp(-1j * angles))
        concentration = float(abs(vector) / total)
        if concentration <= 1e-9:
            return 0.0, 0.0
        # Pico médio ponderado da envelope dentro do período.
        peak_phase = (math.atan2(vector.imag, vector.real) / (2.0 * math.pi)) % 1.0
        last_frame = float(env.size - 1)
        beat_phase = ((last_frame / period) - peak_phase) % 1.0
        return concentration, float(beat_phase)

    def _analyze(self) -> tuple[float, float, float, float, float, float, float]:
        rms_arr = np.asarray(self._rms, dtype=np.float32)
        flat_arr = np.asarray(self._flat, dtype=np.float32)
        centroid_arr = np.asarray(self._centroid, dtype=np.float32)
        mean_rms = float(np.mean(rms_arr)) if rms_arr.size else 0.0
        mean_centroid = float(np.mean(centroid_arr)) if centroid_arr.size else 0.0
        mean_flat = float(np.mean(flat_arr)) if flat_arr.size else 1.0
        brightness = _clamp(mean_centroid / 4000.0, 0.0, 1.0)

        raw_env = np.asarray(self._onset, dtype=np.float64)
        if raw_env.size < 64:
            return 0.0, 0.0, _clamp(mean_rms / 0.185, 0.0, 1.0), brightness, 0.0, mean_rms, 0.0

        # Subtrai a média móvel (~0.15 s) para destacar ataques reais e reduzir
        # o ruído constante de música densa/compressão/ruído de fundo.
        window = 15
        padded = np.pad(raw_env, (window, window), mode="edge")
        kernel = np.ones(2 * window + 1, dtype=np.float64) / (2 * window + 1)
        baseline = np.convolve(padded, kernel, mode="valid")
        env = np.maximum(0.0, raw_env - 0.8 * baseline).astype(np.float32)

        centered = env - float(np.mean(env))
        min_lag = max(8, round(FRAME_RATE * 60.0 / BPM_MAX))
        # Exige pelo menos dois trechos comparáveis para a autocorrelação não
        # confundir rajadas curtas (fala, tosse) com um pulso estável.
        max_lag = min(round(FRAME_RATE * 60.0 / BPM_MIN), centered.size // 2)
        if max_lag < min_lag or float(np.dot(centered, centered)) <= 1e-9:
            return 0.0, 0.0, _clamp(mean_rms / 0.185, 0.0, 1.0), brightness, 0.0, mean_rms, 0.0

        corr: dict[int, float] = {}
        for lag in range(min_lag, max_lag + 1):
            left = centered[:-lag]
            right = centered[lag:]
            denom = math.sqrt(
                float(np.dot(left, left)) * float(np.dot(right, right))
            )
            corr[lag] = float(np.dot(left, right) / denom) if denom > 1e-9 else 0.0

        candidates: list[tuple[float, float]] = []
        steps = round((BPM_MAX - BPM_MIN) / 0.5)
        for index in range(steps + 1):
            bpm = BPM_MIN + index * 0.5
            lag = 60.0 * FRAME_RATE / bpm
            base = self._corr_at(corr, lag, min_lag, max_lag)
            if base <= 0.0:
                continue
            weighted = base
            weight_sum = 1.0
            for multiple, weight in ((2.0, 0.4), (3.0, 0.15)):
                value = self._corr_at(corr, lag * multiple, min_lag, max_lag)
                if value > 0.0:
                    weighted += weight * value
                    weight_sum += weight
            ac_score = weighted / weight_sum
            prior = math.exp(-0.5 * (math.log2(bpm / BPM_PRIOR) / 0.85) ** 2)
            candidates.append((bpm, ac_score * prior))

        if not candidates:
            return 0.0, 0.0, _clamp(mean_rms / 0.185, 0.0, 1.0), brightness, 0.0, mean_rms, 0.0

        # Avalia concentração de fase dos melhores candidatos e também de suas
        # relações de oitava (metade/dobro, 2/3, 3/2) para desambiguar o pulso.
        ranked = sorted(candidates, key=lambda item: item[1], reverse=True)
        shortlist: list[tuple[float, float]] = []
        for bpm, score in ranked:
            if all(abs(bpm - chosen[0]) > 2.5 for chosen in shortlist):
                shortlist.append((bpm, score))
            if len(shortlist) >= 12:
                break
        top_bpms = [bpm for bpm, _ in shortlist[:6]]
        for base_bpm in top_bpms:
            for ratio in (0.5, 2.0, 0.6667, 1.5):
                related = round(base_bpm * ratio * 2.0) / 2.0
                if not (BPM_MIN <= related <= BPM_MAX):
                    continue
                if any(abs(related - chosen[0]) <= 2.5 for chosen in shortlist):
                    continue
                shortlist.append((related, 0.0))

        best_bpm = 0.0
        best_score = 0.0
        best_alignment = 0.0
        best_phase = 0.0
        for bpm, ac_prior in shortlist:
            period = 60.0 * FRAME_RATE / bpm
            alignment, phase = self._alignment_score(env, period)
            alignment_factor = 0.2 + 0.8 * _clamp(alignment, 0.0, 1.0)
            combined = ac_prior * alignment_factor
            if combined > best_score:
                best_bpm = bpm
                best_score = combined
                best_alignment = alignment
                best_phase = phase

        # Música densa/roque tem planicidade alta; usa só um desconto suave para
        # não derrubar a confiança quando a batida está bem alinhada.
        flat_factor = _clamp(1.0 - mean_flat * 0.18, 0.78, 1.0)
        confidence = _clamp(best_score * flat_factor, 0.0, 1.0)
        energy = _clamp(mean_rms / 0.185, 0.0, 1.0)
        return (
            best_bpm,
            confidence,
            energy,
            brightness,
            best_phase,
            mean_rms,
            best_alignment,
        )

    def _state(self) -> dict[str, Any]:
        energy = self._last_energy if self.active else 0.0
        confidence = self._last_confidence if self.active else 0.0
        bpm = self._last_bpm if self.active else 0.0
        mood = self._last_mood if self.active else "neutral"
        phase = self._last_phase if self.active else 0.0
        beat = bool(self.active and self._last_beat)
        debug = dict(self._debug)
        debug["frames"] = self._frame_count
        return {
            "active": bool(self.active),
            "bpm": round(float(bpm), 1),
            "energy": round(float(energy), 3),
            "confidence": round(float(confidence), 3),
            "mood": mood,
            "beat": beat,
            "beat_phase": round(float(phase), 3),
            "debug": debug,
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
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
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

        (
            bpm_raw,
            confidence,
            energy,
            brightness,
            phase_hint,
            mean_rms,
            alignment,
        ) = self._analyze()
        factor = _clamp(self.sensitivity, 0.3, 3.0)
        energy_gate = 0.004 / math.sqrt(factor)
        confidence_gate = 0.10 / factor
        alignment_gate = 0.28 / math.sqrt(factor)
        rms_recent = np.asarray(self._rms, dtype=np.float32)
        if rms_recent.size:
            level = max(0.0008, mean_rms * 0.15)
            sustain = float(np.mean(rms_recent >= level))
        else:
            sustain = 0.0
        steady = sustain >= 0.6
        clear_beat = confidence >= max(0.38 / math.sqrt(factor), confidence_gate * 3.0)
        gates_ok = (
            mean_rms >= energy_gate
            and BPM_MIN - 2 <= bpm_raw <= BPM_MAX + 2
            and confidence >= confidence_gate
            and alignment >= alignment_gate
        )
        condition = gates_ok and (steady or clear_beat)
        if mean_rms < energy_gate:
            reason = "low_energy"
        elif not (BPM_MIN - 2 <= bpm_raw <= BPM_MAX + 2):
            reason = "no_bpm"
        elif confidence < confidence_gate:
            reason = "low_confidence"
        elif alignment < alignment_gate:
            reason = "irregular_beat"
        elif not (steady or clear_beat):
            # Fala e sons picados passam pelo ritmo às vezes, mas têm muitas
            # pausas; música contínua (ou batida muito clara) não.
            reason = "intermittent_sound"
        elif not self.active:
            reason = "confirming"
        else:
            reason = "ok"
        self._debug = {
            "rms": round(mean_rms, 5),
            "raw_bpm": round(bpm_raw, 1),
            "confidence": round(confidence, 3),
            "alignment": round(alignment, 3),
            "sustain": round(sustain, 2),
            "condition": bool(condition),
            "reason": reason,
            "gates": {
                "energy": round(energy_gate, 5),
                "confidence": round(confidence_gate, 3),
                "alignment": round(alignment_gate, 3),
            },
            "frames": self._frame_count,
        }

        self._last_beat = False
        was_active = self.active
        if not self.active:
            if condition:
                self._on_time += duration
            else:
                self._on_time = max(0.0, self._on_time - duration * 0.5)
            if self._on_time >= ACTIVATE_SECONDS:
                self.active = True
                self._on_time = 0.0
                self._off_time = 0.0
                self._bpm_history.clear()
                if bpm_raw > 0:
                    self._bpm_history.append(bpm_raw)
        else:
            if condition:
                self._off_time = 0.0
                if bpm_raw > 0:
                    self._bpm_history.append(bpm_raw)
            else:
                self._off_time += duration
            if self._off_time >= DEACTIVATE_SECONDS:
                self.active = False
                self._off_time = 0.0
                self._on_time = 0.0
                self._bpm_history.clear()

        if self.active:
            if self._bpm_history:
                smoothed_bpm = float(np.median(np.asarray(self._bpm_history)))
            else:
                smoothed_bpm = bpm_raw
            self._last_bpm = smoothed_bpm
            self._last_energy = energy
            self._last_confidence = confidence
            if not was_active:
                self._last_phase = phase_hint % 1.0
            else:
                advance = duration * (smoothed_bpm / 60.0)
                wrapped = (self._last_phase + advance) >= 1.0
                self._last_beat = wrapped
                self._last_phase = (self._last_phase + advance) % 1.0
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
            self._last_beat = False
        return self._state()
