/* Maestro de dança compartilhado entre o Live2D e o avatar embutido.
   - Converte o BPM detectado em movimento natural: até ~98 BPM balança por
     tempo; a partir de ~102 BPM usa half-time (um ciclo a cada 2 tempos). Em
     120 BPM isso dá 60 ciclos/min (1 ciclo por segundo), em vez de 120.
   - Mantém fase local contínua com PLL suave na fase do servidor (sem saltos
     a cada bloco de 250 ms) e camadas de balanço + pulso de batida + acento
     de compasso aproximado.
   - resolveExpression centraliza a prioridade: fala/TTS e emoção de voz
     sempre vencem a expressão facial da música. */
(function () {
  "use strict";

  const HALF_TIME_ON = 100;
  const HALF_TIME_OFF = 96;
  const PULSE_ATTACK = 0.05;
  const PULSE_DECAY = 3.6;
  const PLL_GAIN = 0.25;
  const SWAY_PLL_GAIN = 0.9;
  const SWAY_MAX_CORRECTION = 0.35; // ciclos por segundo

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function mod1(value) {
    return ((value % 1) + 1) % 1;
  }

  function circularError(target, current) {
    let error = target - current;
    error -= Math.round(error);
    return error;
  }

  function resolveExpression(input) {
    const opts = input || {};
    const presence = opts.presence || "idle";
    const voiceEmotion = opts.voiceEmotion || "neutral";
    const musicMood = opts.musicMood === "relaxed" ? "relaxed" : "happy";
    const musicWeight = clamp(Number(opts.musicWeight) || 0, 0, 1);
    const voicePriority =
      presence === "talking" || (Boolean(voiceEmotion) && voiceEmotion !== "neutral");
    let emotion = "neutral";
    if (voicePriority) {
      emotion =
        presence === "talking" && voiceEmotion === "neutral" ? "neutral" : voiceEmotion;
      if (!emotion) emotion = "neutral";
    } else if (presence !== "thinking" && musicWeight >= 0.5) {
      emotion = musicMood;
    }
    const allowMusicFace = !voicePriority && presence !== "thinking";
    return {
      emotion,
      musicFaceWeight: allowMusicFace ? musicWeight : 0,
      voicePriority,
    };
  }

  function create() {
    const state = {
      active: false,
      targetBpm: 96,
      bpm: 96,
      targetEnergy: 0,
      energy: 0,
      targetConfidence: 0,
      confidence: 0,
      mood: "neutral",
      serverPhase: 0,
      weight: 0,
      divisor: 1,
      beatPos: 0,
      swayPos: 0,
      swayCps: 0,
      pendingSync: false,
    };

    function setMusic(next) {
      const patch = next || {};
      const wasActive = state.active;
      state.active = Boolean(patch.active);
      if (!state.active) {
        if (!state.targetBpm) state.targetBpm = state.bpm || 96;
        state.pendingSync = false;
        return;
      }
      const rawBpm = Number(patch.bpm) || 0;
      const nextBpm = rawBpm > 0 ? clamp(rawBpm, 45, 220) : state.bpm || 96;
      state.targetBpm = nextBpm;
      state.targetEnergy = clamp(Number(patch.energy) || 0, 0, 1);
      state.targetConfidence = clamp(Number(patch.confidence) || 0, 0, 1);
      state.mood = patch.mood === "relaxed" ? "relaxed" : "happy";
      state.serverPhase = clamp(Number(patch.beat_phase) || 0, 0, 0.9999);
      if (!wasActive) {
        // Ao entrar na música, alinha imediatamente com a fase detectada.
        state.bpm = nextBpm;
        state.energy = state.targetEnergy;
        state.confidence = state.targetConfidence;
        state.divisor = nextBpm >= HALF_TIME_ON ? 2 : 1;
        state.beatPos = state.serverPhase;
        state.swayPos = (state.serverPhase / state.divisor) % 1;
        state.swayCps = state.bpm / (60 * state.divisor);
        state.pendingSync = false;
      } else {
        // A fase do servidor é uma amostra do bloco atual: aplica uma correção
        // suave só no próximo update, sem puxar a fase para um valor antigo
        // durante os 250 ms seguintes.
        state.pendingSync = true;
      }
    }

    function snapshot() {
      const beatFrac = mod1(state.beatPos);
      const beatIndex = Math.floor(state.beatPos);
      const barBeat = ((beatIndex % 4) + 4) % 4;
      const accent = barBeat === 0 ? 1 : barBeat === 2 ? 0.78 : 0.58;
      const attack = Math.min(1, beatFrac / PULSE_ATTACK);
      const decay =
        beatFrac <= PULSE_ATTACK
          ? 1
          : Math.exp(-PULSE_DECAY * (beatFrac - PULSE_ATTACK));
      const pulse = attack * decay * accent;
      const swayPhase = mod1(state.swayPos);
      const sway = Math.sin(swayPhase * Math.PI * 2);
      const tempoDamp =
        state.bpm > 140 ? clamp(1 - (state.bpm - 140) / 420, 0.72, 1) : 1;
      const moodDamp = state.mood === "relaxed" ? 0.82 : 1;
      const energyAmp = clamp(0.4 + 0.8 * state.energy, 0.4, 1.2);
      const confidenceAmp = clamp(0.72 + 0.28 * state.confidence, 0.72, 1);
      const intensity =
        state.weight * energyAmp * confidenceAmp * tempoDamp * moodDamp;
      return {
        active: state.active,
        weight: state.weight,
        bpm: state.bpm,
        targetBpm: state.targetBpm,
        energy: state.energy,
        confidence: state.confidence,
        mood: state.mood,
        danceBpm: state.bpm / state.divisor,
        swayCpm: state.bpm / state.divisor,
        swayCps: state.swayCps,
        divisor: state.divisor,
        beat: beatFrac,
        barBeat,
        accent,
        pulse,
        sway,
        swayPhase,
        intensity,
      };
    }

    function update(dt, presence) {
      const step = clamp(Number(dt) || 0, 0, 0.25);
      const presenceValue = presence || "idle";
      const targetWeight = state.active
        ? presenceValue === "talking"
          ? 0
          : presenceValue === "thinking"
            ? 0.35
            : 1
        : 0;
      const fadeRate =
        targetWeight > state.weight
          ? 3.2
          : presenceValue === "talking"
            ? 12
            : 3.2;
      state.weight += (targetWeight - state.weight) * Math.min(1, step * fadeRate);
      if (state.weight < 0.002 && targetWeight === 0) state.weight = 0;

      if (step > 0) {
        state.bpm += (state.targetBpm - state.bpm) * Math.min(1, step * 2.0);
        state.energy += (state.targetEnergy - state.energy) * Math.min(1, step * 3.0);
        state.confidence +=
          (state.targetConfidence - state.confidence) * Math.min(1, step * 2.5);
        if (!Number.isFinite(state.bpm) || state.bpm <= 0) state.bpm = 96;
        if (state.active) {
          if (state.divisor === 1 && state.targetBpm >= HALF_TIME_ON) {
            state.divisor = 2;
          } else if (state.divisor === 2 && state.targetBpm < HALF_TIME_OFF) {
            state.divisor = 1;
          }
        }
        if (state.active || state.weight > 0.001) {
          if (state.active && state.pendingSync) {
            state.pendingSync = false;
            const error = circularError(state.serverPhase, mod1(state.beatPos));
            state.beatPos += clamp(error * PLL_GAIN, -0.12, 0.12);
          }
          state.beatPos += (state.bpm / 60) * step;
          const targetSwayCps = state.bpm / (60 * state.divisor);
          if (state.active) {
            state.swayCps +=
              (targetSwayCps - state.swayCps) * Math.min(1, step * 3.0);
          } else if (state.swayCps <= 0) {
            state.swayCps = targetSwayCps;
          }
          state.swayPos += state.swayCps * step;
          if (state.active) {
            const targetSway = mod1(state.beatPos / state.divisor);
            const error = circularError(targetSway, mod1(state.swayPos));
            const correction = clamp(
              error * Math.min(1, step * SWAY_PLL_GAIN),
              -step * SWAY_MAX_CORRECTION,
              step * SWAY_MAX_CORRECTION
            );
            state.swayPos += correction;
          }
        }
      }
      return snapshot();
    }

    return {
      setMusic,
      update,
      motion: snapshot,
      active: () => state.active,
      resolveExpression,
    };
  }

  window.MikoDance = { create, resolveExpression };
})();
