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
    let seq = 0;

    function status(state, detail) {
      if (opts.onStatus) opts.onStatus(state, detail || "");
    }

    function notifyStop() {
      if (opts.onStop) opts.onStop();
    }

    function pushSamples(samples, inputRate) {
      if (!enabled || paused) return;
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
          if (opts.onFrame) opts.onFrame(encodePcm16(chunk), seq, sensitivity);
        }
      }
    }

    function trackEnded(sourceKind) {
      if (!enabled) return;
      enabled = false;
      paused = false;
      stopNodes();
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
          "Nenhuma faixa de áudio compartilhada. Marque “Compartilhar áudio” no seletor."
        );
      }
      // Mantém o vídeo vivo, mas desligado, para o compartilhamento continuar em
      // todos os navegadores; só a faixa de áudio entra na análise.
      display.getVideoTracks().forEach((track) => {
        track.enabled = false;
      });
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

    async function startCapture(kind) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) throw new Error("AudioContext indisponível");
      const streams =
        kind === "system" ? await openSystemStream() : await openMicStream();
      captureStream = streams.capture;
      audioStream = streams.audio;
      if (!enabled) {
        stopNodes();
        return;
      }
      captureStream.getTracks().forEach((track) => {
        track.addEventListener("ended", () => trackEnded(kind), { once: true });
      });
      ctx = new AC();
      source = ctx.createMediaStreamSource(audioStream);
      sink = ctx.createGain();
      sink.gain.value = 0; // não devolve o áudio ao alto-falante
      sink.connect(ctx.destination);
      pendingLength = 0;
      let usingWorklet = false;
      if (ctx.audioWorklet && window.AudioWorkletNode) {
        try {
          const blob = new Blob([WORKLET_SOURCE], { type: "application/javascript" });
          const url = URL.createObjectURL(blob);
          await Promise.race([
            ctx.audioWorklet.addModule(url),
            new Promise((_, reject) =>
              setTimeout(() => reject(new Error("AudioWorklet demorou para carregar")), 900)
            ),
          ]);
          URL.revokeObjectURL(url);
          node = new AudioWorkletNode(ctx, "miko-music-tap");
          node.port.onmessage = (event) => pushSamples(event.data, ctx.sampleRate);
          source.connect(node);
          node.connect(sink);
          usingWorklet = true;
        } catch (err) {
          console.warn("AudioWorklet indisponível; usando ScriptProcessor", err);
        }
      }
      if (!usingWorklet) {
        node = ctx.createScriptProcessor(4096, 1, 1);
        node.onaudioprocess = (event) => {
          const input = event.inputBuffer.getChannelData(0);
          pushSamples(new Float32Array(input), ctx.sampleRate);
        };
        source.connect(node);
        node.connect(sink);
      }
      if (ctx.state === "suspended") {
        ctx.resume().catch(() => {
          /* o navegador pode exigir um gesto extra para retomar o AudioContext */
        });
      }
    }

    function stopNodes() {
      try {
        if (source) source.disconnect();
      } catch (_) {
        /* já desconectado */
      }
      try {
        if (node) {
          if (node.port) node.port.onmessage = null;
          if (node.onaudioprocess) node.onaudioprocess = null;
          node.disconnect();
        }
      } catch (_) {
        /* já desconectado */
      }
      try {
        if (sink) sink.disconnect();
      } catch (_) {
        /* já desconectado */
      }
      for (const stream of [captureStream, audioStream]) {
        try {
          if (stream) stream.getTracks().forEach((item) => item.stop());
        } catch (_) {
          /* faixa já encerrada */
        }
      }
      try {
        if (ctx && ctx.state !== "closed") ctx.close();
      } catch (_) {
        /* contexto já fechado */
      }
      source = null;
      node = null;
      sink = null;
      captureStream = null;
      audioStream = null;
      ctx = null;
      pendingLength = 0;
    }

    function disableInternal(notify) {
      const wasEnabled = enabled;
      enabled = false;
      paused = false;
      micSuspended = false;
      stopNodes();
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
      try {
        await startCapture(desired);
        if (!enabled) {
          stopNodes();
          return false;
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
        status("listening");
      }
    }

    function onVisibility() {
      if (!enabled || currentSource === "system") return;
      if (document.hidden) {
        // O microfone é solto quando a aba fica oculta; ao voltar, reabre.
        if (micSuspended) return;
        micSuspended = true;
        paused = true;
        stopNodes();
        notifyStop();
        status("hidden");
      } else if (micSuspended) {
        micSuspended = false;
        paused = false;
        startCapture("mic")
          .then(() => {
            if (enabled) status("listening");
          })
          .catch((err) => {
            enabled = false;
            status("error", err.message || "Microfone indisponível");
          });
      }
    }

    document.addEventListener("visibilitychange", onVisibility);

    return {
      enable,
      disable,
      setPaused,
      setSensitivity(value) {
        sensitivity = Math.max(0.3, Math.min(3, Number(value) || 1));
      },
      isEnabled: () => enabled,
      isPaused: () => paused,
      source: () => currentSource,
      destroy() {
        document.removeEventListener("visibilitychange", onVisibility);
        disableInternal(false);
      },
    };
  }

  window.MikoMusic = { create, systemSupported };
})();
