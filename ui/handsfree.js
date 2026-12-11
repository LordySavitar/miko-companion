/* Miko — microfone mãos-livres do modo "Assistente em tempo real".
   Usa VAD + WAV quando o faster-whisper está no servidor; usa Web Speech como alternativa. */
(function () {
  "use strict";

  const PRE_ROLL = 0.35; // segundos de áudio guardados antes da fala
  const MIN_SPEECH = 0.28; // fala mínima para começar uma frase
  const END_SILENCE = 0.85; // silêncio que encerra a frase
  const MAX_UTTERANCE = 15; // teto para não gravar indefinidamente
  const MIN_UTTERANCE = 0.5; // ignora ruídos muito curtos
  const BUFFER_SECONDS = 16;
  const WATCH_MS = 250;

  function writeAscii(view, offset, text) {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  }

  function toWav(parts, sampleRate) {
    let length = 0;
    for (const part of parts) length += part.length;
    if (!length) return null;

    const buffer = new ArrayBuffer(44 + length * 2);
    const view = new DataView(buffer);
    writeAscii(view, 0, "RIFF");
    view.setUint32(4, 36 + length * 2, true);
    writeAscii(view, 8, "WAVE");
    writeAscii(view, 12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // mono
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeAscii(view, 36, "data");
    view.setUint32(40, length * 2, true);

    let offset = 44;
    for (const part of parts) {
      for (let i = 0; i < part.length; i++, offset += 2) {
        const sample = Math.max(-1, Math.min(1, part[i]));
        view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
      }
    }
    return new Blob([view], { type: "audio/wav" });
  }

  function createHandsFree(options) {
    const opts = options || {};
    const transcribe = opts.transcribe;
    const onText = opts.onText || function () {};
    const onError = opts.onError || function () {};
    const onListening = opts.onListening || function () {};
    const isBusy = opts.isBusy || function () { return false; };
    const isSpeaking = opts.isSpeaking || function () { return false; };

    let mode = null;
    let running = false;
    let muted = false;
    let transcribing = false;
    let watchdog = null;
    let listeningFlag = false;

    // --- VAD / WAV (faster-whisper no servidor) -------------------------
    let stream = null;
    let ctx = null;
    let source = null;
    let processor = null;
    let sink = null;
    let rate = 16000;
    let parts = [];
    let total = 0; // amostras absolutas já recebidas
    let firstAbs = 0; // índice absoluto da primeira amostra em parts
    let noise = 0.004;
    let voiceRun = 0;
    let silence = 0;
    let voiced = 0;
    let inSpeech = false;
    let utteranceStart = 0;

    // --- Web Speech ------------------------------------------------------
    let recognition = null;
    let pending = "";
    let flushTimer = null;

    function setListening(value) {
      value = !!value;
      if (listeningFlag === value) return;
      listeningFlag = value;
      onListening(value);
    }

    function paused() {
      return muted || transcribing || isBusy() || isSpeaking();
    }

    function resetSegment(clearParts) {
      voiceRun = 0;
      silence = 0;
      voiced = 0;
      inSpeech = false;
      utteranceStart = total;
      if (clearParts) {
        parts = [];
        firstAbs = total;
      }
    }

    function append(data) {
      // o ScriptProcessor reutiliza o mesmo buffer a cada callback; copiar é obrigatório
      const copy = new Float32Array(data);
      parts.push(copy);
      total += copy.length;
      const max = Math.floor(rate * BUFFER_SECONDS);
      while (total - firstAbs > max && parts.length > 1) {
        firstAbs += parts[0].length;
        parts.shift();
      }
    }

    function sliceRange(from, to) {
      const out = [];
      let cursor = firstAbs;
      for (const part of parts) {
        const start = cursor;
        const end = cursor + part.length;
        cursor = end;
        if (end <= from || start >= to) continue;
        const a = Math.max(0, from - start);
        const b = Math.min(part.length, to - start);
        if (b > a) out.push(part.subarray(a, b));
      }
      return out;
    }

    async function finishUtterance() {
      if (!inSpeech) return;
      const start = utteranceStart;
      const end = total;
      const duration = (end - start) / rate;
      const voicedDuration = voiced / rate;
      inSpeech = false;
      setListening(false);
      resetSegment(false);

      if (duration < MIN_UTTERANCE || voicedDuration < MIN_SPEECH) return;

      const blob = toWav(sliceRange(start, end), rate);
      resetSegment(true); // não deixa a voz da Miko entrar na próxima frase
      if (!blob || !blob.size) return;

      transcribing = true;
      try {
        const text = await transcribe(blob);
        const clean = (text || "").trim();
        if (clean && running) onText(clean);
      } catch (err) {
        if (running) onError("Transcrição falhou: " + (err && err.message ? err.message : err));
      } finally {
        transcribing = false;
        resetSegment(true);
        setListening(false);
      }
    }

    function onAudio(event) {
      if (!running || mode !== "server") return;
      const data = event.inputBuffer.getChannelData(0);

      if (paused()) {
        if (listeningFlag) setListening(false);
        resetSegment(true);
        return;
      }

      append(data);

      let sum = 0;
      for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
      const rms = Math.sqrt(sum / data.length);
      const threshold = Math.max(0.006, noise * 2.6);

      if (!inSpeech) {
        if (rms > threshold) {
          voiceRun += data.length;
          if (voiceRun >= MIN_SPEECH * rate) {
            inSpeech = true;
            utteranceStart = Math.max(firstAbs, total - Math.floor(PRE_ROLL * rate));
            voiced = voiceRun;
            silence = 0;
            setListening(true);
          }
        } else {
          voiceRun = 0;
          noise = noise * 0.95 + rms * 0.05;
        }
        return;
      }

      if (rms > threshold) {
        silence = 0;
        voiced += data.length;
      } else {
        silence += data.length;
      }
      if (silence >= END_SILENCE * rate || total - utteranceStart >= MAX_UTTERANCE * rate) {
        finishUtterance();
      }
    }

    async function startServer() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error("este navegador não expõe o microfone");
      }
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
        video: false,
      });

      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) throw new Error("WebAudio indisponível");
      try {
        ctx = new AC({ sampleRate: 16000 });
      } catch (_) {
        ctx = new AC();
      }
      if (ctx.state === "suspended") await ctx.resume();
      rate = ctx.sampleRate || 16000;

      source = ctx.createMediaStreamSource(stream);
      processor = ctx.createScriptProcessor(4096, 1, 1);
      sink = ctx.createGain();
      sink.gain.value = 0;
      source.connect(processor);
      processor.connect(sink);
      sink.connect(ctx.destination);
      processor.onaudioprocess = onAudio;

      parts = [];
      total = 0;
      firstAbs = 0;
      noise = 0.004;
      resetSegment(true);
      mode = "server";
      running = true;
      watchdog = setInterval(watchServer, WATCH_MS);
    }

    function stopServer() {
      if (watchdog) {
        clearInterval(watchdog);
        watchdog = null;
      }
      if (processor) {
        processor.onaudioprocess = null;
        try {
          processor.disconnect();
        } catch (_) {
          /* já desconectado */
        }
        processor = null;
      }
      if (source) {
        try {
          source.disconnect();
        } catch (_) {
          /* já desconectado */
        }
        source = null;
      }
      if (sink) {
        try {
          sink.disconnect();
        } catch (_) {
          /* já desconectado */
        }
        sink = null;
      }
      if (stream) {
        for (const track of stream.getTracks()) track.stop();
        stream = null;
      }
      if (ctx) {
        ctx.close().catch(() => {});
        ctx = null;
      }
      parts = [];
      total = 0;
      firstAbs = 0;
      resetSegment(true);
      setListening(false);
    }

    function watchServer() {
      if (!running || mode !== "server") return;
      if (paused() && listeningFlag) setListening(false);
    }

    function scheduleFlush() {
      if (flushTimer) clearTimeout(flushTimer);
      flushTimer = setTimeout(flush, 900);
    }

    function flush() {
      flushTimer = null;
      if (!running || mode !== "browser") return;
      const text = pending.trim();
      pending = "";
      if (!text) {
        setListening(false);
        return;
      }
      if (paused()) {
        setListening(false);
        return;
      }
      if (recognition) {
        try {
          recognition.stop();
        } catch (_) {
          /* já parado */
        }
        recognition = null;
      }
      setListening(false);
      onText(text);
    }

    function makeRecognition() {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) return null;
      const rec = new SR();
      rec.lang = "pt-BR";
      rec.continuous = true;
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      rec.onresult = (event) => {
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const result = event.results[i];
          if (result.isFinal) pending += " " + result[0].transcript;
        }
        if (pending.trim()) {
          setListening(true);
          scheduleFlush();
        }
      };
      rec.onerror = (event) => {
        if (event.error === "no-speech" || event.error === "aborted") return;
        if (event.error === "not-allowed" || event.error === "service-not-allowed") {
          onError("Permissão do microfone negada. Libere o microfone no navegador.");
          stop();
          return;
        }
        if (event.error === "network") {
          onError("A transcrição do navegador precisa de internet.");
        } else {
          onError("Microfone: " + event.error);
        }
      };
      rec.onend = () => {
        recognition = null;
        if (!running || mode !== "browser") return;
        if (paused()) {
          setListening(false);
          return;
        }
        setTimeout(() => {
          if (running && mode === "browser" && !recognition && !paused() && !flushTimer) {
            startBrowserRecognition();
          }
        }, 250);
      };
      return rec;
    }

    function startBrowserRecognition() {
      if (!running || mode !== "browser" || recognition) return;
      const rec = makeRecognition();
      if (!rec) return;
      try {
        rec.start();
        recognition = rec;
      } catch (err) {
        recognition = null;
        onError("Não consegui abrir o microfone: " + (err.message || err));
      }
    }

    function watchBrowser() {
      if (!running || mode !== "browser") return;
      if (paused()) {
        if (flushTimer) {
          clearTimeout(flushTimer);
          flushTimer = null;
        }
        pending = "";
        if (recognition) {
          try {
            recognition.stop();
          } catch (_) {
            /* já parado */
          }
          recognition = null;
        }
        setListening(false);
        return;
      }
      if (!recognition && !flushTimer) startBrowserRecognition();
    }

    async function start() {
      if (running) return true;
      if (!transcribe) throw new Error("transcrição não configurada");

      if (opts.server) {
        await startServer();
        return true;
      }

      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        throw new Error(
          "este navegador não tem reconhecimento de voz; instale o faster-whisper " +
            "(requirements-stt.txt) ou use Chrome/Edge"
        );
      }
      mode = "browser";
      running = true;
      startBrowserRecognition();
      watchdog = setInterval(watchBrowser, WATCH_MS);
      return true;
    }

    function stop() {
      running = false;
      if (watchdog) {
        clearInterval(watchdog);
        watchdog = null;
      }
      if (flushTimer) {
        clearTimeout(flushTimer);
        flushTimer = null;
      }
      pending = "";
      transcribing = false;
      if (mode === "browser" && recognition) {
        try {
          recognition.stop();
        } catch (_) {
          /* já parado */
        }
        recognition = null;
      }
      if (mode === "server") stopServer();
      setListening(false);
      mode = null;
    }

    function setMuted(value) {
      muted = !!value;
      if (muted) {
        if (mode === "browser" && recognition) {
          try {
            recognition.stop();
          } catch (_) {
            /* já parado */
          }
          recognition = null;
        }
        if (flushTimer) {
          clearTimeout(flushTimer);
          flushTimer = null;
        }
        pending = "";
        setListening(false);
      }
    }

    return {
      start,
      stop,
      setMuted,
      get muted() {
        return muted;
      },
      get running() {
        return running;
      },
      get mode() {
        return mode;
      },
      get capturing() {
        return (
          transcribing ||
          inSpeech ||
          (mode === "browser" && !!pending.trim())
        );
      },
    };
  }

  window.createHandsFree = createHandsFree;
})();
