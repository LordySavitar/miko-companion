/* Captura opt-in para o Modo música.
   Fontes: microfone (ambiente) ou áudio do PC (aba/tela com “Compartilhar áudio”).
   O áudio é reduzido para PCM 16 kHz mono em blocos de 250 ms e enviado só para
   o servidor local da Miko via WebSocket; nada é gravado nem enviado à nuvem. */
(function () {
  "use strict";

  const TARGET_RATE = 16000;
  const CHUNK_SAMPLES = 4000; // 250 ms a 16 kHz

  const WORKLET_SOURCE = `
    class MikoMusicTap extends AudioWorkletProcessor {
      constructor() {
        super();
        this.buffer = new Float32Array(4096);
        this.length = 0;
      }
      process(inputs) {
        const input = inputs[0];
        if (!input || !input[0]) return true;
        const channel = input[0];
        let offset = 0;
        while (offset < channel.length) {
          const take = Math.min(this.buffer.length - this.length, channel.length - offset);
          this.buffer.set(channel.subarray(offset, offset + take), this.length);
          this.length += take;
          offset += take;
          if (this.length >= this.buffer.length) {
            this.port.postMessage(this.buffer.slice(0));
            this.length = 0;
          }
        }
        return true;
      }
    }
    registerProcessor("miko-music-tap", MikoMusicTap);
  `;

  function systemSupported() {
    return Boolean(
      navigator.mediaDevices &&
        typeof navigator.mediaDevices.getDisplayMedia === "function"
    );
  }

  function bytesToBase64(bytes) {
    let binary = "";
    const step = 0x8000;
    for (let index = 0; index < bytes.length; index += step) {
      binary += String.fromCharCode.apply(
        null,
        bytes.subarray(index, Math.min(bytes.length, index + step))
      );
    }
    return btoa(binary);
  }

  function downsample(samples, inputRate) {
    if (inputRate <= TARGET_RATE) return samples;
    const ratio = inputRate / TARGET_RATE;
    const outLength = Math.floor(samples.length / ratio);
    const out = new Float32Array(outLength);
    for (let index = 0; index < outLength; index += 1) {
      const start = Math.floor(index * ratio);
      const end = Math.min(
        samples.length,
        Math.max(start + 1, Math.floor((index + 1) * ratio))
      );
      let sum = 0;
      for (let cursor = start; cursor < end; cursor += 1) sum += samples[cursor];
      out[index] = sum / Math.max(1, end - start);
    }
    return out;
  }

  function encodePcm16(samples) {
    const buffer = new ArrayBuffer(samples.length * 2);
    const view = new DataView(buffer);
    for (let index = 0; index < samples.length; index += 1) {
      const value = Math.max(-1, Math.min(1, samples[index]));
      view.setInt16(
        index * 2,
        value < 0 ? Math.round(value * 0x8000) : Math.round(value * 0x7fff),
        true
      );
    }
    return bytesToBase64(new Uint8Array(buffer));
  }

  async function encodeFile(file, maxSeconds) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) throw new Error("AudioContext indisponível");
    if (!file) throw new Error("Escolha um arquivo de áudio");
    const limit = Math.max(1, Math.min(60, Number(maxSeconds) || 20));
    const arrayBuffer = await file.arrayBuffer();
    const decodeCtx = new AC();
    let buffer;
    try {
      buffer = await decodeCtx.decodeAudioData(arrayBuffer);
    } catch (err) {
      throw new Error(
        "Não consegui decodificar este arquivo (use WAV, MP3, OGG ou M4A válido)"
      );
    } finally {
      try {
        decodeCtx.close();
      } catch (_) {
        /* contexto já fechado */
      }
    }
    if (!buffer) throw new Error("Não consegui decodificar este arquivo de áudio");
    const sampleRate = buffer.sampleRate;
    const total = Math.min(buffer.length, Math.floor(sampleRate * limit));
    if (total < sampleRate * 0.5) throw new Error("Áudio curto demais");
    const mono = new Float32Array(total);
    const channelCount = Math.max(1, buffer.numberOfChannels || 1);
    for (let channel = 0; channel < channelCount; channel += 1) {
      const data = buffer.getChannelData(channel);
      for (let index = 0; index < total; index += 1) {
        mono[index] += data[index] / channelCount;
      }
    }
    const pcm = downsample(mono, sampleRate);
    const frames = [];
    for (let offset = 0; offset < pcm.length; offset += CHUNK_SAMPLES) {
      const piece = new Float32Array(CHUNK_SAMPLES);
      piece.set(pcm.subarray(offset, Math.min(pcm.length, offset + CHUNK_SAMPLES)));
      frames.push(encodePcm16(piece));
    }
    return {
      frames,
      seconds: pcm.length / TARGET_RATE,
      sourceRate: sampleRate,
      channels: channelCount,
    };
  }

  function create(options) {
    const opts = options || {};
    const pending = new Float32Array(CHUNK_SAMPLES);
    let pendingLength = 0;
    let enabled = false;
    let paused = false;
    let sensitivity = 1.0;
    let currentSource = "mic";
    let micSuspended = false;
    let captureStream = null;
    let audioStream = null;
    let ctx = null;
    let source = null;
    let node = null;
    let sink = null;
    let usingWorklet = false;
    let seq = 0;
    let framesSent = 0;
    let lastFrameAt = 0;
    let lastRms = 0;
    let enabledAt = 0;
    let resuming = false;
    let lastStatus = "off";
    let lastDetail = "";
    let probe = null;

    function status(state, detail) {
      const text = detail || "";
      if (state === lastStatus && text === lastDetail) return;
      lastStatus = state;
      lastDetail = text;
      if (opts.onStatus) opts.onStatus(state, text);
    }

    function notifyStop() {
      if (opts.onStop) opts.onStop();
    }

    function pushSamples(samples, inputRate) {
      if (!enabled || paused || micSuspended) return;
      const down = downsample(samples, inputRate);
      let offset = 0;
      while (offset < down.length) {
        const take = Math.min(CHUNK_SAMPLES - pendingLength, down.length - offset);
        pending.set(down.subarray(offset, offset + take), pendingLength);
        pendingLength += take;
        offset += take;
        if (pendingLength >= CHUNK_SAMPLES) {
          const chunk = pending.slice(0, CHUNK_SAMPLES);
          pendingLength = 0;
          seq += 1;
          framesSent += 1;
          lastFrameAt = performance.now();
          let sum = 0;
          for (let index = 0; index < CHUNK_SAMPLES; index += 1) {
            const value = chunk[index];
            sum += value * value;
          }
          const rms = Math.sqrt(sum / CHUNK_SAMPLES);
          lastRms = rms;
          if (probe) {
            probe.frames += 1;
            probe.rmsSum += rms;
            if (rms > probe.peak) probe.peak = rms;
          }
          if (lastStatus === "stalled") status("listening");
          if (opts.onFrame) opts.onFrame(encodePcm16(chunk), seq, sensitivity);
        }
      }
    }

    function stopNodes() {
      const oldSource = source;
      const oldNode = node;
      const oldSink = sink;
      const oldCapture = captureStream;
      const oldAudio = audioStream;
      const oldCtx = ctx;
      source = null;
      node = null;
      sink = null;
      captureStream = null;
      audioStream = null;
      ctx = null;
      usingWorklet = false;
      pendingLength = 0;
      try {
        if (oldSource) oldSource.disconnect();
      } catch (_) {
        /* já desconectado */
      }
      try {
        if (oldNode) {
          if (oldNode.port) oldNode.port.onmessage = null;
          if (oldNode.onaudioprocess) oldNode.onaudioprocess = null;
          oldNode.disconnect();
        }
      } catch (_) {
        /* já desconectado */
      }
      try {
        if (oldSink) oldSink.disconnect();
      } catch (_) {
        /* já desconectado */
      }
      for (const stream of [oldCapture, oldAudio]) {
        try {
          if (stream) stream.getTracks().forEach((item) => item.stop());
        } catch (_) {
          /* faixa já encerrada */
        }
      }
      if (oldCtx && oldCtx.state !== "closed") {
        oldCtx.onstatechange = null;
        try {
          oldCtx.close();
        } catch (_) {
          /* contexto já fechado */
        }
      }
    }

    function finishProbe() {
      if (!probe) return;
      const current = probe;
      probe = null;
      if (current.timer) clearInterval(current.timer);
      const total = current.frames;
      if (current.resolve) {
        current.resolve({
          frames: total,
          rms: total ? current.rmsSum / total : 0,
          peak: current.peak,
          contextState: ctx ? ctx.state : "none",
          source: currentSource,
          durationMs: Math.round(performance.now() - current.startedAt),
          enabled,
        });
      }
    }

    function onContextStateChange() {
      if (!ctx || !enabled || paused || micSuspended) return;
      if (ctx.state === "running") {
        if (lastStatus === "suspended") status("listening");
      } else if (ctx.state === "suspended" || ctx.state === "interrupted") {
        if (lastStatus === "listening" || lastStatus === "starting") {
          status(
            "suspended",
            "O navegador pausou o áudio; clique em “Retomar captura”."
          );
        }
      }
    }

    function createContext() {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) throw new Error("AudioContext indisponível");
      ctx = new AC();
      ctx.onstatechange = onContextStateChange;
      if (ctx.state === "suspended") {
        try {
          const result = ctx.resume();
          if (result && typeof result.catch === "function") result.catch(() => {});
        } catch (_) {
          /* retomamos depois, ainda dentro do gesto quando possível */
        }
      }
    }

    function contextRunning() {
      return Boolean(ctx && ctx.state === "running");
    }

    function ensureContextRunning(timeoutMs) {
      return new Promise((resolve) => {
        if (!ctx) {
          resolve(false);
          return;
        }
        if (ctx.state === "running") {
          resolve(true);
          return;
        }
        if (ctx.state === "suspended") {
          try {
            const result = ctx.resume();
            if (result && typeof result.catch === "function") result.catch(() => {});
          } catch (_) {
            /* aguardando gesto ou estado mudar */
          }
        }
        const started = performance.now();
        const timer = setInterval(() => {
          const state = ctx ? ctx.state : "none";
          if (
            state === "running" ||
            state === "closed" ||
            performance.now() - started >= timeoutMs
          ) {
            clearInterval(timer);
            resolve(state === "running");
          }
        }, 30);
      });
    }

    function waitForFrame(targetFrames, timeoutMs) {
      const target = targetFrames || 0;
      return new Promise((resolve) => {
        if (!enabled) {
          resolve(false);
          return;
        }
        if (framesSent > target) {
          resolve(true);
          return;
        }
        const started = performance.now();
        const timer = setInterval(() => {
          if (!enabled) {
            clearInterval(timer);
            resolve(false);
            return;
          }
          if (framesSent > target) {
            clearInterval(timer);
            resolve(true);
            return;
          }
          if (performance.now() - started >= timeoutMs) {
            clearInterval(timer);
            resolve(false);
          }
        }, 30);
      });
    }

    function trackEnded(sourceKind) {
      if (!enabled) return;
      enabled = false;
      paused = false;
      micSuspended = false;
      stopNodes();
      finishProbe();
      notifyStop();
      status(
        "error",
        sourceKind === "system"
          ? "Compartilhamento de áudio encerrado"
          : "Microfone desconectado"
      );
    }

    async function openSystemStream() {
      if (!systemSupported()) {
        throw new Error(
          "Este navegador não permite capturar áudio do PC. Use Chrome/Edge no desktop."
        );
      }
      let display;
      try {
        display = await navigator.mediaDevices.getDisplayMedia({
          video: { frameRate: 1, width: 320, height: 180 },
          audio: {
            echoCancellation: false,
            noiseSuppression: false,
            autoGainControl: false,
            suppressLocalAudioPlayback: false,
          },
        });
      } catch (err) {
        const denied = err && (err.name === "NotAllowedError" || err.name === "AbortError");
        throw new Error(
          denied
            ? "Compartilhamento de áudio cancelado"
            : (err && err.message) || "Não consegui capturar o áudio do PC"
        );
      }
      const audioTracks = display.getAudioTracks();
      if (!audioTracks.length) {
        display.getTracks().forEach((track) => track.stop());
        throw new Error(
          "Nenhuma faixa de áudio compartilhada. No seletor, escolha “Tela inteira” ou uma “Aba” e marque “Compartilhar áudio” (janelas isoladas às vezes não oferecem áudio)."
        );
      }
      // A faixa de vídeo continua viva, porém nunca é anexada à página nem
      // renderizada; o navegador mantém o compartilhamento de áudio ativo.
      return { capture: display, audio: new MediaStream(audioTracks) };
    }

    async function openMicStream() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error("Microfone não disponível neste navegador");
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      return { capture: stream, audio: stream };
    }

    async function attachGraph(kind) {
      if (!enabled || !ctx || !audioStream) return;
      const activeCtx = ctx;
      const stream = audioStream;
      source = activeCtx.createMediaStreamSource(stream);
      sink = activeCtx.createGain();
      sink.gain.value = 0; // não devolve o áudio ao alto-falante
      sink.connect(activeCtx.destination);
      pendingLength = 0;
      usingWorklet = false;
      if (activeCtx.audioWorklet && window.AudioWorkletNode) {
        try {
          const blob = new Blob([WORKLET_SOURCE], { type: "application/javascript" });
          const url = URL.createObjectURL(blob);
          try {
            await Promise.race([
              activeCtx.audioWorklet.addModule(url),
              new Promise((_, reject) =>
                setTimeout(
                  () => reject(new Error("AudioWorklet demorou para carregar")),
                  900
                )
              ),
            ]);
          } finally {
            URL.revokeObjectURL(url);
          }
          if (!enabled || ctx !== activeCtx) return;
          const workletNode = new AudioWorkletNode(activeCtx, "miko-music-tap");
          node = workletNode;
          node.port.onmessage = (event) => {
            if (ctx === activeCtx) pushSamples(event.data, activeCtx.sampleRate);
          };
          if (source) source.connect(node);
          if (sink) node.connect(sink);
          usingWorklet = true;
        } catch (err) {
          console.warn("AudioWorklet indisponível; usando ScriptProcessor", err);
        }
      }
      if (!usingWorklet) {
        if (!enabled || ctx !== activeCtx) return;
        const processor = activeCtx.createScriptProcessor(4096, 1, 1);
        node = processor;
        node.onaudioprocess = (event) => {
          if (ctx !== activeCtx || !enabled || paused) return;
          const input = event.inputBuffer.getChannelData(0);
          pushSamples(new Float32Array(input), activeCtx.sampleRate);
        };
        if (source) source.connect(node);
        if (sink) node.connect(sink);
      }
      if (activeCtx.state === "suspended") {
        try {
          const result = activeCtx.resume();
          if (result && typeof result.catch === "function") result.catch(() => {});
        } catch (_) {
          /* o navegador pode exigir um gesto extra para retomar */
        }
      }
    }

    async function startCapture(kind) {
      if (!ctx || ctx.state === "closed") createContext();
      const streams =
        kind === "system" ? await openSystemStream() : await openMicStream();
      if (!enabled) {
        try {
          streams.capture.getTracks().forEach((track) => track.stop());
        } catch (_) {
          /* já encerrado */
        }
        return;
      }
      captureStream = streams.capture;
      audioStream = streams.audio;
      const activeStream = captureStream;
      activeStream.getTracks().forEach((track) => {
        track.addEventListener("ended", () => trackEnded(kind), { once: true });
        track.addEventListener("mute", () => {
          if (enabled && !paused && !micSuspended) {
            status(
              "muted",
              kind === "system"
                ? "A fonte de áudio compartilhada ficou muda; confira o compartilhamento."
                : "O microfone ficou mudo; confira a permissão/dispositivo."
            );
          }
        });
        track.addEventListener("unmute", () => {
          if (enabled && !paused && !micSuspended && lastStatus === "muted") {
            status("listening");
          }
        });
      });
      await attachGraph(kind);
    }

    function disableInternal(notify) {
      const wasEnabled = enabled;
      enabled = false;
      paused = false;
      micSuspended = false;
      stopNodes();
      finishProbe();
      if (notify && wasEnabled) notifyStop();
      if (wasEnabled) status("off");
    }

    async function enable(sourceKind) {
      const desired = sourceKind === "system" ? "system" : "mic";
      if (enabled && currentSource === desired) return true;
      if (enabled) disableInternal(true);
      enabled = true;
      paused = false;
      micSuspended = false;
      currentSource = desired;
      framesSent = 0;
      lastFrameAt = 0;
      lastRms = 0;
      enabledAt = performance.now();
      seq = 0;
      // IMPORTANTE: cria e retoma o AudioContext ainda dentro do gesto do
      // usuário (antes de qualquer await do seletor/permissão). Se ficar para
      // depois, o Chrome/Edge pode deixá-lo suspenso e nenhum bloco chega.
      try {
        createContext();
      } catch (err) {
        enabled = false;
        status("error", err.message || "AudioContext indisponível");
        throw err;
      }
      try {
        await startCapture(desired);
        if (!enabled) {
          stopNodes();
          return false;
        }
        let running = contextRunning();
        if (!running) running = await ensureContextRunning(250);
        if (!enabled) {
          stopNodes();
          return false;
        }
        if (!running) {
          status(
            "suspended",
            "O navegador pausou o áudio; clique em “Retomar captura”."
          );
          return true;
        }
        const gotFrame = await waitForFrame(0, 1300);
        if (!enabled) {
          stopNodes();
          return false;
        }
        if (!gotFrame) {
          status(
            "stalled",
            currentSource === "system"
              ? "Nenhum bloco de áudio chegou. Verifique se marcou “Compartilhar áudio” no seletor e tente “Retomar captura”."
              : "Nenhum bloco de áudio chegou do microfone. Verifique o dispositivo e tente “Retomar captura”."
          );
          return true;
        }
        status("listening");
        return true;
      } catch (err) {
        if (!enabled) {
          stopNodes();
          return false;
        }
        enabled = false;
        stopNodes();
        status("error", err.message || "Não consegui acessar a fonte de áudio");
        throw err;
      }
    }

    async function resume() {
      if (!enabled) return false;
      if (resuming) return false;
      resuming = true;
      try {
        if (!ctx || ctx.state === "closed") {
          const live = Boolean(
            captureStream &&
              captureStream.getTracks().some((track) => track.readyState === "live")
          );
          if (live && audioStream) {
            createContext();
            await attachGraph(currentSource);
          } else if (currentSource === "mic") {
            createContext();
            await startCapture("mic");
          } else {
            status(
              "error",
              "O compartilhamento de áudio terminou. Ative o modo música novamente."
            );
            return false;
          }
        }
        if (!enabled || !ctx) return false;
        try {
          const result = ctx.resume();
          if (result && typeof result.catch === "function") result.catch(() => {});
        } catch (_) {
          /* tenta mesmo assim aguardar o estado */
        }
        const running = await ensureContextRunning(300);
        if (!enabled) return false;
        if (!running) {
          status(
            "suspended",
            "O navegador ainda está pausando o áudio. Clique em “Retomar captura” novamente."
          );
          return false;
        }
        const startFrames = framesSent;
        const got = await waitForFrame(startFrames, 1300);
        if (!enabled) return false;
        if (!got) {
          status(
            "stalled",
            "Nenhum bloco de áudio chegou. Verifique se marcou “Compartilhar áudio” e tente “Retomar captura”."
          );
          return false;
        }
        status("listening");
        return true;
      } catch (err) {
        status("error", err.message || "Não consegui retomar a captura");
        return false;
      } finally {
        resuming = false;
      }
    }

    function disable() {
      disableInternal(true);
    }

    function setPaused(value) {
      const next = Boolean(value);
      if (!enabled || paused === next) return;
      paused = next;
      pendingLength = 0;
      if (paused) {
        notifyStop();
        status("paused");
      } else {
        lastFrameAt = performance.now();
        status("listening");
      }
    }

    function probeFor(ms) {
      const duration = Math.max(500, Math.min(10000, Number(ms) || 5000));
      if (!enabled) {
        return Promise.resolve({
          frames: 0,
          rms: 0,
          peak: 0,
          contextState: ctx ? ctx.state : "none",
          source: currentSource,
          durationMs: 0,
          enabled: false,
        });
      }
      finishProbe();
      return new Promise((resolve) => {
        const current = {
          startedAt: performance.now(),
          frames: 0,
          rmsSum: 0,
          peak: 0,
          resolve,
          timer: null,
        };
        probe = current;
        current.timer = setInterval(() => {
          if (
            performance.now() - current.startedAt >= duration ||
            !enabled ||
            probe !== current
          ) {
            finishProbe();
          }
        }, 80);
      });
    }

    function getDiagnostics() {
      const tracks = [];
      if (captureStream) {
        captureStream.getTracks().forEach((track) => {
          tracks.push({
            kind: track.kind,
            state: track.readyState,
            enabled: track.enabled,
            muted: Boolean(track.muted),
          });
        });
      }
      const now = performance.now();
      return {
        enabled,
        paused,
        micSuspended,
        source: currentSource,
        contextState: ctx ? ctx.state : "none",
        frames: framesSent,
        lastFrameAgeMs: lastFrameAt ? Math.max(0, now - lastFrameAt) : null,
        rms: lastRms,
        usingWorklet,
        tracks,
        audioLive: tracks.some(
          (item) => item.kind === "audio" && item.state === "live"
        ),
        audioMuted: tracks.some(
          (item) => item.kind === "audio" && item.state === "live" && item.muted
        ),
        probing: Boolean(probe),
      };
    }

    async function reopenMic() {
      if (!enabled || currentSource !== "mic") return;
      try {
        createContext();
        await startCapture("mic");
        if (!enabled) {
          stopNodes();
          return;
        }
        let running = contextRunning();
        if (!running) running = await ensureContextRunning(200);
        if (!enabled) return;
        if (!running) {
          status(
            "suspended",
            "O navegador pausou o microfone; clique em “Retomar captura”."
          );
          return;
        }
        const startFrames = framesSent;
        const got = await waitForFrame(startFrames, 1300);
        if (!enabled) return;
        if (!got) {
          status(
            "stalled",
            "Nenhum bloco de áudio chegou do microfone. Verifique o dispositivo e tente “Retomar captura”."
          );
          return;
        }
        status("listening");
      } catch (err) {
        if (!enabled) {
          stopNodes();
          return;
        }
        enabled = false;
        stopNodes();
        finishProbe();
        notifyStop();
        status("error", err.message || "Microfone indisponível");
      }
    }

    function onVisibility() {
      if (!enabled || currentSource === "system") return;
      if (document.hidden) {
        // O microfone é solto quando a aba fica oculta; ao voltar, reabre.
        if (micSuspended) return;
        micSuspended = true;
        paused = true;
        finishProbe();
        stopNodes();
        notifyStop();
        status("hidden");
      } else if (micSuspended) {
        micSuspended = false;
        paused = false;
        reopenMic();
      }
    }

    function onUserGesture(event) {
      if (!enabled || paused || micSuspended || !ctx) return;
      if (lastStatus !== "suspended") return;
      const target = event && event.target;
      if (target && typeof target.closest === "function" && target.closest("button")) {
        return;
      }
      resume().catch(() => {});
    }

    const watchdog = setInterval(() => {
      if (!enabled || paused || micSuspended || !ctx) return;
      if (ctx.state !== "running") {
        if (lastStatus === "listening" || lastStatus === "stalled") {
          status(
            "suspended",
            "O navegador pausou o áudio; clique em “Retomar captura”."
          );
        }
        return;
      }
      if (lastStatus === "suspended") {
        status("listening");
        return;
      }
      const now = performance.now();
      const reference = lastFrameAt || enabledAt;
      if (now - reference > 4000 && lastStatus === "listening") {
        status(
          "stalled",
          "Nenhum bloco de áudio está chegando. Verifique o compartilhamento e tente “Retomar captura”."
        );
      }
    }, 1000);

    document.addEventListener("visibilitychange", onVisibility);
    document.addEventListener("pointerdown", onUserGesture);

    return {
      enable,
      disable,
      resume,
      setPaused,
      probe: probeFor,
      getDiagnostics,
      setSensitivity(value) {
        sensitivity = Math.max(0.3, Math.min(3, Number(value) || 1));
      },
      isEnabled: () => enabled,
      isPaused: () => paused,
      source: () => currentSource,
      destroy() {
        document.removeEventListener("visibilitychange", onVisibility);
        document.removeEventListener("pointerdown", onUserGesture);
        clearInterval(watchdog);
        disableInternal(false);
      },
    };
  }

  window.MikoMusic = { create, systemSupported, encodeFile };
})();
