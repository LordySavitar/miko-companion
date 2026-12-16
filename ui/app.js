/* Miko — cliente: WebSocket, voz, microfone e avatar. */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const el = {
    dot: $("#dot"),
    state: $("#stateLabel"),
    memory: $("#memoryLabel"),
    log: $("#log"),
    interim: $("#interim"),
    input: $("#input"),
    form: $("#composer"),
    mic: $("#mic"),
    send: $("#send"),
    brainTag: $("#brainTag"),
    voiceTag: $("#voiceTag"),
    usageTag: $("#usageTag"),
    cameraTag: $("#cameraTag"),
    localTag: $("#localTag"),
    engineTag: $("#engineTag"),
    visionLocalTag: $("#visionLocalTag"),
    voiceOfflineTag: $("#voiceOfflineTag"),
    cameraPip: $("#cameraPip"),
    cameraVideo: $("#cameraVideo"),
    cameraLabel: $(".camera-rec"),
    btnLook: $("#btnLook"),
    btnReadText: $("#btnReadText"),
    btnObjects: $("#btnObjects"),
    btnCamera: $("#btnCamera"),
    btnFlipCamera: $("#btnFlipCamera"),
    realtimeToggle: $("#realtimeToggle"),
    visionInterval: $("#visionInterval"),
    visionMode: $("#visionMode"),
    visionLocalModel: $("#visionLocalModel"),
    visionOcrLang: $("#visionOcrLang"),
    visionPanel: $("#visionPanel"),
    visionPanelTitle: $("#visionPanelTitle"),
    visionPanelClose: $("#visionPanelClose"),
    visionThumb: $("#visionThumb"),
    visionText: $("#visionText"),
    visionObjects: $("#visionObjects"),
    visionCaption: $("#visionCaption"),
    visionQuality: $("#visionQuality"),
    visionCopy: $("#visionCopy"),
    visionSave: $("#visionSave"),
    visionAsk: $("#visionAsk"),
    dialog: $("#settingsDialog"),
    btnSettings: $("#btnSettings"),
    btnFiles: $("#btnFiles"),
    btnFilesSettings: $("#btnFilesSettings"),
    btnLearning: $("#btnLearning"),
    btnStyle: $("#btnStyle"),
    styleSummary: $("#styleSummary"),
    rollingSummaryEnabled: $("#rollingSummaryEnabled"),
    btnSummaryRefresh: $("#btnSummaryRefresh"),
    btnSummaryClear: $("#btnSummaryClear"),
    summaryText: $("#summaryText"),
    noteKind: $("#noteKind"),
    noteText: $("#noteText"),
    btnNoteAdd: $("#btnNoteAdd"),
    btnNoteRefresh: $("#btnNoteRefresh"),
    notesList: $("#notesList"),
    proactiveEnabled: $("#proactiveEnabled"),
    proactiveLevel: $("#proactiveLevel"),
    proactiveQuietStart: $("#proactiveQuietStart"),
    proactiveQuietEnd: $("#proactiveQuietEnd"),
    proactiveMax: $("#proactiveMax"),
    proactiveFollowup: $("#proactiveFollowup"),
    btnProactiveSave: $("#btnProactiveSave"),
    proactiveHint: $("#proactiveHint"),
    pushStatus: $("#pushStatus"),
    pushPermission: $("#pushPermission"),
    pushDevices: $("#pushDevices"),
    pushHint: $("#pushHint"),
    pushDevicesList: $("#pushDevicesList"),
    pushHistory: $("#pushHistory"),
    btnPushEnable: $("#btnPushEnable"),
    btnPushTest: $("#btnPushTest"),
    btnPushDisable: $("#btnPushDisable"),
    offlineToggle: $("#offlineToggle"),
    infoWorkspace: $("#infoWorkspace"),
    infoLearning: $("#infoLearning"),
    localProfile: $("#localProfile"),
    localOllama: $("#localOllama"),
    localModels: $("#localModels"),
    localEmbeddings: $("#localEmbeddings"),
    localEngine: $("#localEngine"),
    localBarWrap: $("#localBarWrap"),
    localBar: $("#localBar"),
    localLog: $("#localLog"),
    btnLocalInstall: $("#btnLocalInstall"),
    btnLocalWarm: $("#btnLocalWarm"),
    btnLocalRemove: $("#btnLocalRemove"),
    userName: $("#userName"),
    userCity: $("#userCity"),
    btnSave: $("#btnSave"),
    btnWipe: $("#btnWipe"),
    btnResetUsage: $("#btnResetUsage"),
    infoBrain: $("#infoBrain"),
    infoVoice: $("#infoVoice"),
    infoEars: $("#infoEars"),
    infoVision: $("#infoVision"),
    infoVisionLocal: $("#infoVisionLocal"),
    visionProvider: $("#visionProvider"),
    btnVisionInstall: $("#btnVisionInstall"),
    btnVisionWarm: $("#btnVisionWarm"),
    infoMemory: $("#infoMemory"),
    infoTools: $("#infoTools"),
    infoRoutines: $("#infoRoutines"),
    permWrite: $("#permWrite"),
    permHome: $("#permHome"),
    permGame: $("#permGame"),
    toolAuditList: $("#toolAuditList"),
    toolConfirmDialog: $("#toolConfirmDialog"),
    toolConfirmTitle: $("#toolConfirmTitle"),
    toolConfirmSummary: $("#toolConfirmSummary"),
    toolConfirmPermissions: $("#toolConfirmPermissions"),
    toolConfirmSteps: $("#toolConfirmSteps"),
    toolConfirmDiff: $("#toolConfirmDiff"),
    toolConfirmExpiry: $("#toolConfirmExpiry"),
    toolConfirmAllow: $("#toolConfirmAllow"),
    toolConfirmDeny: $("#toolConfirmDeny"),
    toolConfirmClose: $("#toolConfirmClose"),
    toolConfirmPreviews: $("#toolConfirmPreviews"),
    btnSkillNew: $("#btnSkillNew"),
    btnSkillRefresh: $("#btnSkillRefresh"),
    skillsList: $("#skillsList"),
    skillEditorDialog: $("#skillEditorDialog"),
    skillEditorTitle: $("#skillEditorTitle"),
    skillEditorClose: $("#skillEditorClose"),
    skillName: $("#skillName"),
    skillDescription: $("#skillDescription"),
    skillTriggerType: $("#skillTriggerType"),
    skillPhrasesWrap: $("#skillPhrasesWrap"),
    skillPhrases: $("#skillPhrases"),
    skillInputs: $("#skillInputs"),
    skillSteps: $("#skillSteps"),
    skillOutput: $("#skillOutput"),
    skillConfirm: $("#skillConfirm"),
    skillEditorResult: $("#skillEditorResult"),
    skillEditorHint: $("#skillEditorHint"),
    skillValidate: $("#skillValidate"),
    skillSave: $("#skillSave"),
    skillRunDialog: $("#skillRunDialog"),
    skillRunTitle: $("#skillRunTitle"),
    skillRunClose: $("#skillRunClose"),
    skillRunDesc: $("#skillRunDesc"),
    skillRunInputs: $("#skillRunInputs"),
    skillRunResult: $("#skillRunResult"),
    skillDryRun: $("#skillDryRun"),
    skillExecute: $("#skillExecute"),
    skillVersionsDialog: $("#skillVersionsDialog"),
    skillVersionsTitle: $("#skillVersionsTitle"),
    skillVersionsClose: $("#skillVersionsClose"),
    skillVersionsList: $("#skillVersionsList"),
    skillProposalDialog: $("#skillProposalDialog"),
    skillProposalTitle: $("#skillProposalTitle"),
    skillProposalClose: $("#skillProposalClose"),
    skillProposalSummary: $("#skillProposalSummary"),
    skillProposalPreview: $("#skillProposalPreview"),
    skillProposalDeny: $("#skillProposalDeny"),
    skillProposalAllow: $("#skillProposalAllow"),
    routineText: $("#routineText"),
    btnRoutineCreate: $("#btnRoutineCreate"),
    routinesList: $("#routinesList"),
    toolsList: $("#toolsList"),
    infoTokensToday: $("#infoTokensToday"),
    infoTokensTotal: $("#infoTokensTotal"),
    infoTokensCost: $("#infoTokensCost"),
    voiceSamples: $("#voiceSamples"),
    voiceSamplesSheet: $("#voiceSamplesSheet"),
    ttsEngines: $("#ttsEngines"),
    voiceEngines: $("#voiceEngines"),
    ttsBackendHint: $("#ttsBackendHint"),
    voiceSheetHint: $("#voiceSheetHint"),
    voiceChip: $("#voiceChip"),
    voiceDialog: $("#voiceDialog"),
    btnMore: $("#btnMore"),
    moreMenu: $("#moreMenu"),
    btnAvatarToggle: $("#btnAvatarToggle"),
    btnPet: $("#btnPet"),
    btnPetFocus: $("#btnPetFocus"),
    petDetached: $("#petDetached"),
    avatarPet: $("#avatarPet"),
    stage: $("#stage"),
    settingsNav: $("#settingsNav"),
    musicEnabled: $("#musicEnabled"),
    musicSource: $("#musicSource"),
    musicSourceHint: $("#musicSourceHint"),
    musicSensitivity: $("#musicSensitivity"),
    musicStatus: $("#musicStatus"),
    musicDiag: $("#musicDiag"),
    musicDiagCapture: $("#musicDiagCapture"),
    musicDiagFrames: $("#musicDiagFrames"),
    musicDiagRms: $("#musicDiagRms"),
    musicDiagDetector: $("#musicDiagDetector"),
    musicDiagReason: $("#musicDiagReason"),
    musicProbeResult: $("#musicProbeResult"),
    btnMusicResume: $("#btnMusicResume"),
    btnMusicProbe: $("#btnMusicProbe"),
    btnMusicFile: $("#btnMusicFile"),
    musicFileInput: $("#musicFileInput"),
    musicIndicator: $("#musicIndicator"),
    avatarSelect: $("#avatarSelect"),
    avatarRefresh: $("#avatarRefresh"),
    avatarApply: $("#avatarApply"),
    avatarZoom: $("#avatarZoom"),
    avatarZoomValue: $("#avatarZoomValue"),
    avatarOffsetY: $("#avatarOffsetY"),
    avatarOffsetYValue: $("#avatarOffsetYValue"),
    avatarOffsetX: $("#avatarOffsetX"),
    avatarOffsetXValue: $("#avatarOffsetXValue"),
    avatarFace: $("#avatarFace"),
    avatarTestMouth: $("#avatarTestMouth"),
    avatarTestExpressions: $("#avatarTestExpressions"),
    avatarStatus: $("#avatarStatus"),
    avatarLicense: $("#avatarLicense"),
    avatarPath: $("#avatarPath"),
    avatarRecommended: $("#avatarRecommended"),
    avatarInstallDialog: $("#avatarInstallDialog"),
    avatarInstallTitle: $("#avatarInstallTitle"),
    avatarInstallText: $("#avatarInstallText"),
    avatarInstallVariantWrap: $("#avatarInstallVariantWrap"),
    avatarInstallVariant: $("#avatarInstallVariant"),
    avatarInstallLicense: $("#avatarInstallLicense"),
    avatarAcceptTerms: $("#avatarAcceptTerms"),
    avatarInstallProgressWrap: $("#avatarInstallProgressWrap"),
    avatarInstallBar: $("#avatarInstallBar"),
    avatarInstallStatus: $("#avatarInstallStatus"),
    avatarInstallStart: $("#avatarInstallStart"),
    avatarInstallCancel: $("#avatarInstallCancel"),
  };

  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const session =
    localStorage.getItem("miko.session") ||
    (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()));
  localStorage.setItem("miko.session", session);

  let config = null;
  let avatar = null;
  let avatarCatalog = null;
  let petWindow = null;
  let petStageEl = null;
  let petStatusEl = null;
  let petCanvasEl = null;
  let petCanvasStyle = "";
  let musicMode = null;
  let musicOn = localStorage.getItem("miko.musicEnabled") === "1";
  let musicPaused = false;
  let musicRuntimeStatus = "off";
  let musicStatusDetail = "";
  let musicProbeBusy = false;
  let musicProbeResult = "";
  let musicFileBusy = false;
  let musicFileTimer = null;
  let musicFileWatch = null;
  let musicDiagRate = { frames: 0, time: 0, rate: 0 };
  let musicState = {
    active: false,
    bpm: 0,
    energy: 0,
    confidence: 0,
    mood: "neutral",
    beat: false,
    beat_phase: 0,
    debug: null,
    frames_received: 0,
    seq: null,
  };
  let installEntry = null;
  let installTimer = null;
  let installBusy = false;
  let ws = null;
  let retry = 0;
  let localStatus = null;
  let localTimer = null;

  const state = { busy: false, listening: false, speaking: false };

  // ------------------------------------------------------------------ áudio

  const VOICE_TARGET_RMS = 0.133; // ~-17,5 dBFS
  const VOICE_MAX_GAIN = 4;

  class VoicePlayer {
    constructor() {
      this.ctx = null;
      this.analyser = null;
      this.limiter = null;
      this.queue = [];
      this.current = null;
      this.previewSource = null;
      this.onstate = null;
      this.onitemstart = null;
      this.onidle = null;
      this.chain = Promise.resolve();
      this.generation = 0;
    }

    ensure() {
      if (!this.ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return false;
        this.ctx = new AC();
        this.limiter = this.ctx.createDynamicsCompressor();
        this.limiter.threshold.value = -3;
        this.limiter.knee.value = 6;
        this.limiter.ratio.value = 8;
        this.limiter.attack.value = 0.003;
        this.limiter.release.value = 0.2;
        this.analyser = this.ctx.createAnalyser();
        this.analyser.fftSize = 512;
        this.analyser.smoothingTimeConstant = 0.6;
        this.data = new Uint8Array(this.analyser.fftSize);
        this.limiter.connect(this.analyser);
        this.analyser.connect(this.ctx.destination);
      }
      if (this.ctx.state === "suspended") this.ctx.resume();
      return true;
    }

    // Kokoro, Edge e SAPI saem bem mais baixos que o Piper. Medimos o RMS e
    // aplicamos ganho para todos ficarem no mesmo volume; o compressor segura
    // os picos sem distorcer.
    gainFor(audio) {
      let sum = 0;
      let count = 0;
      for (let ch = 0; ch < audio.numberOfChannels; ch += 1) {
        const data = audio.getChannelData(ch);
        for (let i = 0; i < data.length; i += 4) {
          sum += data[i] * data[i];
          count += 1;
        }
      }
      if (!count) return 1;
      const rms = Math.sqrt(sum / count);
      if (rms < 1e-5) return 1;
      return Math.min(VOICE_MAX_GAIN, Math.max(0.5, VOICE_TARGET_RMS / rms));
    }

    makeSource(audio, gain) {
      const source = this.ctx.createBufferSource();
      source.buffer = audio;
      const node = this.ctx.createGain();
      node.gain.value = gain;
      source.connect(node);
      node.connect(this.limiter);
      return source;
    }

    enqueue(b64, mime, meta) {
      const payload = { b64, mime, meta: meta || {} };
      const generation = this.generation;
      const run = async () => {
        if (generation !== this.generation) return;
        if (!this.ensure()) return;
        const bytes = Uint8Array.from(atob(payload.b64), (c) => c.charCodeAt(0));
        let audio;
        try {
          audio = await this.ctx.decodeAudioData(bytes.buffer);
        } catch (err) {
          console.warn("não decodifiquei o áudio", payload.mime, err);
          return;
        }
        if (generation !== this.generation) return;
        const duration = this.trimmedDuration(audio);
        if (duration < 0.05) return;
        this.queue.push({
          buffer: audio,
          duration,
          gain: this.gainFor(audio),
          meta: payload.meta,
        });
        if (!this.current) this.next();
      };
      this.chain = this.chain.then(run, run);
      return this.chain;
    }

    // O edge-tts preenche frases curtas ("Claro!") com ~1 s de silêncio no fim.
    // Mantemos só uma cauda curta para a próxima frase começar naturalmente.
    trimmedDuration(audio) {
      const threshold = 0.004;
      const tail = 0.18;
      const channels = [];
      for (let ch = 0; ch < audio.numberOfChannels; ch += 1) {
        channels.push(audio.getChannelData(ch));
      }
      let last = audio.length - 1;
      for (; last >= 0; last -= 1) {
        let loud = false;
        for (const data of channels) {
          if (Math.abs(data[last]) > threshold) {
            loud = true;
            break;
          }
        }
        if (loud) break;
      }
      if (last < 0) return 0;
      return Math.min(
        audio.duration,
        (last + 1) / audio.sampleRate + tail
      );
    }

    next() {
      const item = this.queue.shift();
      if (!item) {
        this.current = null;
        if (this.onstate) this.onstate(false);
        if (this.onidle) this.onidle();
        return;
      }
      const source = this.makeSource(item.buffer, item.gain);
      source.onended = () => {
        if (this.current === source) this.current = null;
        this.next();
      };
      this.current = source;
      if (this.onitemstart) this.onitemstart(item.meta || {});
      source.start(0, 0, item.duration);
      if (this.onstate) this.onstate(true);
    }

    stop() {
      this.generation += 1;
      this.queue.length = 0;
      this.chain = Promise.resolve();
      if (this.current) {
        try {
          this.current.stop();
        } catch (_) {
          /* já parado */
        }
        this.current = null;
      }
      this.stopPreview();
      if (this.onstate) this.onstate(false);
      if (this.onidle) this.onidle();
    }

    stopPreview() {
      if (!this.previewSource) return;
      try {
        this.previewSource.stop();
      } catch (_) {
        /* já parado */
      }
      this.previewSource = null;
    }

    async preview(url, onEnded) {
      if (!this.ensure()) throw new Error("AudioContext indisponível");
      this.stopPreview();
      const response = await fetch(url, { cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const bytes = await response.arrayBuffer();
      const audio = await this.ctx.decodeAudioData(bytes);
      const source = this.makeSource(audio, this.gainFor(audio));
      this.previewSource = source;
      source.onended = () => {
        if (this.previewSource === source) this.previewSource = null;
        if (onEnded) onEnded();
      };
      source.start(0);
    }

    level() {
      if (!this.analyser) return 0;
      this.analyser.getByteTimeDomainData(this.data);
      let sum = 0;
      for (let i = 0; i < this.data.length; i++) {
        const v = (this.data[i] - 128) / 128;
        sum += v * v;
      }
      return Math.min(1, Math.sqrt(sum / this.data.length) * 2.4);
    }
  }

  let turnHadAudio = false;
  let lastSentenceEmotion = "neutral";
  let emotionResetTimer = null;

  function clearEmotionTimer() {
    if (emotionResetTimer) {
      clearTimeout(emotionResetTimer);
      emotionResetTimer = null;
    }
  }

  function setAvatarPresence(presence) {
    if (!avatar) return;
    if (avatar.setPresence) avatar.setPresence(presence);
    else if (avatar.setMood) avatar.setMood(presence);
  }

  function setAvatarEmotion(emotion) {
    if (!avatar || !avatar.setEmotion) return;
    clearEmotionTimer();
    avatar.setEmotion(emotion || "neutral");
  }

  function resetAvatarEmotion() {
    setAvatarEmotion("neutral");
  }

  function flashAvatarEmotion(emotion) {
    if (!avatar || !avatar.setEmotion) return;
    if (!emotion || emotion === "neutral") {
      resetAvatarEmotion();
      return;
    }
    setAvatarEmotion(emotion);
    emotionResetTimer = setTimeout(() => {
      emotionResetTimer = null;
      if (!state.speaking) setAvatarEmotion("neutral");
    }, 2200);
  }

  const player = new VoicePlayer();
  player.onstate = (playing) => {
    state.speaking = playing;
    if (avatar) {
      if (playing) setAvatarPresence("talking");
      else setAvatarPresence(state.busy ? "thinking" : "idle");
    }
    if (playing) {
      setState("falando…");
    } else if (state.busy) {
      setState("pensando…");
    } else {
      setState(realtime ? "tempo real" : "pronta");
    }
  };
  player.onitemstart = (meta) => {
    clearEmotionTimer();
    if (avatar && avatar.setEmotion) {
      avatar.setEmotion((meta && meta.emotion) || "neutral");
    }
  };
  player.onidle = () => {
    clearEmotionTimer();
    if (avatar && avatar.setEmotion) avatar.setEmotion("neutral");
  };

  // ------------------------------------------------------------------ status

  function setState(text) {
    el.state.textContent = text;
    updatePetStatus();
  }

  function setDot(ok) {
    el.dot.classList.toggle("ok", !!ok);
    el.dot.classList.toggle("bad", !ok);
  }

  function addNotice(text, kind) {
    const div = document.createElement("div");
    div.className = "message " + (kind === "error" ? "error" : "notice");
    div.textContent = text;
    el.log.appendChild(div);
    scroll();
  }

  function addMessage(role, text) {
    const div = document.createElement("div");
    div.className = "message " + role;
    div.textContent = text;
    el.log.appendChild(div);
    scroll();
    return div;
  }

  function scroll() {
    el.log.scrollTop = el.log.scrollHeight;
  }

  // --------------------------------------------------------------- streaming

  let assistantEl = null;
  let assistantNode = null;
  let cursorEl = null;

  function beginAssistant() {
    endAssistant();
    assistantEl = document.createElement("div");
    assistantEl.className = "message assistant";
    assistantNode = document.createTextNode("");
    cursorEl = document.createElement("span");
    cursorEl.className = "cursor";
    assistantEl.appendChild(assistantNode);
    assistantEl.appendChild(cursorEl);
    el.log.appendChild(assistantEl);
    scroll();
  }

  function appendToken(text) {
    if (!assistantEl) beginAssistant();
    assistantNode.appendData(text);
    scroll();
  }

  function endAssistant() {
    if (!assistantEl) return;
    if (cursorEl) cursorEl.remove();
    if (!assistantNode.data.trim()) assistantEl.remove();
    assistantEl = null;
    assistantNode = null;
    cursorEl = null;
  }

  // --------------------------------------------------------------- websocket

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(
      proto + "://" + location.host + "/ws?session=" + encodeURIComponent(session)
    );
    ws.onopen = () => {
      retry = 0;
      setDot(true);
      setState("pronta");
    };
    ws.onclose = (event) => {
      setDot(false);
      if (event && event.code === 4401) {
        if (window.mikoNetwork) {
          window.mikoNetwork.getStatus().then((auth) => window.mikoNetwork.showPairing(auth));
        }
        return;
      }
      setState("reconectando…");
      if (realtime) stopRealtime(true);
      const wait = Math.min(8000, 400 * Math.pow(2, retry++));
      setTimeout(connect, wait);
    };
    ws.onerror = () => {};
    ws.onmessage = (event) => {
      let message;
      try {
        message = JSON.parse(event.data);
      } catch (_) {
        return;
      }
      handle(message);
    };
  }

  function send(payload) {
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    ws.send(JSON.stringify(payload));
    return true;
  }

  function handle(message) {
    switch (message.type) {
      case "start":
        state.busy = true;
        turnHadAudio = false;
        lastSentenceEmotion = "neutral";
        clearEmotionTimer();
        beginAssistant();
        setAvatarPresence("thinking");
        setState("pensando…");
        break;
      case "token":
        appendToken(message.text);
        if (state.busy && !state.speaking) setState("pensando…");
        break;
      case "sentence":
        if (message.emotion) lastSentenceEmotion = message.emotion;
        break;
      case "audio":
        if (el.voiceOfflineTag) {
          el.voiceOfflineTag.hidden = message.mime !== "audio/wav";
        }
        turnHadAudio = true;
        player.enqueue(message.data, message.mime, {
          seq: message.seq,
          emotion: message.emotion || "neutral",
        });
        break;
      case "done":
        state.busy = false;
        endAssistant();
        setAvatarPresence(state.speaking ? "talking" : "idle");
        if (!turnHadAudio && lastSentenceEmotion !== "neutral") {
          flashAvatarEmotion(lastSentenceEmotion);
        }
        if (!state.speaking) setState(realtime ? "tempo real" : "pronta");
        break;
      case "stopped":
        state.busy = false;
        state.speaking = false;
        endAssistant();
        setAvatarPresence("idle");
        resetAvatarEmotion();
        setState(realtime ? "tempo real" : "pronta");
        break;
      case "vision_skip":
        // o modo tempo real olhou e decidiu não comentar
        if (!state.busy) {
          setState(realtime ? "tempo real" : "pronta");
          setAvatarPresence("idle");
        }
        break;
      case "usage":
        updateUsage(message.data);
        break;
      case "learned":
        if (message.items && message.items.length) {
          const summary = message.items.map((item) => item.content).join("; ");
          addNotice("Aprendi: " + summary);
          if (window.mikoLibrary) window.mikoLibrary.refreshLearning();
        }
        break;
      case "learning":
        if (window.mikoLibrary) window.mikoLibrary.refreshLearning();
        break;
      case "memory_notes":
        refreshNotes().catch(() => {});
        refreshConfig().catch(() => {});
        break;
      case "home":
        if (window.mikoHome) window.mikoHome.update(message.data);
        break;
      case "gaming":
        if (window.mikoGaming) window.mikoGaming.update(message.data);
        break;
      case "engine":
        updateEngineTag(message.name);
        break;
      case "vision_engine":
        if (el.visionLocalTag) {
          el.visionLocalTag.hidden = message.name !== "local";
        }
        break;
      case "vision_text":
        showVisionText(message.text || "", message.mode || "read");
        break;
      case "vision_objects":
        showVisionObjects(message.objects || [], message.caption || "", message.mode || "objects");
        break;
      case "vision_quality":
        showVisionQuality(message);
        break;
      case "music_state":
        musicState = {
          active: Boolean(message.active),
          bpm: Number(message.bpm) || 0,
          energy: Number(message.energy) || 0,
          confidence: Number(message.confidence) || 0,
          mood: message.mood || "neutral",
          beat: Boolean(message.beat),
          beat_phase: Number(message.beat_phase) || 0,
          debug:
            message.debug && typeof message.debug === "object"
              ? message.debug
              : musicState.debug,
          frames_received: Number(message.frames_received) || 0,
          seq: typeof message.seq === "number" ? message.seq : null,
        };
        if (musicFileWatch && musicState.active) {
          musicFileWatch.lastActive = {
            active: true,
            bpm: musicState.bpm,
            confidence: musicState.confidence,
            mood: musicState.mood,
            debug: musicState.debug,
          };
        }
        if (avatar && avatar.setMusic) avatar.setMusic(musicState);
        updateMusicUi();
        break;
      case "style":
        refreshConfig().catch(() => {});
        if (window.mikoStyle) window.mikoStyle.refresh();
        break;
      case "tools":
        if (message.items && message.items.length) {
          addNotice("Usei: " + message.items.map((item) => item.tool).join(", "));
        }
        break;
      case "tool_confirm":
        showToolConfirm(message);
        break;
      case "routines":
        refreshConfig().catch(() => {});
        if (message.message) addNotice(message.message);
        break;
      case "skills":
        refreshSkills().catch(() => {});
        refreshConfig().catch(() => {});
        break;
      case "skill_proposal":
        showSkillProposal(message);
        break;
      case "notice":
        addNotice(message.message, "notice");
        break;
      case "error":
        state.busy = false;
        state.speaking = false;
        player.stop();
        endAssistant();
        addNotice(message.message, "error");
        setAvatarPresence("idle");
        resetAvatarEmotion();
        if (realtime) {
          stopRealtime(true);
          addNotice("Assistente em tempo real pausado por causa do erro.", "notice");
        }
        setState("erro");
        break;
      default:
        break;
    }
  }

  // ------------------------------------------------------------------- turno

  function formatTokens(n) {
    n = Number(n) || 0;
    if (n >= 1000000) return (n / 1000000).toFixed(n >= 10000000 ? 0 : 1) + "M";
    if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k";
    return String(n);
  }

  function formatCost(value, calls) {
    if (calls === 0) return "—";
    if (config && config.llm && config.llm.provider === "ollama") return "grátis (local)";
    if (value === null || value === undefined) return "não informado";
    if (value === 0) return "US$ 0,00";
    if (value < 0.01) return "US$ " + value.toFixed(5).replace(".", ",");
    return "US$ " + value.toFixed(2).replace(".", ",");
  }

  function updateUsage(data) {
    if (!data || !data.today) return;
    const today = data.today;
    const all = data.all || today;
    const tag = "⚡ " + formatTokens(today.total) + " hoje";
    el.usageTag.textContent = tag;
    el.usageTag.title =
      "Hoje: " + today.total + " tokens (" + today.prompt + " entrada, " +
      today.completion + " saída) em " + today.requests + " chamadas" +
      (today.estimated ? " — parcialmente estimado" : "") +
      "\nTotal: " + all.total + " tokens · " + formatCost(all.cost, all.requests);
    el.infoTokensToday.textContent =
      formatTokens(today.total) + " · " + today.requests + " chamadas" +
      (today.estimated ? " (estimado)" : "");
    el.infoTokensTotal.textContent =
      formatTokens(all.total) + " · " + all.requests + " chamadas";
    el.infoTokensCost.textContent = formatCost(all.cost, all.requests);
  }

  async function resetUsage() {
    if (!confirm("Zerar o contador de tokens? O histórico do dia some.")) return;
    const response = await fetch("/api/usage/reset", { method: "POST" });
    if (response.ok) {
      updateUsage(await response.json());
      addNotice("Contador de tokens zerado.");
    } else {
      addNotice("Não consegui zerar o contador.", "error");
    }
  }

  function backendLabel(id) {
    const cfg = (config && config.tts) || {};
    const item = (cfg.backends || []).find((entry) => entry.id === id);
    return item ? item.label : id;
  }

  function renderTtsBackends() {
    const cfg = (config && config.tts) || {};
    const options = cfg.backends || [];
    [el.ttsEngines, el.voiceEngines].forEach((container) => {
      if (!container) return;
      container.innerHTML = "";
      options.forEach((item) => {
        const card = document.createElement("button");
        card.type = "button";
        card.className = "tts-engine";
        if (item.id === cfg.backend) card.classList.add("active");
        if (!item.available) card.classList.add("unavailable");
        card.disabled = !item.available;
        const title = document.createElement("strong");
        title.textContent = item.label;
        const detail = document.createElement("span");
        detail.textContent = item.detail || "";
        card.append(title, detail);
        card.addEventListener("click", () => selectTtsBackend(item.id));
        container.appendChild(card);
      });
    });
    const selected = options.find((item) => item.id === cfg.backend);
    const hint = selected ? selected.detail || selected.label : "";
    if (el.ttsBackendHint) el.ttsBackendHint.textContent = hint;
    if (el.voiceSheetHint) el.voiceSheetHint.textContent = hint;
  }

  function voiceTargets() {
    return [el.voiceSamples, el.voiceSamplesSheet].filter(Boolean);
  }

  function addVoiceButton(target, label, title, active, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "▶ " + label;
    button.title = title || "Ouvir e usar esta voz";
    if (active) button.classList.add("active");
    button.addEventListener("click", () => onClick(button));
    target.appendChild(button);
  }

  function renderVoiceSamples() {
    const cfg = (config && config.tts) || {};
    const profiles = cfg.profiles || [];
    voiceTargets().forEach((target) => {
      target.innerHTML = "";
      if (
        !profiles.length &&
        !cfg.sapi_ready &&
        !cfg.offline_ready &&
        !cfg.kokoro_ready
      ) {
        const none = document.createElement("span");
        none.className = "hint";
        none.textContent = !cfg.enabled
          ? "TTS desativado (backend 'none')."
          : "Sem perfis de voz para o backend atual.";
        target.appendChild(none);
        return;
      }
      profiles.forEach((profile) => {
        addVoiceButton(
          target,
          profile.label,
          "Ouvir e usar esta voz",
          cfg.profile === profile.id,
          (button) => {
            previewVoice(profile.id, button);
            selectVoiceProfile(profile.id);
          }
        );
      });
      if (cfg.offline_ready) {
        const piperVoices = Array.isArray(cfg.piper_voices)
          ? cfg.piper_voices
          : [];
        if (!piperVoices.length) {
          addVoiceButton(
            target,
            "Voz offline (Piper)",
            cfg.offline_label || "Piper",
            cfg.backend === "piper",
            (button) => {
              previewVoice("piper", button);
              selectTtsBackend("piper");
            }
          );
        } else {
          piperVoices.forEach((item) => {
            addVoiceButton(
              target,
              "Piper · " + (item.label || item.id),
              "Ouvir e usar " + (item.label || item.id),
              cfg.backend === "piper" && Boolean(item.active),
              (button) => {
                previewVoice("piper", button, item.id);
                applyVoiceChoice("piper", item.id);
              }
            );
          });
        }
      }
      if (cfg.kokoro_ready) {
        const kokoroVoices = Array.isArray(cfg.kokoro_voices)
          ? cfg.kokoro_voices
          : [];
        const voices = kokoroVoices.length
          ? kokoroVoices
          : [
              {
                id: cfg.kokoro_voice || "miko_final_c",
                label: cfg.kokoro_voice || "miko_final_c",
                gender: "",
              },
            ];
        voices.forEach((item) => {
          const label =
            "Kokoro · " +
            (item.label || item.id) +
            (item.gender ? " (" + item.gender + ")" : "");
          const hint =
            item.id === "miko_final_c"
              ? "Voz oficial da Miko — blend local, ~565 MB de RAM"
              : "Local, expressivo; ~565 MB de RAM";
          addVoiceButton(
            target,
            label,
            hint,
            cfg.backend === "kokoro" && Boolean(item.active),
            (button) => {
              previewVoice("kokoro", button, item.id);
              applyVoiceChoice("kokoro", item.id);
            }
          );
        });
      }
      if (cfg.sapi_ready) {
        addVoiceButton(
          target,
          "Reserva do Windows (SAPI)",
          cfg.sapi_label || "SAPI",
          cfg.backend === "sapi",
          (button) => {
            previewVoice("sapi", button);
            selectTtsBackend("sapi");
          }
        );
      }
    });
  }

  async function applyVoiceChoice(engine, voice) {
    const path =
      engine === "kokoro" ? "/api/tts/kokoro-voice" : "/api/tts/piper-voice";
    try {
      const response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ voice }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      let state = data;
      if (config && config.tts && config.tts.backend !== engine) {
        const backendResponse = await fetch("/api/tts/backend", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ backend: engine }),
        });
        const backendData = await backendResponse.json().catch(() => ({}));
        if (!backendResponse.ok) {
          throw new Error(backendData.detail || "HTTP " + backendResponse.status);
        }
        state = backendData;
      }
      if (config) config.tts = state;
      fillSettings();
      addNotice("Voz ativa: " + voiceLabel() + ".");
    } catch (err) {
      addNotice("Não consegui trocar a voz: " + err.message, "error");
      renderTtsBackends();
      renderVoiceSamples();
    }
  }

  async function selectTtsBackend(backend) {
    if (!backend) return;
    if (config && config.tts && config.tts.backend === backend) return;
    try {
      const response = await fetch("/api/tts/backend", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ backend }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      if (config) config.tts = data;
      fillSettings();
      addNotice("Motor de voz: " + backendLabel(data.backend || backend) + ".");
    } catch (err) {
      addNotice("Não consegui trocar o motor: " + err.message, "error");
      renderTtsBackends();
    }
  }

  async function selectVoiceProfile(profile) {
    if (config && config.tts && config.tts.profile === profile) return;
    try {
      const response = await fetch("/api/tts/profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      if (config) config.tts = data;
      if (el.voiceTag) el.voiceTag.textContent = "voz: " + voiceLabel();
      if (el.voiceChip) el.voiceChip.textContent = voiceChipLabel();
      renderTtsBackends();
      renderVoiceSamples();
      addNotice("Voz ativa: " + (data.profile || profile) + ".");
    } catch (err) {
      addNotice("Não consegui trocar a voz: " + err.message, "error");
    }
  }

  async function previewVoice(profile, button, voice) {
    const wasPlaying = button.classList.contains("playing");
    document.querySelectorAll(".voice-samples button").forEach((b) => b.classList.remove("playing"));
    player.stopPreview();
    if (wasPlaying) return;
    button.classList.add("playing");
    const params = new URLSearchParams({ profile });
    if (voice) params.set("voice", voice);
    try {
      player.stop();
      await player.preview(
        "/api/tts/preview?" + params.toString(),
        () => button.classList.remove("playing")
      );
    } catch (err) {
      button.classList.remove("playing");
      addNotice("Não consegui tocar a voz " + (voice || profile) + ": " + err.message, "error");
    }
  }

  let lastVisionText = "";
  let lastVisionObjects = [];
  let lastVisionCaption = "";
  let lastShot = null;

  function showVisionPanel(title) {
    if (!el.visionPanel) return;
    el.visionPanel.hidden = false;
    if (el.visionPanelTitle) el.visionPanelTitle.textContent = title;
    if (el.visionThumb) {
      el.visionThumb.hidden = !lastShot;
      if (lastShot) el.visionThumb.src = lastShot;
    }
  }

  function hideVisionPanel() {
    if (el.visionPanel) el.visionPanel.hidden = true;
  }

  function showVisionQuality(data) {
    if (!el.visionQuality) return;
    if (!data) {
      el.visionQuality.hidden = true;
      return;
    }
    const parts = [];
    if (data.brightness !== undefined) parts.push("brilho " + Math.round(data.brightness));
    if (data.sharpness !== undefined) parts.push("nitidez " + Math.round(data.sharpness));
    el.visionQuality.textContent = parts.length ? "Qualidade: " + parts.join(" · ") : "";
    el.visionQuality.hidden = !parts.length;
  }

  function showVisionText(text, mode) {
    lastVisionText = text || "";
    lastVisionObjects = [];
    lastVisionCaption = "";
    showVisionPanel(mode === "auto" ? "Texto lido" : "Texto lido pela câmera");
    if (el.visionText) {
      el.visionText.hidden = false;
      el.visionText.textContent = lastVisionText;
    }
    if (el.visionObjects) el.visionObjects.hidden = true;
    if (el.visionCaption) el.visionCaption.hidden = true;
  }

  function showVisionObjects(objects, caption, mode) {
    lastVisionText = "";
    lastVisionObjects = Array.isArray(objects) ? objects : [];
    lastVisionCaption = caption || "";
    showVisionPanel("Objetos reconhecidos");
    if (el.visionText) el.visionText.hidden = true;
    if (el.visionObjects) {
      el.visionObjects.hidden = false;
      el.visionObjects.innerHTML = "";
      for (const label of lastVisionObjects) {
        const chip = document.createElement("span");
        chip.className = "vision-chip";
        chip.textContent = label;
        el.visionObjects.appendChild(chip);
      }
      if (!lastVisionObjects.length) {
        const empty = document.createElement("span");
        empty.className = "hint";
        empty.textContent = "Nenhum objeto reconhecido.";
        el.visionObjects.appendChild(empty);
      }
    }
    if (el.visionCaption) {
      el.visionCaption.hidden = !lastVisionCaption;
      el.visionCaption.textContent = lastVisionCaption;
    }
  }

  function visionClipboardText() {
    if (lastVisionText) return lastVisionText;
    const parts = [];
    if (lastVisionObjects.length) parts.push(lastVisionObjects.join(", "));
    if (lastVisionCaption) parts.push(lastVisionCaption);
    return parts.join("\n");
  }

  function copyVision() {
    const text = visionClipboardText();
    if (!text) return;
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(
        () => addNotice("Texto da câmera copiado."),
        () => addNotice("Não consegui copiar o texto.", "error")
      );
      return;
    }
    const area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand("copy");
      addNotice("Texto da câmera copiado.");
    } catch (_) {
      addNotice("Copie manualmente o texto da câmera.", "notice");
    }
    area.remove();
  }

  function saveVision() {
    const text = visionClipboardText();
    if (!text) return;
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "miko-camera.txt";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    addNotice("Texto da câmera salvo em .txt.");
  }

  function askVision() {
    const text = visionClipboardText();
    if (!text) return;
    hideVisionPanel();
    submit(
      "Sobre o que a câmera acabou de ler:\n" +
        text +
        "\n\nO que você acha?"
    );
  }

  function submit(text) {
    text = (text || "").trim();
    if (!text) return;
    if (state.busy) send({ type: "stop" });
    player.ensure();
    player.stop();
    addMessage("user", text);
    state.busy = true;
    if (!send({ type: "user_text", text })) {
      addNotice("Sem conexão com o servidor.", "error");
      state.busy = false;
      return;
    }
    setAvatarPresence("thinking");
    setState("pensando…");
    el.input.value = "";
    autoresize();
  }

  // --------------------------------------------------------------- microfone

  let recognition = null;
  let recognitionText = "";
  let recognitionError = false;
  let mediaRecorder = null;
  let chunks = [];

  function startListening() {
    if (handsFree && handsFree.running) {
      toggleMuteHandsFree();
      return;
    }
    if (state.listening) return;
    if (!window.isSecureContext) {
      addNotice(
        "Voz ao vivo precisa de HTTPS. Abrindo o gravador do aparelho; " +
          "para push-to-talk, ative a rede com scripts/network-setup.ps1.",
        "notice"
      );
      pickAudio();
      return;
    }
    player.ensure();
    player.stop();
    state.listening = true;
    el.mic.classList.add("active");
    setAvatarPresence("listening");
    setState("ouvindo…");
    // Com faster-whisper instalado, o servidor transcreve melhor e funciona offline.
    const serverStt = !!(config && config.stt && config.stt.server);
    if (serverStt || !SR) startRecording();
    else startRecognition();
  }

  function stopListening() {
    if (!state.listening) return;
    state.listening = false;
    el.mic.classList.remove("active");
    if (recognition) {
      try {
        recognition.stop();
      } catch (_) {
        /* já parado */
      }
    } else if (mediaRecorder && mediaRecorder.state !== "inactive") {
      mediaRecorder.stop();
      setState("transcrevendo…");
    }
  }

  function startRecognition() {
    recognitionText = "";
    let finals = "";
    let interim = "";
    recognitionError = false;
    const rec = new SR();
    recognition = rec;
    rec.lang = "pt-BR";
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;

    rec.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        if (result.isFinal) finals += " " + result[0].transcript;
        else interim += " " + result[0].transcript;
      }
      recognitionText = (finals + " " + interim).trim();
      el.interim.textContent = recognitionText;
    };

    rec.onerror = (event) => {
      if (event.error === "no-speech" || event.error === "aborted") return;
      recognitionError = true;
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        addNotice("Permissão do microfone negada. Libere o microfone no navegador.", "error");
      } else if (event.error === "network") {
        addNotice(
          "A transcrição do navegador precisa de internet. Para uso offline, instale o " +
            "faster-whisper (requirements-stt.txt).",
          "notice"
        );
      } else {
        addNotice("Microfone: " + event.error, "error");
      }
    };

    rec.onend = () => {
      recognition = null;
      el.interim.textContent = "";
      el.mic.classList.remove("active");
      state.listening = false;
      setAvatarPresence("idle");
      setState("pronta");
      const text = (recognitionText || "").trim();
      if (!recognitionError && text) submit(text);
    };

    try {
      rec.start();
      // Se o usuário soltou o botão antes do microfone abrir, encerra já.
      if (!state.listening) {
        try {
          rec.stop();
        } catch (_) {
          /* ainda não iniciou */
        }
      }
    } catch (err) {
      recognition = null;
      state.listening = false;
      el.mic.classList.remove("active");
      addNotice("Não consegui abrir o microfone: " + err.message, "error");
    }
  }

  async function startRecording() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      chunks = [];
      const recorder = new MediaRecorder(stream);
      mediaRecorder = recorder;
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop());
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        mediaRecorder = null;
        await transcribeBlob(blob);
      };
      recorder.start();
      // Soltou o botão enquanto o navegador pedia permissão: para na hora.
      if (!state.listening) recorder.stop();
    } catch (err) {
      state.listening = false;
      el.mic.classList.remove("active");
      addNotice("Sem acesso ao microfone: " + err.message, "error");
      setState("pronta");
    }
  }

  async function transcribeBlob(blob) {
    setState("transcrevendo…");
    const body = new FormData();
    body.append("file", blob, "audio.webm");
    try {
      const response = await fetch("/api/stt", { method: "POST", body });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.detail || "HTTP " + response.status);
      }
      const { text } = await response.json();
      setState("pronta");
      if (text && text.trim()) submit(text);
      else setState("não entendi");
    } catch (err) {
      addNotice("Transcrição falhou: " + err.message, "error");
      setState("pronta");
    }
  }

  function pickAudio() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "audio/*";
    input.setAttribute("capture", "microphone");
    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      if (file) transcribeBlob(file);
    });
    input.click();
  }

  // ------------------------------------------------------- modo mãos-livres

  let handsFree = null;

  function handsFreeServer() {
    return !!(config && config.stt && config.stt.server);
  }

  async function transcribeHandsFree(blob) {
    setState("transcrevendo…");
    const body = new FormData();
    const name = blob.type.indexOf("wav") >= 0 ? "fala.wav" : "fala.webm";
    body.append("file", blob, name);
    try {
      const response = await fetch("/api/stt", { method: "POST", body });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.detail || "HTTP " + response.status);
      }
      const { text } = await response.json();
      return (text || "").trim();
    } finally {
      if (!state.busy) setState(realtime ? "tempo real" : "pronta");
    }
  }

  function ensureHandsFree() {
    if (!handsFree && window.createHandsFree) {
      handsFree = window.createHandsFree({
        server: handsFreeServer(),
        transcribe: transcribeHandsFree,
        onText: (text) => {
          if (text) submit(text);
        },
        onError: (message) => addNotice(message, "error"),
        onListening: (on) => {
          el.mic.classList.toggle("active", !!on);
          if (on) setState("ouvindo…");
          else if (!state.busy) setState(realtime ? "tempo real" : "pronta");
        },
        isBusy: () => state.busy,
        isSpeaking: () => !!(player.current || player.queue.length),
      });
    }
    return handsFree;
  }

  function syncMicButton() {
    const active = !!(handsFree && handsFree.running);
    el.mic.classList.toggle("hands-free", active);
    el.mic.classList.toggle("muted", active && handsFree.muted);
    el.mic.title = active
      ? handsFree.muted
        ? "Microfone do tempo real pausado — clique para retomar"
        : "Microfone do tempo real ligado — clique para pausar"
      : "Segure para falar (ou espaço)";
  }

  async function startHandsFree() {
    if (handsFree && handsFree.running) return true;
    const hf = ensureHandsFree();
    if (!hf) {
      addNotice("Este navegador não suporta o microfone mãos-livres.", "error");
      return false;
    }
    try {
      await hf.start();
      syncMicButton();
      return true;
    } catch (err) {
      addNotice("Microfone do tempo real indisponível: " + (err.message || err), "error");
      return false;
    }
  }

  function stopHandsFree() {
    if (handsFree) handsFree.stop();
    el.mic.classList.remove("hands-free", "muted", "active");
    el.mic.title = "Segure para falar (ou espaço)";
  }

  function toggleMuteHandsFree() {
    if (!handsFree || !handsFree.running) return false;
    handsFree.setMuted(!handsFree.muted);
    syncMicButton();
    addNotice(
      handsFree.muted
        ? "Microfone do tempo real pausado. Clique no microfone para retomar."
        : "Microfone do tempo real retomado."
    );
    return true;
  }

  // ------------------------------------------------------------------ câmera

  let camera = null;
  let lookTimer = null;
  let realtime = false;
  let lastLookAt = 0;
  let lastLookHash = null;
  const LOOK_CHANGE = 5; // bits diferentes (hash 8x8) para considerar "mudou"

  function visionCfg() {
    return (config && config.vision) || {};
  }

  function visionReady() {
    return !!(config && config.vision && config.vision.enabled);
  }

  function ensureCamera() {
    if (!camera && window.createCamera) {
      camera = window.createCamera({ video: el.cameraVideo });
    }
    return camera;
  }

  async function waitForShot() {
    if (camera && camera.waitForFrame) {
      const fresh = await camera.waitForFrame(1800);
      if (!fresh) return null;
    }
    for (let i = 0; i < 10; i++) {
      const shot = camera && camera.snapshot();
      if (shot) return shot;
      await new Promise((resolve) => setTimeout(resolve, 120));
    }
    return null;
  }

  function pickPhoto() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/*";
    input.setAttribute("capture", "environment");
    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      if (!file) return;
      if (file.size > 2.5 * 1024 * 1024) {
        addNotice("Foto grande demais (máx. ~2,5 MB).", "error");
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        const data = String(reader.result || "");
        if (!data) return;
        lastShot = data;
        showVisionPanel("Foto enviada");
        if (state.busy) send({ type: "stop" });
        player.ensure();
        player.stop();
        addMessage("user", "📷 foto");
        state.busy = true;
        setAvatarPresence("thinking");
        setState("olhando…");
        if (!send({ type: "look", image: data, text: el.input.value.trim(), proactive: false })) {
          state.busy = false;
          setState("pronta");
          addNotice("Sem conexão com o servidor.", "error");
        }
      };
      reader.readAsDataURL(file);
    });
    input.click();
  }

  function cameraFacingLabel() {
    return camera && camera.facing === "environment" ? "traseira" : "frontal";
  }

  function updateCameraUi() {
    const active = !!(camera && camera.active);
    if (el.btnFlipCamera) {
      el.btnFlipCamera.hidden = !active;
      el.btnFlipCamera.disabled = !active;
      el.btnFlipCamera.title = active
        ? "Trocar câmera (agora: " + cameraFacingLabel() + ")"
        : "Trocar câmera";
    }
    if (el.cameraLabel && active) {
      el.cameraLabel.textContent = "câmera " + cameraFacingLabel();
    }
  }

  async function flipCamera() {
    if (!camera || !camera.active) {
      addNotice("Ligue a câmera primeiro para trocar.", "notice");
      return;
    }
    await camera.flip();
    updateCameraUi();
    if (camera.active) {
      addNotice("Câmera " + cameraFacingLabel() + " ativa.");
    } else {
      addNotice("Não consegui trocar a câmera.", "error");
    }
  }

  async function enableCamera({ quiet = false } = {}) {
    if (!visionReady()) {
      if (!quiet) addNotice("Visão desativada nas configurações (settings.json).", "error");
      return false;
    }
    const cam = ensureCamera();
    if (!cam) {
      addNotice("Este navegador não expõe a câmera.", "error");
      return false;
    }
    if (cam.active) return true;
    try {
      await cam.start();
    } catch (err) {
      addNotice("Sem acesso à câmera: " + (err.message || err), "error");
      return false;
    }
    el.cameraPip.hidden = false;
    el.cameraTag.hidden = false;
    el.btnCamera.classList.add("active");
    el.btnCamera.title = "Desligar câmera";
    updateCameraUi();
    setState("câmera ligada");
    return true;
  }

  function stopRealtime(silent = true) {
    realtime = false;
    stopHandsFree();
    if (lookTimer) {
      clearTimeout(lookTimer);
      lookTimer = null;
    }
    if (el.realtimeToggle) el.realtimeToggle.checked = false;
    if (!silent) addNotice("Assistente em tempo real desligado.");
  }

  function disableCamera({ announce = false } = {}) {
    stopRealtime(true);
    if (camera) camera.stop();
    lastLookHash = null;
    el.cameraPip.hidden = true;
    el.cameraTag.hidden = true;
    el.btnCamera.classList.remove("active");
    el.btnCamera.title = "Ligar câmera";
    updateCameraUi();
    if (!state.busy) setState("pronta");
    if (announce) addNotice("Câmera desligada.");
  }

  function scheduleRealtime() {
    if (lookTimer) clearTimeout(lookTimer);
    const seconds = Math.max(5, Number(visionCfg().interval) || 20);
    lookTimer = setTimeout(realtimeTick, seconds * 1000);
  }

  async function realtimeTick() {
    lookTimer = null;
    if (!realtime) return;
    if (!camera || !camera.active) {
      stopRealtime(true);
      return;
    }
    if (!state.busy) await shotAndLook(true);
    scheduleRealtime();
  }

  function startRealtime() {
    realtime = true;
    if (el.realtimeToggle) el.realtimeToggle.checked = true;
    lastLookHash = null;
    const seconds = Math.max(5, Number(visionCfg().interval) || 20);
    startHandsFree();
    addNotice(
      "Assistente em tempo real ligado. Ela olha pela câmera a cada " +
        seconds +
        "s, comenta objetos, aparência e expressões quando algo muda e deixa o " +
        "microfone aberto para você falar sem apertar nada."
    );
    scheduleRealtime();
  }

  async function toggleCamera() {
    if (camera && camera.active) {
      disableCamera({ announce: true });
      return;
    }
    if (!window.isSecureContext) {
      addNotice("Câmera ao vivo precisa de HTTPS; escolha uma foto.", "notice");
      pickPhoto();
      return;
    }
    await enableCamera();
  }

  async function onRealtimeChange() {
    if (!el.realtimeToggle.checked) {
      stopRealtime(false);
      return;
    }
    if (!window.isSecureContext) {
      el.realtimeToggle.checked = false;
      addNotice("O assistente em tempo real precisa de HTTPS.", "error");
      return;
    }
    const ok = await enableCamera();
    if (!ok) {
      el.realtimeToggle.checked = false;
      return;
    }
    startRealtime();
  }

  async function manualLook(mode = "") {
    if (!window.isSecureContext) {
      addNotice("Câmera ao vivo precisa de HTTPS; escolha uma foto.", "notice");
      pickPhoto();
      return;
    }
    if (!camera || !camera.active) {
      const ok = await enableCamera();
      if (!ok) return;
    }
    await shotAndLook(false, el.input.value.trim(), mode);
  }

  async function shotAndLook(proactive, text = "", mode = "") {
    if (!camera || !camera.active) return false;
    const shot = await waitForShot();
    if (!shot) {
      if (!proactive) addNotice("A câmera ainda não entregou um quadro.", "error");
      return false;
    }
    if (!proactive) {
      hideVisionPanel();
      lastShot = shot.data;
      showVisionPanel("Olhando pela câmera…");
      showVisionQuality(null);
    }

    const minGap = Math.max(4, Number(visionCfg().min_gap) || 8) * 1000;
    if (proactive) {
      // modo tempo real: só gasta tokens quando a cena mudou e passou o intervalo mínimo
      if (state.busy) return false;
      if (
        lastLookHash &&
        window.hammingDistance(shot.hash, lastLookHash) < LOOK_CHANGE
      ) {
        return false;
      }
      if (Date.now() - lastLookAt < minGap) return false;
      lastLookHash = shot.hash;
      lastLookAt = Date.now();
      setState("olhando…");
      return send({ type: "look", image: shot.data, proactive: true });
    }

    if (state.busy) send({ type: "stop" });
    player.ensure();
    player.stop();
    lastLookHash = shot.hash;
    lastLookAt = Date.now();
    const labels = {
      read: "📖 lendo texto",
      objects: "🔎 procurando objetos",
      auto: "👁 olhando e lendo",
    };
    addMessage(
      "user",
      (labels[mode] || "👁 mostrando a câmera") + (text ? ": " + text : "")
    );
    if (text) {
      el.input.value = "";
      autoresize();
    }
    state.busy = true;
    setAvatarPresence("thinking");
    setState(
      mode === "read" ? "lendo…" : mode === "objects" ? "reconhecendo…" : "olhando…"
    );
    if (!send({ type: "look", image: shot.data, text, proactive: false, mode })) {
      state.busy = false;
      setState("pronta");
      addNotice("Sem conexão com o servidor.", "error");
      return false;
    }
    return true;
  }

  // ------------------------------------------------------------------ avatar

  function avatarConfig() {
    return (config && config.avatar) || {};
  }

  function selectedAvatarModel() {
    if (!el.avatarSelect) return null;
    const models = (avatarCatalog && avatarCatalog.models) || [];
    return models.find((entry) => entry.installed && entry.model === el.avatarSelect.value) || null;
  }

  function updateAvatarLabels() {
    if (el.avatarZoomValue) {
      el.avatarZoomValue.textContent = Number(el.avatarZoom.value).toFixed(2) + "×";
    }
    if (el.avatarOffsetYValue) {
      el.avatarOffsetYValue.textContent = Number(el.avatarOffsetY.value).toFixed(2);
    }
    if (el.avatarOffsetXValue) {
      el.avatarOffsetXValue.textContent = Number(el.avatarOffsetX.value).toFixed(2);
    }
  }

  function updateAvatarStatus() {
    const info = (window.__mikoLive2D && window.__mikoLive2D.info) || null;
    if (el.avatarStatus) {
      if (info && info.mouthParam) {
        el.avatarStatus.textContent =
          "boca: " + info.mouthParam +
          (info.mouthDetected ? "" : " (fallback)") +
          " · " + (info.expressions || []).length + " expressão(ões)" +
          (info.expression ? " · " + info.expression : "");
      } else {
        el.avatarStatus.textContent = "Avatar embutido ou modelo sem parâmetro de boca.";
      }
    }
    const entry = selectedAvatarModel();
    if (el.avatarLicense) {
      el.avatarLicense.textContent = entry
        ? [entry.license, entry.source].filter(Boolean).join(" · ")
        : "";
    }
    if (el.avatarPath && avatarCatalog) {
      el.avatarPath.textContent = avatarCatalog.models_dir || "ui/models";
    }
  }

  function renderAvatarOptions() {
    if (!el.avatarSelect) return;
    const current = avatarConfig().model || "";
    const models = (avatarCatalog && avatarCatalog.models) || [];
    el.avatarSelect.innerHTML = "";
    el.avatarSelect.add(new Option("Avatar embutido", "doll"));
    models.forEach((entry) => {
      const label = entry.name + (entry.installed ? "" : " (não instalado)");
      const option = new Option(label, entry.installed ? entry.model : "missing:" + entry.id);
      option.disabled = !entry.installed;
      el.avatarSelect.add(option);
    });
    const installed = models.some((entry) => entry.installed && entry.model === current);
    el.avatarSelect.value = installed ? current : "doll";
    updateAvatarStatus();
    renderAvatarRecommended();
  }

  function syncAvatarControls() {
    const cfg = avatarConfig();
    if (el.avatarZoom) el.avatarZoom.value = cfg.zoom || 1;
    if (el.avatarOffsetX) el.avatarOffsetX.value = cfg.offset_x || 0;
    if (el.avatarOffsetY) el.avatarOffsetY.value = cfg.offset_y || 0;
    updateAvatarLabels();
    if (avatarCatalog) renderAvatarOptions();
  }

  async function loadAvatars() {
    try {
      const response = await fetch("/api/avatars");
      if (!response.ok) return;
      avatarCatalog = await response.json();
      renderAvatarOptions();
      updateAvatarStatus();
    } catch (_) {
      /* servidor antigo ou offline */
    }
  }

  function renderAvatarRecommended() {
    if (!el.avatarRecommended) return;
    const models = (avatarCatalog && avatarCatalog.models) || [];
    const downloadable = models.filter(
      (entry) => entry.download && entry.download.url
    );
    el.avatarRecommended.innerHTML = "";
    if (!downloadable.length) return;
    const hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = "Modelos oficiais (download do site da Live2D):";
    el.avatarRecommended.appendChild(hint);
    downloadable.forEach((entry) => {
      const card = document.createElement("div");
      card.className = "avatar-card";
      const head = document.createElement("div");
      head.className = "avatar-card-head";
      const name = document.createElement("span");
      name.className = "avatar-card-name";
      name.textContent = entry.name;
      const status = document.createElement("span");
      status.className = "avatar-card-meta";
      status.textContent = entry.installed ? "instalado" : "não instalado";
      head.append(name, status);
      card.appendChild(head);

      const meta = document.createElement("span");
      meta.className = "avatar-card-meta";
      const parts = [];
      if (entry.download.size_mb) parts.push("download ~" + entry.download.size_mb + " MB");
      if (entry.license) parts.push(entry.license);
      meta.textContent = parts.join(" · ");
      card.appendChild(meta);

      const actions = document.createElement("div");
      actions.className = "settings-actions";
      const install = document.createElement("button");
      install.type = "button";
      install.textContent = entry.installed ? "Reinstalar" : "Baixar";
      if (!entry.installed) install.className = "primary";
      install.addEventListener("click", () => openAvatarInstall(entry));
      actions.appendChild(install);
      if (entry.source) {
        const source = document.createElement("button");
        source.type = "button";
        source.textContent = "Página oficial";
        source.addEventListener("click", () =>
          window.open(entry.source, "_blank", "noopener")
        );
        actions.appendChild(source);
      }
      card.appendChild(actions);
      el.avatarRecommended.appendChild(card);
    });
  }

  function refreshAvatarInstallButton() {
    if (!el.avatarInstallStart) return;
    el.avatarInstallStart.disabled = !(
      installEntry &&
      el.avatarAcceptTerms &&
      el.avatarAcceptTerms.checked &&
      !installBusy
    );
  }

  function openAvatarInstall(entry) {
    installEntry = entry;
    installBusy = false;
    const download = entry.download || {};
    if (el.avatarInstallTitle) el.avatarInstallTitle.textContent = "Baixar " + entry.name;
    if (el.avatarInstallText) {
      const size = download.size_mb ? "~" + download.size_mb + " MB" : "tamanho desconhecido";
      el.avatarInstallText.textContent =
        "Download oficial (" + size + "). O runtime será extraído para ui/models/" +
        (entry.folder || entry.id) + "." +
        (entry.installed ? " O modelo já está instalado; isto substitui a pasta." : "");
    }
    if (el.avatarInstallVariant && el.avatarInstallVariantWrap) {
      const variants = download.variants || {};
      const keys = Object.keys(variants);
      el.avatarInstallVariant.innerHTML = "";
      keys.forEach((key) => {
        const spec = variants[key] || {};
        el.avatarInstallVariant.add(new Option(spec.label || key, key));
      });
      el.avatarInstallVariantWrap.hidden = keys.length === 0;
      if (keys.length) {
        el.avatarInstallVariant.value = download.default_variant || keys[0];
      }
    }
    if (el.avatarInstallLicense) {
      el.avatarInstallLicense.innerHTML = "";
      el.avatarInstallLicense.append(
        (entry.license || "Live2D Sample Data") + ". Consulte os "
      );
      const terms = document.createElement("a");
      terms.href = "https://www.live2d.com/en/learn/sample/model-terms/";
      terms.target = "_blank";
      terms.rel = "noopener";
      terms.textContent = "termos de uso";
      el.avatarInstallLicense.appendChild(terms);
      el.avatarInstallLicense.append(" e a ");
      const license = document.createElement("a");
      license.href =
        "https://www.live2d.com/eula/live2d-free-material-license-agreement_en.html";
      license.target = "_blank";
      license.rel = "noopener";
      license.textContent = "licença de material";
      el.avatarInstallLicense.appendChild(license);
      el.avatarInstallLicense.append(".");
    }
    if (el.avatarAcceptTerms) el.avatarAcceptTerms.checked = false;
    if (el.avatarInstallProgressWrap) el.avatarInstallProgressWrap.hidden = true;
    if (el.avatarInstallBar) el.avatarInstallBar.style.width = "0%";
    if (el.avatarInstallStatus) el.avatarInstallStatus.textContent = "Aguardando confirmação.";
    refreshAvatarInstallButton();
    if (el.avatarInstallDialog && !el.avatarInstallDialog.open) {
      el.avatarInstallDialog.showModal();
    }
  }

  function closeAvatarInstall() {
    if (el.avatarInstallDialog && el.avatarInstallDialog.open) {
      el.avatarInstallDialog.close();
    }
  }

  async function startAvatarInstall() {
    if (!installEntry || !el.avatarAcceptTerms || !el.avatarAcceptTerms.checked) return;
    const entry = installEntry;
    installBusy = true;
    refreshAvatarInstallButton();
    if (el.avatarInstallProgressWrap) el.avatarInstallProgressWrap.hidden = false;
    if (el.avatarInstallBar) el.avatarInstallBar.style.width = "2%";
    if (el.avatarInstallStatus) el.avatarInstallStatus.textContent = "Iniciando download…";
    const payload = {
      id: entry.id,
      variant:
        el.avatarInstallVariant &&
        el.avatarInstallVariantWrap &&
        !el.avatarInstallVariantWrap.hidden
          ? el.avatarInstallVariant.value
          : "",
      accept_terms: true,
      replace: !!entry.installed,
    };
    try {
      const response = await fetch("/api/avatars/install", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      startAvatarInstallPolling(entry.id);
    } catch (err) {
      installBusy = false;
      refreshAvatarInstallButton();
      if (el.avatarInstallProgressWrap) el.avatarInstallProgressWrap.hidden = true;
      if (el.avatarInstallStatus) el.avatarInstallStatus.textContent = err.message;
    }
  }

  function startAvatarInstallPolling(installedId) {
    if (installTimer) clearInterval(installTimer);
    installTimer = window.setInterval(async () => {
      try {
        const response = await fetch("/api/avatars/job");
        if (!response.ok) return;
        const job = await response.json();
        const percent = Math.max(0, Math.min(100, Number(job.percent) || 0));
        if (el.avatarInstallBar) {
          el.avatarInstallBar.style.width = Math.max(2, percent) + "%";
        }
        if (el.avatarInstallStatus) {
          el.avatarInstallStatus.textContent =
            (job.error || job.phase || "instalando") +
            (job.running ? " · " + percent + "%" : "");
        }
        if (job.running) return;
        clearInterval(installTimer);
        installTimer = null;
        if (job.error) {
          installBusy = false;
          refreshAvatarInstallButton();
          return;
        }
        await finishAvatarInstall(installedId);
      } catch (_) {
        /* tenta de novo no próximo ciclo */
      }
    }, 700);
  }

  async function finishAvatarInstall(installedId) {
    installBusy = false;
    refreshAvatarInstallButton();
    if (el.avatarInstallDialog && el.avatarInstallDialog.open) {
      el.avatarInstallDialog.close();
    }
    await loadAvatars();
    const entry = ((avatarCatalog && avatarCatalog.models) || []).find(
      (item) => item.id === installedId && item.installed
    );
    if (entry && el.avatarSelect) {
      el.avatarSelect.value = entry.model;
      const focus = entry.focus || {};
      el.avatarZoom.value = focus.zoom || 1.6;
      el.avatarOffsetX.value = focus.offset_x || 0;
      el.avatarOffsetY.value =
        focus.offset_y != null ? focus.offset_y : 0.12;
      updateAvatarLabels();
      await saveAvatar();
    }
    addNotice(entry ? "Modelo instalado: " + entry.name : "Modelo instalado.");
  }

  function onAvatarInstallClosed() {
    if (installTimer) {
      clearInterval(installTimer);
      installTimer = null;
    }
    if (installBusy) {
      installBusy = false;
      fetch("/api/avatars/job/cancel", { method: "POST" }).catch(() => {});
    }
    installEntry = null;
    refreshAvatarInstallButton();
  }

  function avatarPayload() {
    const value = el.avatarSelect.value;
    const doll = value === "doll" || !value;
    return {
      mode: doll ? "doll" : "live2d",
      model: doll ? "" : value,
      zoom: Number(el.avatarZoom.value) || 1,
      offset_x: Number(el.avatarOffsetX.value) || 0,
      offset_y: Number(el.avatarOffsetY.value) || 0,
      focus: Number(el.avatarZoom.value) > 1.05 ? "face" : "full",
      mouth_gain: Number(avatarConfig().mouth_gain) || 1.7,
      expressions: avatarConfig().expressions || {},
    };
  }

  async function saveAvatar() {
    try {
      const response = await fetch("/api/avatar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(avatarPayload()),
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        addNotice(data.detail || "Não consegui salvar o avatar.", "error");
        return;
      }
      const data = await response.json();
      config.avatar = data.avatar;
      await initAvatar();
      updateAvatarStatus();
      addNotice("Avatar atualizado.");
    } catch (_) {
      addNotice("Sem conexão com o servidor.", "error");
    }
  }

  function onFramingInput() {
    updateAvatarLabels();
    if (avatar && avatar.setFraming) {
      avatar.setFraming({
        zoom: Number(el.avatarZoom.value),
        offsetX: Number(el.avatarOffsetX.value),
        offsetY: Number(el.avatarOffsetY.value),
      });
    }
  }

  function faceFraming() {
    const entry = selectedAvatarModel();
    const preset = (entry && entry.focus) || { zoom: 1.6, offset_x: 0, offset_y: 0.12 };
    el.avatarZoom.value = preset.zoom || 1.6;
    el.avatarOffsetX.value = preset.offset_x || 0;
    el.avatarOffsetY.value = preset.offset_y || 0;
    onFramingInput();
  }

  function onAvatarSelect() {
    const entry = selectedAvatarModel();
    if (entry && entry.focus) {
      el.avatarZoom.value = entry.focus.zoom || 1.6;
      el.avatarOffsetX.value = entry.focus.offset_x || 0;
      el.avatarOffsetY.value =
        entry.focus.offset_y != null ? entry.focus.offset_y : 0.12;
      updateAvatarLabels();
    }
    updateAvatarStatus();
  }

  async function initAvatar() {
    if (petWindow) closePetPip();
    const old = document.getElementById("avatar");
    if (!old) return;
    const fresh = old.cloneNode(false);
    old.replaceWith(fresh);
    if (avatar && avatar.destroy) {
      try {
        avatar.destroy();
      } catch (_) {
        /* avatar antigo já saiu */
      }
    }
    avatar = null;
    const cfg = avatarConfig();
    const entry = selectedAvatarModel();
    const expressions = {
      ...((entry && entry.expressions) || {}),
      ...(cfg.expressions || {}),
    };
    const wantsLive2D = (cfg.mode === "live2d" || cfg.mode === "auto") && cfg.model;
    if (wantsLive2D && window.loadLive2DModel) {
      try {
        setState("carregando avatar…");
        avatar = await window.loadLive2DModel(fresh, cfg.model, {
          coreUrl: config.live2d_core ? "/static/vendor/live2dcubismcore.min.js" : null,
          zoom: cfg.zoom,
          offsetX: cfg.offset_x,
          offsetY: cfg.offset_y,
          focus: cfg.focus,
          mouthGain: cfg.mouth_gain,
          expressions,
        });
        window.mikoAvatar = avatar;
        if (avatar && avatar.setMusic) avatar.setMusic(musicState);
        setState("pronta");
        updateAvatarStatus();
        return;
      } catch (err) {
        console.warn("Live2D indisponível:", err);
        addNotice("Live2D não carregou (" + err.message + "). Usando o avatar embutido.");
      }
    }
    avatar = window.createDollAvatar(fresh);
    window.mikoAvatar = avatar;
    if (avatar && avatar.setMusic) avatar.setMusic(musicState);
    window.__mikoLive2D = { status: "doll" };
    updateAvatarStatus();
  }

  function startLevelLoop() {
    function tick() {
      if (avatar) avatar.setLevel(state.speaking ? player.level() : 0);
      requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  // -------------------------------------------------------------- interface

  function autoresize() {
    el.input.style.height = "auto";
    el.input.style.height = Math.min(el.input.scrollHeight, 132) + "px";
  }

  function activeVoiceName(cfg, key) {
    const match = (cfg[key] || []).find((item) => item && item.active);
    return match ? match.label || match.id : "";
  }

  function voiceLabel() {
    const cfg = (config && config.tts) || {};
    if (!cfg.enabled) return "só texto";
    if (cfg.backend === "piper") {
      return activeVoiceName(cfg, "piper_voices") || cfg.voice || "Piper";
    }
    if (cfg.backend === "kokoro") {
      return (
        activeVoiceName(cfg, "kokoro_voices") ||
        cfg.kokoro_voice ||
        cfg.voice ||
        "miko_final_c"
      );
    }
    if (cfg.backend === "sapi") return cfg.sapi_voice || cfg.voice || "SAPI";
    const match = (cfg.profiles || []).find((p) => p.id === cfg.profile);
    if (match) return match.label;
    return cfg.voice || "";
  }

  function voiceChipLabel() {
    const cfg = (config && config.tts) || {};
    if (!cfg.enabled) return "sem voz";
    if (cfg.backend === "kokoro") return "Kokoro · " + voiceLabel();
    if (cfg.backend === "piper") return "Piper · " + voiceLabel();
    if (cfg.backend === "sapi") return "SAPI";
    const match = (cfg.profiles || []).find((p) => p.id === cfg.profile);
    if (match) return match.label;
    return cfg.backend === "auto" ? "Automático" : "Edge";
  }

  function routineWhen(item) {
    if (item.kind === "reminder" && item.at) {
      const date = new Date(item.at);
      if (!Number.isNaN(date.getTime())) {
        return date.toLocaleString("pt-BR", {
          day: "2-digit",
          month: "2-digit",
          hour: "2-digit",
          minute: "2-digit",
        });
      }
      return item.at;
    }
    if (item.kind === "daily") return "todos os dias às " + (item.at || "—");
    if (item.kind === "interval") return "a cada " + item.interval_minutes + " min";
    if (item.kind === "phrase") return "quando você disser “" + (item.trigger || "") + "”";
    return "";
  }

  function renderTools(items, allowed) {
    if (!el.toolsList) return;
    el.toolsList.innerHTML = "";
    if (!items.length) {
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "Nenhuma ferramenta disponível.";
      el.toolsList.appendChild(hint);
      return;
    }
    const perms = new Set(allowed || []);
    items.forEach((item) => {
      const needed = item.permissions || [];
      const blocked = needed.some((p) => !perms.has(p) && !perms.has("all"));
      const row = document.createElement("div");
      row.className = "tool-row" + (blocked ? " blocked" : "");
      const main = document.createElement("div");
      main.className = "routine-main";
      const title = document.createElement("strong");
      title.textContent = item.name;
      const desc = document.createElement("span");
      desc.textContent = item.description;
      main.append(title, desc);
      const meta = document.createElement("span");
      meta.className = "tool-meta";
      const perm = document.createElement("span");
      perm.className = "tool-perm";
      perm.textContent = (needed.join(" · ") || "livre") + (blocked ? " · bloqueada" : "");
      meta.appendChild(perm);
      if (item.requires_confirmation) {
        const confirmTag = document.createElement("span");
        confirmTag.className = "tool-perm";
        confirmTag.textContent = "confirmação";
        meta.appendChild(confirmTag);
      }
      row.append(main, meta);
      el.toolsList.appendChild(row);
    });
  }

  async function saveAgentPermissions() {
    const permissions = ["read", "memory", "time", "routines"];
    if (el.permWrite && el.permWrite.checked) permissions.push("write");
    if (el.permHome && el.permHome.checked) permissions.push("home");
    if (el.permGame && el.permGame.checked) permissions.push("game");
    try {
      const response = await fetch("/api/agent/permissions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ permissions }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      addNotice("Permissões do agente atualizadas.");
      await refreshConfig();
      await refreshToolAudit();
    } catch (err) {
      addNotice("Não consegui salvar permissões: " + err.message, "error");
      fillSettings();
    }
  }

  async function onPermissionToggle() {
    if (el.permWrite && el.permWrite.checked) {
      const ok = confirm(
        "Permitir que a Miko escreva e apague arquivos no workspace? " +
          "Toda escrita pelo agente vai pedir sua confirmação e ter backup."
      );
      if (!ok) {
        el.permWrite.checked = false;
        return;
      }
    }
    if (el.permHome && el.permHome.checked) {
      const ok = confirm(
        "Permitir que a Miko consulte e controle a casa inteligente? " +
          "O controle de aparelhos vai pedir sua confirmação."
      );
      if (!ok) {
        el.permHome.checked = false;
        return;
      }
    }
    if (el.permGame && el.permGame.checked) {
      const ok = confirm(
        "Permitir que a Miko use o Modo Gaming e envie ações aos jogos? " +
          "Ações de maior risco pedem confirmação e o modo do jogo limita o controle."
      );
      if (!ok) {
        el.permGame.checked = false;
        return;
      }
    }
    await saveAgentPermissions();
  }

  function formatAuditTime(ts) {
    const date = new Date(Number(ts || 0) * 1000);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function renderToolAudit(items) {
    if (!el.toolAuditList) return;
    el.toolAuditList.innerHTML = "";
    if (!items.length) {
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "Nenhuma ação registrada ainda.";
      el.toolAuditList.appendChild(hint);
      return;
    }
    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "audit-row";
      const main = document.createElement("div");
      main.className = "routine-main";
      const title = document.createElement("strong");
      title.textContent = item.tool;
      const desc = document.createElement("span");
      desc.textContent =
        formatAuditTime(item.ts) + " · " + (item.summary || item.decision || "");
      main.append(title, desc);
      const status = document.createElement("span");
      status.className = "audit-status" + (item.ok ? "" : " fail");
      status.textContent = item.ok ? "ok" : item.decision || "falhou";
      row.append(main, status);
      if (item.backup_id) {
        const restore = document.createElement("button");
        restore.type = "button";
        restore.dataset.action = "restore";
        restore.dataset.id = item.backup_id;
        restore.textContent = "Restaurar";
        row.appendChild(restore);
      }
      el.toolAuditList.appendChild(row);
    });
  }

  async function refreshToolAudit() {
    if (!el.toolAuditList) return;
    try {
      const response = await fetch("/api/tools/audit?limit=20");
      if (!response.ok) return;
      const data = await response.json();
      renderToolAudit(data.items || []);
    } catch (_) {
      /* auditoria é opcional na tela */
    }
  }

  async function handleAuditAction(event) {
    const button = event.target.closest('button[data-action="restore"]');
    if (!button) return;
    const id = button.dataset.id;
    if (!id) return;
    if (!confirm("Restaurar este backup? O arquivo atual será substituído.")) return;
    try {
      const response = await fetch(
        "/api/tools/backups/" + encodeURIComponent(id) + "/restore",
        { method: "POST" }
      );
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      addNotice("Backup restaurado: " + (data.path || id) + ".");
      await refreshToolAudit();
    } catch (err) {
      addNotice("Não consegui restaurar: " + err.message, "error");
    }
  }

  let pendingTool = null;

  function showToolConfirm(message) {
    if (!el.toolConfirmDialog) return;
    pendingTool = message;
    if (el.toolConfirmTitle) el.toolConfirmTitle.textContent = message.title || "Confirmar ação";
    if (el.toolConfirmSummary) el.toolConfirmSummary.textContent = message.summary || "";
    if (el.toolConfirmPermissions) {
      el.toolConfirmPermissions.innerHTML = "";
      (message.permissions || []).forEach((perm) => {
        const tag = document.createElement("span");
        tag.className = "tool-perm";
        tag.textContent = perm;
        el.toolConfirmPermissions.appendChild(tag);
      });
    }
    if (el.toolConfirmSteps) {
      el.toolConfirmSteps.innerHTML = "";
      (message.steps || []).forEach((step) => {
        const box = document.createElement("div");
        box.className = "tool-step";
        const title = document.createElement("strong");
        title.textContent = "🔧 " + step.tool;
        const detail = document.createElement("span");
        detail.textContent = step.summary || "";
        box.append(title, detail);
        el.toolConfirmSteps.appendChild(box);
      });
    }
    if (el.toolConfirmPreviews) {
      el.toolConfirmPreviews.innerHTML = "";
      const previews = Array.isArray(message.previews) ? message.previews : [];
      previews.forEach((preview) => {
        const block = document.createElement("div");
        block.className = "tool-preview-block";
        const title = document.createElement("strong");
        title.textContent = preview.title || preview.tool || "Prévia";
        const summary = document.createElement("span");
        summary.textContent = preview.summary || "";
        block.append(title, summary);
        if (preview.diff) {
          const pre = document.createElement("pre");
          pre.className = "tool-diff";
          pre.textContent = preview.diff;
          block.appendChild(pre);
        }
        el.toolConfirmPreviews.appendChild(block);
      });
    }
    const diff = message.preview && message.preview.diff;
    if (el.toolConfirmDiff) {
      const hasBlocks =
        el.toolConfirmPreviews && el.toolConfirmPreviews.children.length > 0;
      el.toolConfirmDiff.hidden = !diff || hasBlocks;
      el.toolConfirmDiff.textContent = hasBlocks ? "" : diff || "";
    }
    if (el.toolConfirmExpiry) {
      const ttl = Number(message.expires_in) || 0;
      el.toolConfirmExpiry.textContent = ttl
        ? "Expira em " + ttl + "s. Fechar cancela a ação."
        : "Fechar cancela a ação.";
    }
    if (!el.toolConfirmDialog.open) el.toolConfirmDialog.showModal();
    if (el.toolConfirmDeny) el.toolConfirmDeny.focus();
  }

  function answerToolConfirm(allow) {
    const current = pendingTool;
    pendingTool = null;
    if (el.toolConfirmDialog && el.toolConfirmDialog.open) el.toolConfirmDialog.close();
    if (current && current.id) {
      send({ type: "tool_confirm", id: current.id, allow: Boolean(allow) });
    }
  }

  function renderRoutines(items) {
    if (!el.routinesList) return;
    el.routinesList.innerHTML = "";
    if (!items.length) {
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "Nenhuma rotina ainda. Crie uma acima ou peça no chat.";
      el.routinesList.appendChild(hint);
      return;
    }
    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "routine-row" + (item.enabled ? "" : " paused");
      row.dataset.id = item.id;
      const main = document.createElement("div");
      main.className = "routine-main";
      const title = document.createElement("strong");
      title.textContent = item.name || "Rotina";
      const when = document.createElement("span");
      const parts = [routineWhen(item)];
      const routineSteps = item.steps || [];
      const skillSteps = routineSteps.filter((step) => step && step.skill);
      if (skillSteps.length) {
        parts.push(
          "habilidade: " + skillSteps.map((step) => step.skill).join(", ")
        );
      } else if (routineSteps.length) {
        parts.push(routineSteps.length + " passo(s)");
      }
      if (item.last_run) {
        parts.push("último: " + formatAuditTime(item.last_run));
      }
      when.textContent = parts.filter(Boolean).join(" · ");
      main.append(title, when);
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.dataset.action = "toggle";
      toggle.textContent = item.enabled ? "Pausar" : "Ativar";
      const remove = document.createElement("button");
      remove.type = "button";
      remove.dataset.action = "delete";
      remove.className = "danger";
      remove.textContent = "Apagar";
      row.append(main, toggle, remove);
      el.routinesList.appendChild(row);
    });
  }

  async function createRoutine() {
    const text = el.routineText ? el.routineText.value.trim() : "";
    if (!text) {
      addNotice("Escreva a rotina primeiro.", "notice");
      return;
    }
    try {
      const response = await fetch("/api/routines", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      if (el.routineText) el.routineText.value = "";
      addNotice(data.reply || "Rotina criada.");
      await refreshConfig();
    } catch (err) {
      addNotice("Não consegui criar a rotina: " + err.message, "error");
    }
  }

  async function handleRoutineAction(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const row = button.closest(".routine-row");
    if (!row) return;
    const id = row.dataset.id;
    try {
      if (button.dataset.action === "delete") {
        if (!confirm("Apagar esta rotina?")) return;
        const response = await fetch("/api/routines/" + encodeURIComponent(id), {
          method: "DELETE",
        });
        if (!response.ok) throw new Error("HTTP " + response.status);
        addNotice("Rotina apagada.");
      } else {
        const enabled = row.classList.contains("paused");
        const response = await fetch(
          "/api/routines/" + encodeURIComponent(id) + "/toggle",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled }),
          }
        );
        if (!response.ok) throw new Error("HTTP " + response.status);
        addNotice(enabled ? "Rotina ativada." : "Rotina pausada.");
      }
      await refreshConfig();
    } catch (err) {
      addNotice("Não consegui atualizar a rotina: " + err.message, "error");
    }
  }

  let skillsCache = [];
  let routinesCache = [];
  let editingSkill = null;
  let runSkill = null;
  let versionsSkill = null;
  let pendingSkillProposal = null;

  function skillTriggerLabel(skill) {
    const trigger = (skill && skill.trigger) || {};
    if (trigger.type === "phrase") {
      const phrases = trigger.phrases || [];
      return "por frase: " + (phrases.join(", ") || "—");
    }
    if (trigger.type === "manual") return "manual";
    return trigger.type || "manual";
  }

  function renderSkills() {
    if (!el.skillsList) return;
    el.skillsList.innerHTML = "";
    if (!skillsCache.length) {
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent =
        "Nenhuma habilidade ainda. Crie uma acima ou peça à Miko no chat: " +
        "“quando eu disser ‘resumo do dia’, leia NOTA.txt e me resuma”.";
      el.skillsList.appendChild(hint);
      return;
    }
    skillsCache.forEach((skill) => {
      const card = document.createElement("div");
      card.className = "skill-card" + (skill.enabled ? "" : " paused");
      card.dataset.id = skill.id;
      const head = document.createElement("div");
      head.className = "skill-head";
      const name = document.createElement("strong");
      name.textContent = skill.name || skill.id;
      const badge = document.createElement("span");
      badge.className = "skill-badge";
      badge.textContent =
        "v" + (skill.version || 1) + " · " + (skill.enabled ? "ativa" : "pausada");
      head.append(name, badge);
      card.appendChild(head);
      if (skill.description) {
        const desc = document.createElement("p");
        desc.className = "skill-desc";
        desc.textContent = skill.description;
        card.appendChild(desc);
      }
      const meta = document.createElement("div");
      meta.className = "skill-meta";
      const parts = [
        skillTriggerLabel(skill),
        (skill.steps || []).length + " passo(s)",
        "perm: " + ((skill.permissions || []).join(", ") || "—"),
      ];
      if (skill.last_run) {
        parts.push(
          "último: " + formatAuditTime(skill.last_run) + " (" + (skill.last_status || "—") + ")"
        );
      }
      const scheduled = routinesCache.filter((routine) =>
        (routine.steps || []).some((step) => step && step.skill === skill.id)
      );
      if (scheduled.length) {
        parts.push("agendada: " + scheduled.map((routine) => routineWhen(routine)).join("; "));
      }
      meta.textContent = parts.join(" · ");
      if (skill.last_summary) meta.title = skill.last_summary;
      card.appendChild(meta);
      const actions = document.createElement("div");
      actions.className = "skill-actions";
      [
        ["run", "Executar", "primary"],
        ["test", "Testar", ""],
        ["edit", "Editar", ""],
        ["versions", "Versões", ""],
        ["toggle", skill.enabled ? "Pausar" : "Ativar", ""],
        ["duplicate", "Duplicar", ""],
        ["delete", "Apagar", "danger"],
      ].forEach(([action, label, cls]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.action = action;
        button.textContent = label;
        if (cls) button.className = cls;
        actions.appendChild(button);
      });
      card.appendChild(actions);
      el.skillsList.appendChild(card);
    });
  }

  async function refreshSkills() {
    if (!el.skillsList) return;
    try {
      const response = await fetch("/api/skills");
      if (!response.ok) return;
      const data = await response.json();
      skillsCache = data.items || [];
      renderSkills();
    } catch (_) {
      /* habilidades são opcionais na tela */
    }
  }

  function parseJsonField(value, fallback) {
    const text = (value || "").trim();
    if (!text) return fallback;
    try {
      return JSON.parse(text);
    } catch (err) {
      throw new Error("JSON inválido: " + err.message);
    }
  }

  function syncSkillTriggerFields() {
    if (!el.skillPhrasesWrap) return;
    el.skillPhrasesWrap.hidden = (el.skillTriggerType?.value || "manual") !== "phrase";
  }

  function openSkillEditor(skill) {
    editingSkill = skill || null;
    if (el.skillEditorTitle) {
      el.skillEditorTitle.textContent = skill ? "Editar habilidade" : "Nova habilidade";
    }
    if (el.skillName) el.skillName.value = skill?.name || "";
    if (el.skillDescription) el.skillDescription.value = skill?.description || "";
    if (el.skillTriggerType) el.skillTriggerType.value = skill?.trigger?.type || "manual";
    if (el.skillPhrases) {
      el.skillPhrases.value = ((skill?.trigger?.phrases) || []).join(", ");
    }
    if (el.skillInputs) el.skillInputs.value = JSON.stringify(skill?.inputs || [], null, 2);
    if (el.skillSteps) {
      el.skillSteps.value = JSON.stringify(
        skill?.steps || [{ id: "hora", tool: "time_now", args: {} }],
        null,
        2
      );
    }
    if (el.skillOutput) el.skillOutput.value = skill?.output || "";
    if (el.skillConfirm) el.skillConfirm.value = skill?.confirm || "on_risk";
    syncSkillTriggerFields();
    if (el.skillEditorResult) {
      el.skillEditorResult.hidden = true;
      el.skillEditorResult.textContent = "";
    }
    if (el.skillEditorHint) el.skillEditorHint.textContent = "";
    if (el.skillEditorDialog && !el.skillEditorDialog.open) {
      el.skillEditorDialog.showModal();
    }
  }

  function skillDefinitionFromForm() {
    const inputs = parseJsonField(el.skillInputs?.value, []);
    const steps = parseJsonField(el.skillSteps?.value, []);
    if (!Array.isArray(inputs) || !Array.isArray(steps)) {
      throw new Error("Entradas e passos precisam ser listas JSON.");
    }
    const type = el.skillTriggerType?.value || "manual";
    const phrases =
      type === "phrase"
        ? (el.skillPhrases?.value || "")
            .split(",")
            .map((item) => item.trim())
            .filter(Boolean)
        : [];
    const definition = {
      name: (el.skillName?.value || "").trim(),
      description: (el.skillDescription?.value || "").trim(),
      trigger: { type, phrases },
      inputs,
      steps,
      output: (el.skillOutput?.value || "").trim(),
      confirm: el.skillConfirm?.value || "on_risk",
      enabled: editingSkill ? Boolean(editingSkill.enabled) : true,
    };
    if (editingSkill) definition.id = editingSkill.id;
    return definition;
  }

  function formatSkillPlan(plan) {
    if (!plan) return "Sem plano.";
    const lines = [];
    if (plan.errors && plan.errors.length) {
      lines.push("Erros: " + plan.errors.join("; "));
    }
    if (plan.warnings && plan.warnings.length) {
      lines.push("Avisos: " + plan.warnings.join("; "));
    }
    lines.push("Permissões: " + ((plan.permissions || []).join(", ") || "nenhuma"));
    lines.push(
      "Confirmação: " +
        (plan.needs_confirmation ? "vai pedir confirmação" : "não precisa")
    );
    (plan.steps || []).forEach((step) => {
      lines.push(
        "- " +
          step.id +
          " (" +
          step.tool +
          "): " +
          (step.summary || "") +
          (step.requires_confirmation ? " [confirmação]" : "")
      );
    });
    (plan.previews || []).forEach((preview) => {
      lines.push("");
      lines.push(
        (preview.title || preview.tool || "Prévia") + ": " + (preview.summary || "")
      );
      if (preview.diff) lines.push(preview.diff);
    });
    return lines.join("\n");
  }

  async function validateSkillForm() {
    try {
      const definition = skillDefinitionFromForm();
      const response = await fetch("/api/skills/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ definition, inputs: {} }),
      });
      const data = await response.json().catch(() => ({}));
      let text = "";
      if (data.plan) {
        text = formatSkillPlan(data.plan);
      } else {
        const parts = [];
        if (data.errors && data.errors.length) parts.push("Erros:\n- " + data.errors.join("\n- "));
        if (data.warnings && data.warnings.length) {
          parts.push("Avisos:\n- " + data.warnings.join("\n- "));
        }
        text = parts.join("\n\n") || "Habilidade válida.";
      }
      if (el.skillEditorResult) {
        el.skillEditorResult.hidden = false;
        el.skillEditorResult.textContent = text;
      }
      if (el.skillEditorHint) {
        el.skillEditorHint.textContent = data.ok
          ? "Habilidade válida."
          : "Corrija os erros antes de salvar.";
      }
      return data;
    } catch (err) {
      if (el.skillEditorResult) {
        el.skillEditorResult.hidden = false;
        el.skillEditorResult.textContent = err.message;
      }
      addNotice(err.message, "error");
      return null;
    }
  }

  async function saveSkillForm() {
    try {
      const definition = skillDefinitionFromForm();
      const editing = Boolean(editingSkill);
      const url = editing
        ? "/api/skills/" + encodeURIComponent(editingSkill.id)
        : "/api/skills";
      const response = await fetch(url, {
        method: editing ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ definition }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const errors = (data.errors || []).join("\n");
        if (el.skillEditorResult) {
          el.skillEditorResult.hidden = false;
          el.skillEditorResult.textContent =
            "Erros:\n- " + (errors || data.detail || "HTTP " + response.status);
        }
        addNotice("Não consegui salvar a habilidade.", "error");
        return;
      }
      if (el.skillEditorDialog && el.skillEditorDialog.open) {
        el.skillEditorDialog.close();
      }
      addNotice(
        "Habilidade salva: " +
          (data.item?.name || definition.name) +
          (data.warnings && data.warnings.length
            ? " (" + data.warnings.join("; ") + ")"
            : "")
      );
      await refreshSkills();
      await refreshConfig();
    } catch (err) {
      addNotice("Não consegui salvar: " + err.message, "error");
    }
  }

  function renderSkillInputs(skill) {
    if (!el.skillRunInputs) return;
    el.skillRunInputs.innerHTML = "";
    const inputs = skill.inputs || [];
    if (!inputs.length) {
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "Essa habilidade não precisa de entradas.";
      el.skillRunInputs.appendChild(hint);
      return;
    }
    inputs.forEach((input) => {
      const label = document.createElement("label");
      const text = (input.label || input.name) + (input.required ? " *" : "");
      if (input.type === "boolean") {
        const control = document.createElement("input");
        control.type = "checkbox";
        control.checked = Boolean(input.default);
        control.dataset.input = input.name;
        control.dataset.type = "boolean";
        label.append(control, document.createTextNode(" " + text));
      } else if (input.type === "choice") {
        label.textContent = text;
        const control = document.createElement("select");
        control.dataset.input = input.name;
        control.dataset.type = "choice";
        (input.options || []).forEach((option) => {
          const node = document.createElement("option");
          node.value = option;
          node.textContent = option;
          if (input.default === option) node.selected = true;
          control.appendChild(node);
        });
        label.appendChild(control);
      } else {
        label.textContent = text;
        const control = document.createElement("input");
        control.type = input.type === "integer" || input.type === "number" ? "number" : "text";
        if (input.type === "integer") control.step = "1";
        if (input.type === "number") control.step = "any";
        control.dataset.input = input.name;
        control.dataset.type = input.type || "string";
        if (input.default !== undefined && input.default !== null) {
          control.value = String(input.default);
        }
        label.appendChild(control);
      }
      el.skillRunInputs.appendChild(label);
    });
  }

  function collectSkillInputs() {
    const values = {};
    document.querySelectorAll("#skillRunInputs [data-input]").forEach((control) => {
      const name = control.dataset.input;
      const type = control.dataset.type || "string";
      if (type === "boolean") {
        values[name] = Boolean(control.checked);
      } else if (control.value === "") {
        /* não envia campo vazio */
      } else if (type === "integer" || type === "number") {
        const number = Number(control.value);
        values[name] = Number.isNaN(number) ? control.value : number;
      } else {
        values[name] = control.value;
      }
    });
    return values;
  }

  function openSkillRun(skill, autoTest) {
    runSkill = skill;
    if (el.skillRunTitle) {
      el.skillRunTitle.textContent = (autoTest ? "Testar: " : "Executar: ") + skill.name;
    }
    if (el.skillRunDesc) {
      el.skillRunDesc.textContent =
        skill.description ||
        "Preencha as entradas. Testar valida sem executar; Executar envia para a Miko.";
    }
    renderSkillInputs(skill);
    if (el.skillRunResult) {
      el.skillRunResult.hidden = true;
      el.skillRunResult.textContent = "";
    }
    if (el.skillRunDialog && !el.skillRunDialog.open) {
      el.skillRunDialog.showModal();
    }
    if (autoTest) dryRunSkill();
  }

  async function dryRunSkill() {
    if (!runSkill) return;
    try {
      const inputs = collectSkillInputs();
      const response = await fetch(
        "/api/skills/" + encodeURIComponent(runSkill.id) + "/dry-run",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ inputs }),
        }
      );
      const data = await response.json().catch(() => ({}));
      if (el.skillRunResult) {
        el.skillRunResult.hidden = false;
        el.skillRunResult.textContent =
          response.ok && data.plan
            ? formatSkillPlan(data.plan)
            : data.detail || "Não consegui testar (HTTP " + response.status + ").";
      }
    } catch (err) {
      addNotice("Não consegui testar: " + err.message, "error");
    }
  }

  function executeSkill() {
    if (!runSkill) return;
    const inputs = collectSkillInputs();
    const skill = runSkill;
    if (el.skillRunDialog && el.skillRunDialog.open) el.skillRunDialog.close();
    const summary = Object.keys(inputs).length
      ? " " + JSON.stringify(inputs).slice(0, 160)
      : "";
    addMessage("user", "▶ Habilidade: " + skill.name + summary);
    if (!send({ type: "skill_run", id: skill.id, inputs })) {
      addNotice("Sem conexão com o servidor.", "error");
    }
  }

  async function openSkillVersions(skill) {
    versionsSkill = skill;
    if (el.skillVersionsTitle) el.skillVersionsTitle.textContent = "Versões: " + skill.name;
    if (el.skillVersionsList) {
      el.skillVersionsList.innerHTML = "";
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "Carregando versões…";
      el.skillVersionsList.appendChild(hint);
    }
    if (el.skillVersionsDialog && !el.skillVersionsDialog.open) {
      el.skillVersionsDialog.showModal();
    }
    try {
      const response = await fetch(
        "/api/skills/" + encodeURIComponent(skill.id) + "/versions"
      );
      const data = await response.json().catch(() => ({}));
      if (!el.skillVersionsList) return;
      el.skillVersionsList.innerHTML = "";
      (data.items || []).forEach((item) => {
        const row = document.createElement("div");
        row.className = "audit-row";
        const main = document.createElement("div");
        main.className = "routine-main";
        const title = document.createElement("strong");
        title.textContent = "v" + item.version;
        const desc = document.createElement("span");
        desc.textContent =
          formatAuditTime(item.updated_at) +
          " · " +
          (item.name || "") +
          " · " +
          (item.steps || 0) +
          " passo(s)";
        main.append(title, desc);
        const restore = document.createElement("button");
        restore.type = "button";
        restore.dataset.action = "restore-version";
        restore.dataset.version = item.version;
        restore.textContent = "Restaurar";
        row.append(main, restore);
        el.skillVersionsList.appendChild(row);
      });
      if (!(data.items || []).length) {
        const empty = document.createElement("p");
        empty.className = "hint";
        empty.textContent = "Sem versões registradas.";
        el.skillVersionsList.appendChild(empty);
      }
    } catch (err) {
      addNotice("Não consegui carregar versões: " + err.message, "error");
    }
  }

  async function handleSkillVersionAction(event) {
    const button = event.target.closest('button[data-action="restore-version"]');
    if (!button || !versionsSkill) return;
    const version = button.dataset.version;
    if (!confirm("Restaurar a versão " + version + "? Isso cria uma nova versão.")) return;
    try {
      const response = await fetch(
        "/api/skills/" +
          encodeURIComponent(versionsSkill.id) +
          "/versions/" +
          encodeURIComponent(version) +
          "/restore",
        { method: "POST" }
      );
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      addNotice("Versão " + version + " restaurada.");
      if (el.skillVersionsDialog && el.skillVersionsDialog.open) {
        el.skillVersionsDialog.close();
      }
      await refreshSkills();
    } catch (err) {
      addNotice("Não consegui restaurar: " + err.message, "error");
    }
  }

  async function handleSkillAction(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const card = button.closest(".skill-card");
    if (!card) return;
    const skill = skillsCache.find((item) => item.id === card.dataset.id);
    if (!skill) return;
    const action = button.dataset.action;
    if (action === "run" || action === "test") {
      openSkillRun(skill, action === "test");
      return;
    }
    if (action === "edit") {
      openSkillEditor(skill);
      return;
    }
    if (action === "versions") {
      openSkillVersions(skill);
      return;
    }
    try {
      if (action === "toggle") {
        const response = await fetch(
          "/api/skills/" + encodeURIComponent(skill.id) + "/toggle",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled: !skill.enabled }),
          }
        );
        if (!response.ok) throw new Error("HTTP " + response.status);
        addNotice(skill.enabled ? "Habilidade pausada." : "Habilidade ativada.");
      } else if (action === "duplicate") {
        const response = await fetch(
          "/api/skills/" + encodeURIComponent(skill.id) + "/duplicate",
          { method: "POST" }
        );
        if (!response.ok) throw new Error("HTTP " + response.status);
        addNotice("Habilidade duplicada (pausada).");
      } else if (action === "delete") {
        if (!confirm("Apagar a habilidade “" + skill.name + "”?")) return;
        const response = await fetch(
          "/api/skills/" + encodeURIComponent(skill.id),
          { method: "DELETE" }
        );
        if (!response.ok) throw new Error("HTTP " + response.status);
        addNotice("Habilidade apagada.");
      }
      await refreshSkills();
      await refreshConfig();
    } catch (err) {
      addNotice("Não consegui atualizar a habilidade: " + err.message, "error");
    }
  }

  function showSkillProposal(message) {
    if (!el.skillProposalDialog) return;
    pendingSkillProposal = message;
    const skill = message.skill || {};
    if (el.skillProposalSummary) {
      const trigger =
        skill.trigger && skill.trigger.type === "phrase"
          ? "por frase: " + (skill.trigger.phrases || []).join(", ")
          : "manual";
      const steps = (skill.steps || []).map((step) => step.id + " (" + step.tool + ")");
      el.skillProposalSummary.textContent =
        (skill.name || "Habilidade") +
        " · " +
        trigger +
        " · passos: " +
        steps.join(", ");
    }
    if (el.skillProposalPreview) {
      el.skillProposalPreview.textContent = JSON.stringify(
        { skill: message.skill, dry_run: message.dry_run },
        null,
        2
      );
    }
    if (!el.skillProposalDialog.open) el.skillProposalDialog.showModal();
    if (el.skillProposalDeny) el.skillProposalDeny.focus();
  }

  function answerSkillProposal(allow) {
    const current = pendingSkillProposal;
    pendingSkillProposal = null;
    if (el.skillProposalDialog && el.skillProposalDialog.open) {
      el.skillProposalDialog.close();
    }
    if (current && current.id) {
      send({ type: "skill_proposal", id: current.id, allow: Boolean(allow) });
    }
  }

  let notesCache = [];
  let digestsCache = [];
  const NOTE_LABELS = {
    memory: "Memória",
    joke: "Piada interna",
    sensitive: "Assunto sensível",
    promise: "Promessa",
    open_loop: "Assunto em aberto",
  };

  function renderNotes() {
    if (!el.notesList) return;
    el.notesList.innerHTML = "";
    if (!notesCache.length && !digestsCache.length) {
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "Nenhuma memória de relacionamento ainda.";
      el.notesList.appendChild(hint);
      return;
    }
    notesCache.forEach((item) => {
      const row = document.createElement("div");
      row.className = "audit-row";
      row.dataset.id = String(item.id);
      const main = document.createElement("div");
      main.className = "routine-main";
      const title = document.createElement("strong");
      title.textContent = NOTE_LABELS[item.kind] || item.kind;
      const content = document.createElement("span");
      content.textContent = item.content;
      main.append(title, content);
      const edit = document.createElement("button");
      edit.type = "button";
      edit.dataset.action = "edit";
      edit.textContent = "Editar";
      const remove = document.createElement("button");
      remove.type = "button";
      remove.dataset.action = "delete";
      remove.className = "danger";
      remove.textContent = "Esquecer";
      row.append(main, edit, remove);
      el.notesList.appendChild(row);
    });
    if (digestsCache.length) {
      const title = document.createElement("p");
      title.className = "hint";
      title.textContent = "Resumos recentes da convivência:";
      el.notesList.appendChild(title);
      digestsCache.forEach((text) => {
        const line = document.createElement("p");
        line.className = "hint";
        line.textContent = "• " + text;
        el.notesList.appendChild(line);
      });
    }
  }

  async function refreshNotes() {
    if (!el.notesList) return;
    try {
      const response = await fetch("/api/memory/notes");
      if (!response.ok) return;
      const data = await response.json();
      notesCache = data.items || [];
      digestsCache = data.digests || [];
      renderNotes();
    } catch (_) {
      /* memórias de relacionamento são opcionais na tela */
    }
  }

  async function refreshSummary() {
    if (!el.summaryText) return;
    try {
      const response = await fetch(
        "/api/memory/summary?session=" + encodeURIComponent(session)
      );
      if (!response.ok) return;
      const data = await response.json();
      if (el.rollingSummaryEnabled) {
        el.rollingSummaryEnabled.checked = Boolean(data.enabled);
      }
      const summary = data.summary;
      if (summary && summary.content) {
        const covered = summary.turns_covered || 0;
        const when = summary.updated_at ? " · " + formatAuditTime(summary.updated_at) : "";
        el.summaryText.textContent =
          "Resumo rolante (" + covered + " fala(s) antigas" + when + "):\n" + summary.content;
      } else {
        el.summaryText.textContent =
          "Sem resumo ainda — ele é criado quando a conversa passa da janela recente.";
      }
    } catch (_) {
      /* resumo é opcional na tela */
    }
  }

  async function toggleRollingSummary() {
    const enabled = Boolean(el.rollingSummaryEnabled && el.rollingSummaryEnabled.checked);
    try {
      const response = await fetch("/api/memory/rolling", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      addNotice(data.enabled ? "Resumo rolante ativado." : "Resumo rolante desativado.");
      await refreshSummary();
    } catch (err) {
      if (el.rollingSummaryEnabled) el.rollingSummaryEnabled.checked = !enabled;
      addNotice("Não consegui salvar o resumo rolante: " + err.message, "error");
    }
  }

  async function clearSummary() {
    if (!confirm("Limpar o resumo rolante desta conversa? O histórico completo continua guardado.")) {
      return;
    }
    try {
      const response = await fetch(
        "/api/memory/summary?session=" + encodeURIComponent(session),
        { method: "DELETE" }
      );
      if (!response.ok) throw new Error("HTTP " + response.status);
      addNotice("Resumo desta conversa limpo.");
      await refreshSummary();
    } catch (err) {
      addNotice("Não consegui limpar o resumo: " + err.message, "error");
    }
  }

  async function addNote() {
    const content = el.noteText ? el.noteText.value.trim() : "";
    if (!content) {
      addNotice("Escreva o que guardar primeiro.", "notice");
      return;
    }
    try {
      const response = await fetch("/api/memory/notes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          kind: (el.noteKind && el.noteKind.value) || "memory",
          content,
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      if (el.noteText) el.noteText.value = "";
      notesCache = data.items || notesCache;
      renderNotes();
      await refreshConfig();
      addNotice("Memória guardada.");
    } catch (err) {
      addNotice("Não consegui guardar: " + err.message, "error");
    }
  }

  async function handleNoteAction(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const row = button.closest(".audit-row");
    if (!row) return;
    const id = row.dataset.id;
    const item = notesCache.find((entry) => String(entry.id) === String(id));
    if (!item) return;
    try {
      if (button.dataset.action === "edit") {
        const content = prompt("Editar memória:", item.content);
        if (content === null) return;
        const response = await fetch("/api/memory/notes/" + encodeURIComponent(id), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ content }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
        notesCache = data.items || notesCache;
        renderNotes();
        addNotice("Memória atualizada.");
      } else {
        if (!confirm("Esquecer esta memória?")) return;
        const response = await fetch("/api/memory/notes/" + encodeURIComponent(id), {
          method: "DELETE",
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
        notesCache = data.items || notesCache;
        renderNotes();
        await refreshConfig();
        addNotice("Memória esquecida.");
      }
    } catch (err) {
      addNotice("Não consegui atualizar a memória: " + err.message, "error");
    }
  }

  async function saveProactive() {
    try {
      const response = await fetch("/api/proactive", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: Boolean(el.proactiveEnabled && el.proactiveEnabled.checked),
          level: (el.proactiveLevel && el.proactiveLevel.value) || "leve",
          quiet_start: (el.proactiveQuietStart && el.proactiveQuietStart.value) || "22:00",
          quiet_end: (el.proactiveQuietEnd && el.proactiveQuietEnd.value) || "08:00",
          max_per_day: Number(el.proactiveMax && el.proactiveMax.value) || 2,
          open_loop_followup: Boolean(el.proactiveFollowup && el.proactiveFollowup.checked),
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      if (config) config.proactive = data.proactive;
      fillSettings();
      addNotice(
        data.proactive && data.proactive.enabled
          ? "Proatividade ativada."
          : "Proatividade desativada."
      );
    } catch (err) {
      addNotice("Não consegui salvar a proatividade: " + err.message, "error");
    }
  }

  const MUSIC_SENSITIVITY = { baixa: 0.75, media: 1.0, alta: 1.35 };

  function musicSystemSupported() {
    return Boolean(
      window.MikoMusic &&
        typeof window.MikoMusic.systemSupported === "function" &&
        window.MikoMusic.systemSupported()
    );
  }

  function musicDefaultSource() {
    const mobile = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "");
    return !mobile && musicSystemSupported() ? "system" : "mic";
  }

  function musicSourceValue() {
    let value =
      (el.musicSource && el.musicSource.value) ||
      localStorage.getItem("miko.musicSource") ||
      musicDefaultSource();
    if (value !== "system") value = "mic";
    if (value === "system" && !musicSystemSupported()) value = "mic";
    return value;
  }

  function updateMusicSourceHint() {
    if (!el.musicSourceHint) return;
    const source = musicSourceValue();
    el.musicSourceHint.textContent =
      source === "system"
        ? "Ao ativar, escolha uma aba/tela e marque “Compartilhar áudio” no seletor do navegador (Chrome/Edge desktop)."
        : "Coloque o aparelho perto da caixa de som; para música tocada no próprio PC prefira “Áudio do PC”.";
  }

  function musicSensitivityValue() {
    const level =
      (el.musicSensitivity && el.musicSensitivity.value) ||
      localStorage.getItem("miko.musicSensitivity") ||
      "media";
    return MUSIC_SENSITIVITY[level] || 1.0;
  }

  function musicSourceLabel(kind) {
    return (kind || musicSourceValue()) === "system" ? "Áudio do PC" : "Microfone";
  }

  function musicReasonLabel(reason) {
    switch (reason) {
      case "low_energy":
        return "sinal baixo";
      case "no_bpm":
        return "sem pulso confiável";
      case "low_confidence":
        return "confiança baixa";
      case "irregular_beat":
        return "batida irregular";
      case "intermittent_sound":
        return "som com pausas (fala?)";
      case "confirming":
        return "confirmando (~2 s)";
      case "ok":
        return "ok";
      case "stopped":
        return "parado";
      default:
        return reason || "aguardando";
    }
  }

  function updateMusicDiagnostics() {
    const diag =
      musicMode && typeof musicMode.getDiagnostics === "function"
        ? musicMode.getDiagnostics()
        : null;
    if (el.musicDiag) el.musicDiag.hidden = !musicOn;
    if (el.musicProbeResult) {
      el.musicProbeResult.hidden = !musicProbeResult;
      el.musicProbeResult.textContent = musicProbeResult;
    }
    if (el.btnMusicResume) {
      const needsResume =
        musicOn &&
        (musicRuntimeStatus === "suspended" || musicRuntimeStatus === "stalled");
      el.btnMusicResume.hidden = !needsResume;
      el.btnMusicResume.disabled = Boolean(musicProbeBusy);
    }
    if (el.btnMusicProbe) {
      el.btnMusicProbe.disabled = !musicOn || musicProbeBusy;
      el.btnMusicProbe.textContent = musicProbeBusy
        ? "Testando 5 s…"
        : "Testar captura por 5 s";
    }
    if (el.btnMusicFile) {
      el.btnMusicFile.disabled = musicProbeBusy || musicFileBusy || musicOn;
      el.btnMusicFile.title = musicOn
        ? "Desative o modo música para testar com arquivo"
        : "Escolhe um arquivo local e roda o detector sem gravar nem enviar para a nuvem";
      el.btnMusicFile.textContent = musicFileBusy
        ? "Analisando arquivo…"
        : "Testar com arquivo…";
    }
    if (el.musicIndicator) {
      const show = musicOn || Boolean(musicState.active);
      el.musicIndicator.hidden = !show;
      if (show) {
        const icon =
          (diag ? diag.source : musicSourceValue()) === "system" ? "🎧" : "🎙";
        if (
          musicOn &&
          (musicRuntimeStatus === "error" ||
            musicRuntimeStatus === "suspended" ||
            musicRuntimeStatus === "stalled")
        ) {
          el.musicIndicator.textContent = icon + " ⚠ captura";
        } else if (
          musicOn &&
          (musicRuntimeStatus === "paused" ||
            musicPaused ||
            musicRuntimeStatus === "hidden")
        ) {
          el.musicIndicator.textContent = icon + " pausado";
        } else if (musicState.active) {
          const confidence = Math.round((musicState.confidence || 0) * 100);
          el.musicIndicator.textContent =
            icon +
            " " +
            Math.round(musicState.bpm || 0) +
            " BPM · " +
            confidence +
            "%";
        } else if (musicOn) {
          el.musicIndicator.textContent = icon + " ouvindo…";
        }
      }
    }
    if (!musicOn) {
      musicDiagRate = { frames: 0, time: 0, rate: 0 };
      return;
    }
    if (diag) {
      const now = performance.now();
      if (musicDiagRate.time && now - musicDiagRate.time >= 350) {
        const dt = (now - musicDiagRate.time) / 1000;
        const delta = Math.max(0, diag.frames - musicDiagRate.frames);
        musicDiagRate = {
          frames: diag.frames,
          time: now,
          rate: delta / Math.max(0.001, dt),
        };
      } else if (!musicDiagRate.time || diag.frames < musicDiagRate.frames) {
        musicDiagRate = { frames: diag.frames, time: now, rate: 0 };
      }
    }
    const frameRateText = musicDiagRate.rate.toFixed(1);
    if (el.musicDiagCapture) {
      const sourceLabel = musicSourceLabel(diag ? diag.source : musicSourceValue());
      let text = sourceLabel;
      if (diag) {
        text += " · contexto " + diag.contextState;
        if (diag.audioMuted) text += " · faixa muda";
        else if (diag.enabled && !diag.audioLive) text += " · sem faixa de áudio";
        text += diag.usingWorklet ? " · AudioWorklet" : " · ScriptProcessor";
      }
      el.musicDiagCapture.textContent = text;
    }
    if (el.musicDiagFrames) {
      if (!diag) {
        el.musicDiagFrames.textContent = "—";
      } else if (diag.frames === 0) {
        el.musicDiagFrames.textContent = "nenhum bloco ainda · 0.0/s";
      } else {
        const age = ((diag.lastFrameAgeMs || 0) / 1000).toFixed(1);
        el.musicDiagFrames.textContent =
          diag.frames + " blocos · " + frameRateText + "/s · último há " + age + " s";
      }
    }
    if (el.musicDiagRms) {
      el.musicDiagRms.textContent =
        diag && diag.frames > 0 ? diag.rms.toFixed(4) : "—";
    }
    const debug =
      musicState.debug && typeof musicState.debug === "object"
        ? musicState.debug
        : null;
    if (el.musicDiagDetector) {
      if (!debug || typeof debug.raw_bpm !== "number") {
        el.musicDiagDetector.textContent = "aguardando áudio…";
      } else {
        const rawBpm = Number(debug.raw_bpm) || 0;
        const confidence = Number(debug.confidence) || 0;
        const alignment = Number(debug.alignment) || 0;
        const statusText = musicState.active ? "ativo" : "inativo";
        const bpmPart = musicState.active
          ? Math.round(musicState.bpm || 0) + " BPM (bruto " + rawBpm.toFixed(1) + ")"
          : "bruto " + rawBpm.toFixed(1) + " BPM";
        el.musicDiagDetector.textContent =
          bpmPart +
          " · conf " +
          confidence.toFixed(2) +
          " · alinh " +
          alignment.toFixed(2) +
          " · " +
          statusText;
      }
    }
    if (el.musicDiagReason) {
      let reasonText = "";
      if (debug && typeof debug.raw_bpm === "number") {
        const gates = debug.gates || {};
        if (musicState.active) {
          reasonText =
            "Detector ativo" +
            (debug.reason && debug.reason !== "ok"
              ? " (" + musicReasonLabel(debug.reason) + ")"
              : "") +
            " · " +
            (musicState.mood === "relaxed" ? "humor relaxado" : "humor alegre");
        } else {
          reasonText =
            "Motivo: " +
            musicReasonLabel(debug.reason) +
            " · RMS " +
            Number(debug.rms || 0).toFixed(4) +
            (gates.energy !== undefined
              ? " (mín " + Number(gates.energy).toFixed(4) + ")"
              : "") +
            " · conf " +
            Number(debug.confidence || 0).toFixed(2) +
            (gates.confidence !== undefined
              ? " (mín " + Number(gates.confidence).toFixed(2) + ")"
              : "") +
            " · alinh " +
            Number(debug.alignment || 0).toFixed(2) +
            (gates.alignment !== undefined
              ? " (mín " + Number(gates.alignment).toFixed(2) + ")"
              : "");
        }
      } else if (diag && diag.frames > 0) {
        reasonText = "Blocos chegando; aguardando resposta do servidor local…";
      } else if (diag) {
        reasonText = "Aguardando blocos de áudio da fonte selecionada.";
      }
      el.musicDiagReason.textContent = reasonText;
      el.musicDiagReason.hidden = !reasonText;
    }
  }

  function updateMusicUi() {
    updatePetStatus();
    if (el.musicStatus) {
      const sourceKind =
        musicMode && musicMode.isEnabled && musicMode.isEnabled()
          ? musicMode.source()
          : musicSourceValue();
      const sourceLabel = musicSourceLabel(sourceKind);
      let text = "Desligado";
      if (musicOn) {
        if (musicRuntimeStatus === "error") {
          text =
            "Erro: " + (musicStatusDetail || "não consegui acessar a fonte de áudio");
        } else if (musicRuntimeStatus === "hidden") {
          text = "Pausado (aba oculta)";
        } else if (musicRuntimeStatus === "suspended") {
          text = "Captura pausada pelo navegador — clique em “Retomar captura”";
        } else if (musicRuntimeStatus === "stalled") {
          text =
            "Sem blocos de áudio — verifique “Compartilhar áudio” e tente “Retomar captura”";
        } else if (musicRuntimeStatus === "muted") {
          text =
            "Fonte de áudio muda — " +
            (musicStatusDetail || "confira o compartilhamento");
        } else if (musicRuntimeStatus === "paused" || musicPaused) {
          text = "Pausado enquanto a Miko fala/escuta";
        } else if (musicState.active) {
          const moodLabel = musicState.mood === "relaxed" ? "relaxada" : "alegre";
          const confidence = Math.round((musicState.confidence || 0) * 100);
          text =
            "Música detectada (" +
            sourceLabel +
            ") · " +
            Math.round(musicState.bpm || 0) +
            " BPM · " +
            moodLabel +
            " · confiança " +
            confidence +
            "%";
        } else if (musicRuntimeStatus === "listening") {
          text = "Ouvindo (" + sourceLabel + ")…";
        } else {
          text =
            sourceLabel === "Áudio do PC"
              ? "Aguardando compartilhamento de áudio…"
              : "Ativando microfone…";
        }
      }
      el.musicStatus.textContent = text;
    }
    updateMusicDiagnostics();
  }

  // ------------------------------------------------------- desktop pet (PiP)

  function pipSupported() {
    return Boolean(
      window.isSecureContext &&
        window.documentPictureInPicture &&
        typeof window.documentPictureInPicture.requestWindow === "function"
    );
  }

  function setupPetButton() {
    const supported = pipSupported();
    if (el.btnPet) el.btnPet.hidden = !supported;
    if (el.avatarPet) el.avatarPet.hidden = !supported;
    updatePetStatus();
  }

  function updatePetStatus() {
    if (!petStatusEl) return;
    const base = (el.state && el.state.textContent) || "Miko";
    let text = "Miko · " + base;
    if (musicState.active) {
      text += " · 🎵 " + Math.round(musicState.bpm || 0) + " BPM";
    }
    petStatusEl.textContent = text;
  }

  function focusPet() {
    if (!petWindow) return;
    try {
      petWindow.focus();
    } catch (_) {
      /* janela PiP pode recusar foco */
    }
  }

  function onPetPipClosed() {
    if (!petWindow) return;
    const pip = petWindow;
    petWindow = null;
    petStageEl = null;
    petStatusEl = null;
    const canvas = petCanvasEl;
    petCanvasEl = null;
    if (canvas && el.stage) {
      if (el.btnAvatarToggle && el.btnAvatarToggle.parentElement === el.stage) {
        el.stage.insertBefore(canvas, el.btnAvatarToggle);
      } else {
        el.stage.insertBefore(canvas, el.stage.firstChild);
      }
      if (petCanvasStyle) canvas.setAttribute("style", petCanvasStyle);
      else canvas.removeAttribute("style");
    }
    petCanvasStyle = "";
    if (el.stage) el.stage.classList.remove("pet-detached");
    if (el.petDetached) el.petDetached.hidden = true;
    document.body.classList.remove("pet-pip-open");
    if (el.btnPet) {
      el.btnPet.classList.remove("active");
      el.btnPet.title = "Abrir pet flutuante (Picture-in-Picture)";
    }
    if (el.avatarPet) el.avatarPet.textContent = "Abrir pet flutuante (PiP)";
    if (avatar && avatar.refreshSize) {
      requestAnimationFrame(() => {
        try {
          avatar.refreshSize();
        } catch (_) {
          /* avatar já destruído */
        }
      });
    }
    updatePetStatus();
    if (pip) {
      try {
        pip.close();
      } catch (_) {
        /* já fechado */
      }
    }
  }

  function closePetPip() {
    if (!petWindow) return;
    const pip = petWindow;
    try {
      pip.close();
    } catch (_) {
      /* janela já fechada */
    }
    if (petWindow === pip) onPetPipClosed();
  }

  async function openPetPip() {
    if (petWindow) {
      focusPet();
      return;
    }
    if (!pipSupported()) {
      addNotice(
        "Picture-in-Picture de documentos não é suportado neste navegador. Use Chrome ou Edge no desktop.",
        "error"
      );
      return;
    }
    let pip;
    try {
      pip = await window.documentPictureInPicture.requestWindow({
        width: 340,
        height: 420,
      });
    } catch (err) {
      addNotice(
        "Não consegui abrir o pet flutuante: " + (err.message || err),
        "error"
      );
      return;
    }
    petWindow = pip;
    pip.addEventListener("pagehide", onPetPipClosed);
    try {
      pip.document.title = "Miko 🐾";
      pip.document.documentElement.lang = "pt-BR";
      const meta = pip.document.createElement("meta");
      meta.name = "viewport";
      meta.content = "width=device-width, initial-scale=1";
      pip.document.head.appendChild(meta);
      const link = pip.document.createElement("link");
      link.rel = "stylesheet";
      link.href = "/static/style.css";
      const styleReady = new Promise((resolve) => {
        let done = false;
        const finish = () => {
          if (done) return;
          done = true;
          resolve();
        };
        link.onload = finish;
        link.onerror = finish;
        setTimeout(finish, 700);
      });
      pip.document.head.appendChild(link);
      pip.document.body.className = "pet-pip-body";
      const stage = pip.document.createElement("div");
      stage.className = "pet-pip-stage";
      stage.id = "petStage";
      const status = pip.document.createElement("div");
      status.className = "pet-pip-status";
      status.textContent = "Miko";
      stage.appendChild(status);
      pip.document.body.appendChild(stage);
      petStageEl = stage;
      petStatusEl = status;
      if (el.stage) el.stage.classList.add("pet-detached");
      if (el.petDetached) el.petDetached.hidden = false;
      await styleReady;
      if (petWindow !== pip) return;
      const canvas = document.getElementById("avatar");
      if (canvas) {
        petCanvasEl = canvas;
        petCanvasStyle = canvas.getAttribute("style") || "";
        canvas.style.width = "100%";
        canvas.style.height = "100%";
        stage.insertBefore(canvas, status);
      }
      if (avatar && avatar.refreshSize) avatar.refreshSize();
      updatePetStatus();
      if (typeof pip.requestAnimationFrame === "function") {
        pip.requestAnimationFrame(() => {
          if (avatar && avatar.refreshSize) avatar.refreshSize();
        });
      }
      pip.addEventListener("resize", () => {
        if (avatar && avatar.refreshSize) avatar.refreshSize();
      });
      document.body.classList.add("pet-pip-open");
      if (el.btnPet) {
        el.btnPet.classList.add("active");
        el.btnPet.title = "Focar pet flutuante";
      }
      if (el.avatarPet) el.avatarPet.textContent = "Fechar pet flutuante";
      addNotice("Pet flutuante aberto. Arraste a janela para onde quiser.");
    } catch (err) {
      addNotice(
        "Não consegui preparar o pet flutuante: " + (err.message || err),
        "error"
      );
      if (petWindow === pip) onPetPipClosed();
    }
  }

  function setAvatarMusicInactive() {
    musicState = {
      active: false,
      bpm: 0,
      energy: 0,
      confidence: 0,
      mood: "neutral",
      beat: false,
      beat_phase: 0,
      debug: null,
      frames_received: 0,
      seq: null,
    };
    if (avatar && avatar.setMusic) avatar.setMusic(musicState);
    updateMusicUi();
  }

  function initMusicMode() {
    if (musicMode || !window.MikoMusic) return;
    musicMode = window.MikoMusic.create({
      onFrame(pcm, seq, sensitivity) {
        if (!ws || ws.readyState !== WebSocket.OPEN) return;
        send({ type: "music_audio", pcm, seq, sensitivity });
      },
      onStop() {
        if (ws && ws.readyState === WebSocket.OPEN) {
          send({ type: "music_stop" });
        }
        setAvatarMusicInactive();
      },
      onStatus(status, detail) {
        musicRuntimeStatus = status;
        musicStatusDetail = detail || "";
        updateMusicUi();
      },
    });
  }

  async function startMusicCapture() {
    initMusicMode();
    if (!musicMode) throw new Error("Módulo de música indisponível");
    if (!window.isSecureContext) {
      throw new Error("a captura de áudio exige HTTPS neste aparelho");
    }
    const source = musicSourceValue();
    if (source === "system" && !musicSystemSupported()) {
      throw new Error("este navegador não permite capturar áudio do PC");
    }
    musicOn = true;
    musicPaused = false;
    musicRuntimeStatus = "starting";
    musicStatusDetail = "";
    musicProbeResult = "";
    if (el.musicEnabled) el.musicEnabled.checked = true;
    localStorage.setItem("miko.musicEnabled", "1");
    musicMode.setSensitivity(musicSensitivityValue());
    updateMusicUi();
    try {
      await musicMode.enable(source);
      updateMusicUi();
    } catch (err) {
      musicOn = false;
      musicRuntimeStatus = "error";
      localStorage.setItem("miko.musicEnabled", "0");
      throw err;
    }
  }

  function stopMusicCapture() {
    musicOn = false;
    musicPaused = false;
    musicRuntimeStatus = "off";
    musicStatusDetail = "";
    localStorage.setItem("miko.musicEnabled", "0");
    if (el.musicEnabled) el.musicEnabled.checked = false;
    if (musicMode) musicMode.disable();
    setAvatarMusicInactive();
    updateMusicUi();
  }

  async function onMusicToggle() {
    const want = Boolean(el.musicEnabled && el.musicEnabled.checked);
    if (!want) {
      stopMusicCapture();
      addNotice("Modo música desativado.");
      return;
    }
    try {
      await startMusicCapture();
      const sourceLabel = musicSourceLabel();
      if (musicRuntimeStatus === "listening") {
        addNotice(
          sourceLabel === "Áudio do PC"
            ? "Modo música ativado (Áudio do PC). Mantenha “Compartilhar áudio” marcado e toque a música no PC."
            : "Modo música ativado (Microfone). Toque uma música por perto."
        );
      } else if (musicRuntimeStatus === "suspended") {
        addNotice(
          "O navegador pausou a captura de áudio. Clique em “Retomar captura”.",
          "notice"
        );
      } else if (musicRuntimeStatus === "stalled") {
        addNotice(
          musicStatusDetail ||
            "Nenhum bloco de áudio chegou; verifique “Compartilhar áudio”.",
          "error"
        );
      } else {
        addNotice("Modo música ativado (" + sourceLabel + ").");
      }
    } catch (err) {
      if (el.musicEnabled) el.musicEnabled.checked = false;
      setAvatarMusicInactive();
      addNotice("Não consegui ativar o modo música: " + err.message, "error");
    }
  }

  function onMusicSensitivityChange() {
    const value =
      (el.musicSensitivity && el.musicSensitivity.value) || "media";
    localStorage.setItem("miko.musicSensitivity", value);
    if (musicMode) musicMode.setSensitivity(musicSensitivityValue());
  }

  async function onMusicSourceChange() {
    const value =
      (el.musicSource && el.musicSource.value) === "system" ? "system" : "mic";
    localStorage.setItem("miko.musicSource", value);
    updateMusicSourceHint();
    if (!musicOn) {
      updateMusicUi();
      return;
    }
    stopMusicCapture();
    try {
      await startMusicCapture();
      const label = value === "system" ? "Áudio do PC" : "Microfone";
      if (musicRuntimeStatus === "listening") {
        addNotice("Fonte de música: " + label + ". Captura ativa.");
      } else if (musicRuntimeStatus === "suspended") {
        addNotice(
          "Fonte de música: " + label + ". Clique em “Retomar captura”.",
          "notice"
        );
      } else if (musicRuntimeStatus === "stalled") {
        addNotice(
          musicStatusDetail || "Nenhum bloco de áudio chegou da fonte " + label + ".",
          "error"
        );
      } else {
        addNotice("Fonte de música: " + label + ".");
      }
    } catch (err) {
      addNotice("Não consegui trocar a fonte de música: " + err.message, "error");
    }
  }

  async function onMusicResumeClick() {
    if (!musicOn || !musicMode || musicProbeBusy) return;
    try {
      const ok = await musicMode.resume();
      if (ok) {
        addNotice("Captura de áudio retomada.");
      } else {
        addNotice(
          "Ainda não consegui retomar: " +
            (musicStatusDetail || "tente novamente em instantes."),
          "notice"
        );
      }
    } catch (err) {
      addNotice("Não consegui retomar a captura: " + err.message, "error");
    }
    updateMusicUi();
  }

  async function onMusicProbeClick() {
    if (!musicMode || !musicMode.isEnabled()) {
      addNotice("Ative o modo música antes de testar a captura.", "notice");
      return;
    }
    if (musicProbeBusy) return;
    if (musicPaused) {
      addNotice(
        "A captura está pausada enquanto a Miko fala/escuta; tente de novo em instantes.",
        "notice"
      );
      return;
    }
    musicProbeBusy = true;
    musicProbeResult = "";
    updateMusicUi();
    try {
      const result = await musicMode.probe(5000);
      if (result.frames > 0) {
        const average = result.rms || 0;
        const quiet = average < 0.002;
        musicProbeResult =
          "Teste de captura: " +
          result.frames +
          " blocos em " +
          (result.durationMs / 1000).toFixed(1) +
          " s · RMS médio " +
          average.toFixed(4) +
          " · pico " +
          (result.peak || 0).toFixed(4) +
          (quiet
            ? " — quase silêncio; confira volume/compartilhamento."
            : " — áudio chegando.");
        addNotice(musicProbeResult, quiet ? "notice" : "");
      } else {
        musicProbeResult =
          "Nenhum bloco de áudio recebido (contexto " +
          (result.contextState || "?") +
          "). Verifique se marcou “Compartilhar áudio” e tente “Retomar captura”.";
        addNotice(musicProbeResult, "error");
      }
    } catch (err) {
      musicProbeResult = "Falha no teste de captura: " + err.message;
      addNotice(musicProbeResult, "error");
    } finally {
      musicProbeBusy = false;
      updateMusicUi();
    }
  }

  function onMusicFileClick() {
    if (musicOn) {
      addNotice(
        "Desative o modo música antes de testar com um arquivo.",
        "notice"
      );
      return;
    }
    if (musicFileBusy) return;
    if (!window.MikoMusic || typeof window.MikoMusic.encodeFile !== "function") {
      addNotice("Teste com arquivo indisponível neste navegador.", "error");
      return;
    }
    if (el.musicFileInput) {
      el.musicFileInput.value = "";
      el.musicFileInput.click();
    }
  }

  async function onMusicFileSelected() {
    const file =
      el.musicFileInput &&
      el.musicFileInput.files &&
      el.musicFileInput.files[0];
    if (!file || musicFileBusy) return;
    if (musicOn) {
      addNotice(
        "Desative o modo música antes de testar com um arquivo.",
        "notice"
      );
      return;
    }
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      addNotice("Sem conexão com o servidor local para testar o arquivo.", "error");
      return;
    }
    musicFileBusy = true;
    musicProbeResult = "";
    if (musicFileTimer) {
      clearTimeout(musicFileTimer);
      musicFileTimer = null;
    }
    musicFileWatch = { lastActive: null };
    updateMusicUi();
    try {
      addNotice(
        "Analisando “" +
          file.name +
          "” localmente (nada é gravado nem enviado à nuvem)…"
      );
      const result = await window.MikoMusic.encodeFile(file, 20);
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        throw new Error("conexão com o servidor local caiu");
      }
      send({ type: "music_stop" });
      await new Promise((resolve) => setTimeout(resolve, 60));
      musicState.seq = null;
      const sensitivity = musicSensitivityValue();
      for (let index = 0; index < result.frames.length; index += 1) {
        send({
          type: "music_audio",
          pcm: result.frames[index],
          seq: index,
          sensitivity,
        });
        if (index % 4 === 3) {
          await new Promise((resolve) => setTimeout(resolve, 6));
        }
      }
      const lastSeq = result.frames.length - 1;
      const startedWait = performance.now();
      while (performance.now() - startedWait < 6000) {
        if (!ws || ws.readyState !== WebSocket.OPEN) break;
        if (musicState.seq === lastSeq) break;
        await new Promise((resolve) => setTimeout(resolve, 50));
      }
      await new Promise((resolve) => setTimeout(resolve, 100));
      const finalState =
        musicState.active || !musicFileWatch || !musicFileWatch.lastActive
          ? {
              active: musicState.active,
              bpm: musicState.bpm,
              confidence: musicState.confidence,
              mood: musicState.mood,
              debug: musicState.debug,
            }
          : musicFileWatch.lastActive;
      const blocks = result.frames.length;
      const seconds = result.seconds.toFixed(1);
      let summary;
      if (finalState.active) {
        const debug = finalState.debug || {};
        summary =
          "detector ativou · " +
          Math.round(finalState.bpm || 0) +
          " BPM · " +
          (finalState.mood === "relaxed" ? "relaxada" : "alegre") +
          " · confiança " +
          Math.round((finalState.confidence || 0) * 100) +
          "%" +
          (typeof debug.raw_bpm === "number"
            ? " (bruto " + Number(debug.raw_bpm).toFixed(1) + ")"
            : "");
      } else {
        const debug = finalState.debug || {};
        summary =
          "detector não ativou (confiança " +
          Math.round((finalState.confidence || 0) * 100) +
          "%" +
          (debug.reason ? ", motivo: " + musicReasonLabel(debug.reason) : "") +
          ")";
      }
      musicProbeResult =
        "Arquivo “" +
        file.name +
        "”: " +
        blocks +
        " blocos (" +
        seconds +
        " s de áudio) · " +
        summary +
        ".";
      addNotice(musicProbeResult, finalState.active ? "" : "notice");
      musicFileTimer = setTimeout(() => {
        musicFileTimer = null;
        if (ws && ws.readyState === WebSocket.OPEN) send({ type: "music_stop" });
      }, 4500);
    } catch (err) {
      musicProbeResult = "Não consegui testar o arquivo: " + err.message;
      addNotice(musicProbeResult, "error");
      if (ws && ws.readyState === WebSocket.OPEN) send({ type: "music_stop" });
    } finally {
      musicFileWatch = null;
      musicFileBusy = false;
      if (el.musicFileInput) el.musicFileInput.value = "";
      updateMusicUi();
    }
  }

  function syncMusicPause() {
    if (!musicMode || !musicMode.isEnabled()) return;
    const paused = Boolean(
      state.speaking ||
        state.busy ||
        realtime ||
        (mediaRecorder && mediaRecorder.state !== "inactive")
    );
    if (paused === musicPaused) return;
    musicPaused = paused;
    musicMode.setPaused(paused);
    updateMusicUi();
  }

  let pushState = null;

  function pushSupported() {
    return (
      "serviceWorker" in navigator &&
      "PushManager" in window &&
      "Notification" in window &&
      window.isSecureContext
    );
  }

  function pushKeyToBytes(base64String) {
    const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(base64);
    const output = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) output[i] = raw.charCodeAt(i);
    return output;
  }

  function formatPushPermission() {
    if (!pushSupported()) return "Indisponível neste navegador";
    const value = Notification.permission;
    if (value === "granted") return "Permitida";
    if (value === "denied") return "Negada";
    return "Ainda não pedida";
  }

  function renderPushHistory(history) {
    if (!el.pushHistory) return;
    el.pushHistory.innerHTML = "";
    const items = Array.isArray(history) ? history : [];
    if (!items.length) return;
    const title = document.createElement("p");
    title.className = "hint";
    title.textContent = "Últimos avisos:";
    el.pushHistory.appendChild(title);
    items.slice(0, 6).forEach((item) => {
      const row = document.createElement("div");
      row.className = "audit-row";
      const main = document.createElement("div");
      main.className = "routine-main";
      const head = document.createElement("strong");
      head.textContent = item.title || "Miko";
      const body = document.createElement("span");
      body.textContent =
        (item.body || "") +
        " · " +
        formatAuditTime(item.ts) +
        " · " +
        (item.via === "push" ? "push (segundo plano)" : "no app");
      main.append(head, body);
      row.appendChild(main);
      el.pushHistory.appendChild(row);
    });
  }

  function renderPushDevices(devices) {
    if (!el.pushDevicesList) return;
    el.pushDevicesList.innerHTML = "";
    const items = Array.isArray(devices) ? devices : [];
    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "audit-row";
      const main = document.createElement("div");
      main.className = "routine-main";
      const title = document.createElement("strong");
      title.textContent = item.label || item.id || "Aparelho";
      const detail = document.createElement("span");
      const parts = [];
      if (item.created_at) parts.push("ativado " + formatAuditTime(item.created_at));
      if (item.last_ok) parts.push("último envio " + formatAuditTime(item.last_ok));
      if (item.last_error) parts.push("erro: " + item.last_error);
      detail.textContent = parts.join(" · ") || item.id || "";
      main.append(title, detail);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.dataset.action = "remove-push-device";
      remove.dataset.id = item.id || "";
      remove.className = "danger";
      remove.textContent = "Remover";
      row.append(main, remove);
      el.pushDevicesList.appendChild(row);
    });
  }

  function applyPushStatus(data) {
    if (!data) return;
    pushState = data;
    if (el.pushStatus) {
      el.pushStatus.textContent = data.available
        ? "Web Push pronto"
        : "Indisponível: " + (data.reason || "motivo desconhecido");
    }
    if (el.pushPermission) el.pushPermission.textContent = formatPushPermission();
    if (el.pushDevices) {
      el.pushDevices.textContent = String(data.subscriptions || 0);
    }
    if (el.pushHint) {
      const parts = [];
      if (!window.isSecureContext) parts.push("precisa de HTTPS");
      else if (!pushSupported()) {
        parts.push("navegador sem Web Push (no iPhone, use Tela de Início no iOS 16.4+)");
      }
      if (data.reason) parts.push(data.reason);
      if (data.pending) parts.push(data.pending + " aviso(s) aguardando o app abrir");
      el.pushHint.textContent = parts.join(" · ") || "Pronto para ativar neste aparelho.";
    }
    renderPushDevices(data.devices || []);
    renderPushHistory(data.history || []);
  }

  async function refreshPushStatus() {
    if (!el.pushStatus) return;
    try {
      const response = await fetch("/api/push/status");
      if (!response.ok) return;
      applyPushStatus(await response.json());
    } catch (_) {
      /* notificações são opcionais na tela */
    }
  }

  async function enablePush() {
    if (!pushSupported()) {
      addNotice(
        "Este navegador não suporta Web Push agora. Use HTTPS; no iPhone, adicione a Miko à Tela de Início (iOS 16.4+).",
        "error"
      );
      return;
    }
    try {
      const statusResponse = await fetch("/api/push/status");
      const status = await statusResponse.json();
      if (!status.available) {
        throw new Error(status.reason || "Web Push indisponível no servidor.");
      }
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        addNotice("Permissão de notificação não concedida.", "error");
        await refreshPushStatus();
        return;
      }
      const registration = await navigator.serviceWorker.ready;
      let subscription = await registration.pushManager.getSubscription();
      if (!subscription) {
        subscription = await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: pushKeyToBytes(status.public_key),
        });
      }
      const response = await fetch("/api/push/subscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          subscription: subscription.toJSON(),
          user_agent: navigator.userAgent,
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      applyPushStatus({ ...data, history: status.history || [] });
      addNotice("Notificações ativadas neste aparelho.");
      await refreshPushStatus();
    } catch (err) {
      addNotice("Não consegui ativar notificações: " + err.message, "error");
      await refreshPushStatus();
    }
  }

  async function disablePush() {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
      addNotice("Este navegador não suporta Web Push.", "error");
      return;
    }
    try {
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.getSubscription();
      if (!subscription) {
        addNotice("Este aparelho não está inscrito.", "notice");
        await refreshPushStatus();
        return;
      }
      await fetch("/api/push/unsubscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ endpoint: subscription.endpoint }),
      });
      try {
        await subscription.unsubscribe();
      } catch (_) {
        /* assinatura já pode ter expirado */
      }
      await refreshPushStatus();
      addNotice("Notificações desativadas neste aparelho.");
    } catch (err) {
      addNotice("Não consegui desativar: " + err.message, "error");
    }
  }

  async function testPush() {
    try {
      const response = await fetch("/api/push/test", { method: "POST" });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      const result = data.result || {};
      if (Number(result.sent || 0) > 0) {
        addNotice("Notificação de teste enviada (" + result.sent + ").");
      } else {
        const reason =
          (result.errors && result.errors[0]) || "Nenhum aparelho inscrito.";
        addNotice(reason, "notice");
      }
      await refreshPushStatus();
    } catch (err) {
      addNotice("Não consegui enviar o teste: " + err.message, "error");
    }
  }

  async function handlePushDeviceAction(event) {
    const button = event.target.closest('button[data-action="remove-push-device"]');
    if (!button) return;
    const id = button.dataset.id;
    if (!id) return;
    if (!confirm("Remover este aparelho das notificações?")) return;
    try {
      const response = await fetch(
        "/api/push/subscriptions/" + encodeURIComponent(id),
        { method: "DELETE" }
      );
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      applyPushStatus(data);
      addNotice("Aparelho removido.");
    } catch (err) {
      addNotice("Não consegui remover: " + err.message, "error");
    }
  }

  function fillSettings() {
    if (!config) return;
    el.userName.value = (config.user && config.user.name) || "";
    el.userCity.value = (config.user && config.user.city) || "";
    el.infoBrain.textContent = config.llm.provider + " · " + config.llm.model;
    const tts = config.tts || {};
    let voiceInfo = tts.enabled ? tts.backend + " · " + voiceLabel() : "só texto";
    if (tts.enabled && tts.backend === "auto") {
      if (tts.offline_ready) voiceInfo += " · fallback: Piper";
      else if (tts.sapi_ready) voiceInfo += " · fallback: SAPI";
    }
    el.infoVoice.textContent = voiceInfo;
    renderTtsBackends();
    el.infoEars.textContent = config.stt.server
      ? "faster-whisper local (CPU)"
      : SR
        ? "navegador (Web Speech)"
        : "indisponível";
    const vision = config.vision || {};
    const visionOn = vision.enabled !== false;
    el.infoVision.textContent = visionOn
      ? (vision.model || config.llm.model) + (vision.model ? "" : " (mesmo do chat)")
      : "desativada";
    el.visionProvider.value = vision.provider || "auto";
    if (el.visionLocalModel) {
      el.visionLocalModel.value = vision.local_model || "moondream";
    }
    if (el.visionMode) el.visionMode.value = vision.mode || "auto";
    if (el.visionOcrLang) el.visionOcrLang.value = vision.ocr_lang || "pt";
    el.visionInterval.textContent = Math.max(5, Number(vision.interval) || 20);
    el.realtimeToggle.disabled = !visionOn;
    el.realtimeToggle.checked = realtime;
    el.btnCamera.hidden = !visionOn;
    el.btnLook.hidden = !visionOn;
    if (el.btnReadText) el.btnReadText.hidden = !visionOn;
    if (el.btnObjects) el.btnObjects.hidden = !visionOn;
    if (el.btnFlipCamera) {
      el.btnFlipCamera.hidden = !visionOn || !(camera && camera.active);
    }
    const notesCount = (config.relationship && config.relationship.notes) || 0;
    el.infoMemory.textContent = config.memory
      ? config.memory.facts + " fatos · " + notesCount + " relacionais · " + config.memory.turns + " falas"
      : "—";
    el.memory.textContent = config.memory
      ? config.memory.facts + notesCount + " memórias"
      : "";
    if (config.memory) {
      el.memory.textContent =
        (Number(config.memory.facts || 0) + Number(notesCount || 0)) + " memórias";
    }
    const local = !!(config.offline && config.offline.force_local);
    el.localTag.hidden = !local;
    el.offlineToggle.checked = local;
    const roots = (config.files && config.files.roots) || [];
    el.infoWorkspace.textContent =
      config.files && config.files.enabled === false
        ? "desativada"
        : roots.length
          ? roots[0]
          : "—";
    el.infoLearning.textContent = config.learning
      ? (config.learning.total || 0) + " item(ns)"
      : "—";
    const agentCfg = config.agent || {};
    const routineCfg = config.routines || {};
    const allowed = agentCfg.allowed_permissions || [];
    if (el.permWrite) el.permWrite.checked = allowed.includes("write");
    if (el.permHome) el.permHome.checked = allowed.includes("home");
    if (el.permGame) el.permGame.checked = allowed.includes("game");
    if (el.infoTools) {
      el.infoTools.textContent = (agentCfg.tools || []).length + " ferramenta(s)";
    }
    if (el.infoRoutines) {
      el.infoRoutines.textContent = (routineCfg.items || []).length + " rotina(s)";
    }
    renderTools(agentCfg.tools || [], allowed);
    routinesCache = routineCfg.items || [];
    renderRoutines(routinesCache);
    renderSkills();
    if (config.style) el.styleSummary.textContent = config.style.summary || "—";
    if (el.musicEnabled) el.musicEnabled.checked = Boolean(musicOn);
    if (el.musicSource) {
      const sysOption = el.musicSource.querySelector('option[value="system"]');
      const supported = musicSystemSupported();
      if (sysOption) {
        sysOption.disabled = !supported;
        sysOption.hidden = !supported;
      }
      el.musicSource.value = musicSourceValue();
    }
    updateMusicSourceHint();
    if (el.musicSensitivity) {
      el.musicSensitivity.value =
        localStorage.getItem("miko.musicSensitivity") || "media";
    }
    updateMusicUi();
    const proactive = config.proactive || {};
    if (el.proactiveEnabled) el.proactiveEnabled.checked = Boolean(proactive.enabled);
    if (el.proactiveLevel) el.proactiveLevel.value = proactive.level || "leve";
    if (el.proactiveQuietStart) el.proactiveQuietStart.value = proactive.quiet_start || "22:00";
    if (el.proactiveQuietEnd) el.proactiveQuietEnd.value = proactive.quiet_end || "08:00";
    if (el.proactiveMax) el.proactiveMax.value = proactive.max_per_day || 2;
    if (el.proactiveFollowup) {
      el.proactiveFollowup.checked = proactive.open_loop_followup !== false;
    }
    if (el.proactiveHint) {
      const today = proactive.today_count || 0;
      const max = proactive.max_per_day || 2;
      el.proactiveHint.textContent =
        (proactive.enabled ? "Ligada" : "Desligada") +
        " · hoje: " + today + "/" + max +
        " · silêncio: " + (proactive.quiet_start || "22:00") + "–" +
        (proactive.quiet_end || "08:00") +
        (proactive.last_sent ? " · último envio: " + formatAuditTime(proactive.last_sent) : "");
    }
    if (config.usage) updateUsage(config.usage);
    if (el.voiceTag) el.voiceTag.textContent = "voz: " + voiceLabel();
    if (el.voiceChip) el.voiceChip.textContent = voiceChipLabel();
    renderVoiceSamples();
    syncAvatarControls();
  }

  async function refreshConfig() {
    const response = await fetch("/api/config");
    if (response.status === 401) {
      if (window.mikoNetwork) {
        const auth = await window.mikoNetwork.getStatus();
        window.mikoNetwork.showPairing(auth);
      }
      throw new Error("pareamento necessário");
    }
    if (!response.ok) throw new Error("HTTP " + response.status);
    config = await response.json();
    el.brainTag.textContent = config.llm.model;
    el.voiceTag.textContent = "voz: " + voiceLabel();
    fillSettings();
  }

  function openLibrary(which) {
    if (!window.mikoLibrary) return;
    if (which === "learning") window.mikoLibrary.openLearning();
    else window.mikoLibrary.openFiles();
  }

  function setMoreOpen(open) {
    if (!el.moreMenu || !el.btnMore) return;
    el.moreMenu.hidden = !open;
    el.btnMore.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function openVoiceSheet() {
    if (!el.voiceDialog) return;
    fillSettings();
    if (!el.voiceDialog.open) el.voiceDialog.showModal();
  }

  function setAvatarExpanded(expanded) {
    document.body.classList.toggle("avatar-expanded", expanded);
    if (el.btnAvatarToggle) {
      el.btnAvatarToggle.textContent = expanded ? "⤡" : "⤢";
      el.btnAvatarToggle.setAttribute(
        "aria-label",
        expanded ? "Recolher avatar" : "Expandir avatar"
      );
    }
    try {
      localStorage.setItem("miko.avatarExpanded", expanded ? "1" : "0");
    } catch (_) {
      /* modo privado */
    }
  }

  function watchKeyboard() {
    const vv = window.visualViewport;
    if (!vv) return;
    const update = () => {
      const keyboard = vv.height < window.innerHeight * 0.72;
      document.body.classList.toggle("keyboard-open", keyboard);
      if (keyboard && el.log) el.log.scrollTop = el.log.scrollHeight;
    };
    vv.addEventListener("resize", update);
    vv.addEventListener("scroll", update);
    update();
  }

  function engineLabel(name) {
    if (name === "cloud") return "nuvem";
    if (name === "ollama") return "ollama";
    return "local";
  }

  function updateEngineTag(name) {
    if (!el.engineTag) return;
    if (!name || name === "local") {
      el.engineTag.hidden = true;
      return;
    }
    el.engineTag.hidden = false;
    el.engineTag.textContent = "via " + engineLabel(name);
    el.engineTag.classList.toggle("ollama", name === "ollama");
  }

  function renderLocalJob(job) {
    if (!job) return;
    if (job.running) {
      el.localBarWrap.hidden = false;
      el.localBar.style.width = Math.max(4, Math.min(100, job.percent || 0)) + "%";
      const lines = job.lines || [];
      el.localLog.textContent = lines.length
        ? lines[lines.length - 1]
        : "Preparando a instalação…";
      el.btnLocalInstall.disabled = true;
      return;
    }
    el.btnLocalInstall.disabled = false;
    if (job.done) {
      el.localBarWrap.hidden = false;
      el.localBar.style.width = "100%";
      el.localLog.textContent = job.ok
        ? "Base local pronta."
        : (job.error || "A instalação não terminou.");
    } else {
      el.localBarWrap.hidden = true;
    }
  }

  function renderLocalStatus(data) {
    if (!data) return;
    localStatus = data;
    const profile = (data.profiles || []).find((entry) => entry.id === data.profile);
    el.localProfile.textContent = profile ? profile.label : data.profile;
    const ollama = data.ollama || {};
    el.localOllama.textContent = ollama.running
      ? "rodando" + (ollama.version ? " · v" + ollama.version : "")
      : ollama.installed
        ? "instalado, parado"
        : "não instalado";
    const items = data.items || [];
    const installed = items.filter((item) => item.installed).length;
    el.localModels.textContent =
      installed + " de " + items.length + " · " + (data.installed_gb || 0) + " GB";
    const embedding = data.embeddings || {};
    el.localEmbeddings.textContent = embedding.cached
      ? (embedding.count || 0) + " vetores"
      : embedding.available
        ? "modelo não baixado"
        : "fastembed indisponível";
    const engine = data.last_used || data.planned || "cloud";
    const cooling = data.cooldowns && data.cooldowns.cloud > 0;
    el.localEngine.textContent =
      engineLabel(engine) + (cooling ? " (nuvem em espera)" : "");
    renderLocalJob(data.job);
    updateEngineTag(data.last_used);
  }

  async function refreshLocalStatus() {
    try {
      const response = await fetch("/api/local/status");
      if (!response.ok) return;
      const data = await response.json();
      renderLocalStatus(data);
      if (data.job && data.job.running) startLocalPolling();
    } catch (_) {
      /* servidor antigo ou offline */
    }
  }

  function startLocalPolling() {
    if (localTimer) window.clearInterval(localTimer);
    localTimer = window.setInterval(async () => {
      try {
        const response = await fetch("/api/local/job");
        const job = await response.json();
        renderLocalJob(job);
        if (job.running) return;
        window.clearInterval(localTimer);
        localTimer = null;
        await refreshLocalStatus();
        await refreshVisionStatus();
        if (job.done) {
          addNotice(
            job.ok ? "Base local instalada." : "Instalação: " + (job.error || "não concluída"),
            job.ok ? undefined : "error"
          );
        }
      } catch (_) {
        /* tenta de novo no próximo ciclo */
      }
    }, 1500);
  }

  async function installLocal() {
    const profile = (config && config.local && config.local.profile) || "leve";
    const needsOllama = !(localStatus && localStatus.ollama && localStatus.ollama.installed);
    let installOllama = false;
    if (needsOllama) {
      installOllama = window.confirm(
        "O Ollama não está instalado.\n\nTentar instalar via winget agora?\n" +
          "Se o winget não existir, o instalador mostra o link oficial e baixa o resto."
      );
    }
    const approx =
      (localStatus &&
        (localStatus.profiles || []).find((entry) => entry.id === profile) &&
        localStatus.profiles.find((entry) => entry.id === profile).approx_gb) ||
      2.6;
    if (!window.confirm("Baixar a base local (perfil " + profile + ", ~" + approx + " GB)?\nPode levar alguns minutos.")) {
      return;
    }
    el.btnLocalInstall.disabled = true;
    try {
      const response = await fetch("/api/local/install", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile, install_ollama: installOllama }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || "HTTP " + response.status);
      addNotice("Baixando a base local… acompanhe em Configurações.");
      renderLocalJob(payload);
      startLocalPolling();
    } catch (err) {
      el.btnLocalInstall.disabled = false;
      addNotice("Não consegui iniciar o download: " + err.message, "error");
    }
  }

  async function warmLocal() {
    el.btnLocalWarm.disabled = true;
    try {
      const response = await fetch("/api/local/warmup", { method: "POST" });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || "HTTP " + response.status);
      addNotice(
        "Modelo local aquecido (" + payload.model + ", " + payload.seconds + "s)."
      );
      await refreshLocalStatus();
    } catch (err) {
      addNotice(err.message, "error");
    } finally {
      el.btnLocalWarm.disabled = false;
    }
  }

  async function removeLocal() {
    if (
      !window.confirm(
        "Remover o modelo de chat local e o cache de embeddings?\nA conversa volta para a nuvem; a voz local é mantida."
      )
    ) {
      return;
    }
    try {
      const response = await fetch("/api/local/remove", { method: "POST" });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || "HTTP " + response.status);
      addNotice("Removido: " + ((payload.removed || []).join(", ") || "nada encontrado") + ".");
      await refreshLocalStatus();
    } catch (err) {
      addNotice("Não consegui remover: " + err.message, "error");
    }
  }

  const VISION_MODEL_META = {
    "qwen3.5:4b": {
      label: "Qwen 3.5 4B",
      sizeGb: 3.3,
      installer: "vision-qwen35",
    },
    moondream: {
      label: "Moondream",
      sizeGb: 1.7,
      installer: "vision-moondream",
    },
  };

  function visionModelMeta(id) {
    return (
      VISION_MODEL_META[id] || {
        label: id || "modelo local",
        sizeGb: 0,
        installer: "vision-moondream",
      }
    );
  }

  function renderVisionStatus(data) {
    if (!data) return;
    el.visionProvider.value = data.provider || "auto";
    if (el.visionLocalModel) {
      el.visionLocalModel.value = data.model || "moondream";
    }
    if (el.visionMode && data.mode) el.visionMode.value = data.mode;
    if (el.visionOcrLang && data.ocr_lang) el.visionOcrLang.value = data.ocr_lang;
    const meta = visionModelMeta(data.model);
    const parts = [];
    const size = meta.sizeGb ? " (~" + meta.sizeGb + " GB)" : "";
    parts.push(meta.label + (data.installed ? " instalado" : " não instalado") + size);
    if (data.installed && !data.running) parts.push("Ollama parado");
    if (!data.running && data.error) parts.push("Ollama indisponível");
    el.infoVisionLocal.textContent = parts.join(" · ");
    el.btnVisionInstall.textContent = data.installed
      ? "Reinstalar " + meta.label
      : "Instalar " + meta.label;
  }

  async function refreshVisionStatus() {
    try {
      const response = await fetch("/api/vision/status");
      if (!response.ok) return;
      renderVisionStatus(await response.json());
    } catch (_) {
      /* servidor antigo ou offline */
    }
  }

  async function setVisionProvider() {
    const provider = el.visionProvider.value;
    try {
      const response = await fetch("/api/vision/provider", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || "HTTP " + response.status);
      renderVisionStatus(payload);
      addNotice(
        provider === "local"
          ? "Visão local ativada: a imagem não sai da máquina."
          : provider === "cloud"
            ? "Visão pela nuvem ativada."
            : "Visão automática: nuvem primeiro, local como reserva."
      );
      await refreshConfig();
    } catch (err) {
      addNotice("Não consegui mudar a visão: " + err.message, "error");
    }
  }

  async function setVisionConfig() {
    try {
      const response = await fetch("/api/vision/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: el.visionMode.value,
          ocr_lang: el.visionOcrLang.value,
          ...(el.visionLocalModel
            ? { local_model: el.visionLocalModel.value }
            : {}),
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || "HTTP " + response.status);
      renderVisionStatus(payload);
      addNotice("Configuração de visão atualizada.");
      await refreshConfig();
    } catch (err) {
      addNotice("Não consegui mudar a visão: " + err.message, "error");
      await refreshVisionStatus();
    }
  }

  async function installVision() {
    const selected =
      (el.visionLocalModel && el.visionLocalModel.value) ||
      (config && config.vision && config.vision.local_model) ||
      "moondream";
    const meta = visionModelMeta(selected);
    const size = meta.sizeGb ? " (~" + meta.sizeGb + " GB)" : "";
    if (
      !window.confirm(
        "Baixar o modelo de visão local " +
          meta.label +
          size +
          " para o Ollama?\nEle fica no Ollama e pode ser removido depois."
      )
    ) {
      return;
    }
    el.btnVisionInstall.disabled = true;
    try {
      const response = await fetch("/api/local/install", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          profile: (config && config.local && config.local.profile) || "leve",
          only: [meta.installer],
          install_ollama: false,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || "HTTP " + response.status);
      addNotice(
        "Baixando " + meta.label + "… acompanhe o progresso em Configurações."
      );
      renderLocalJob(payload);
      startLocalPolling();
    } catch (err) {
      el.btnVisionInstall.disabled = false;
      addNotice("Não consegui iniciar: " + err.message, "error");
    }
  }

  async function warmVision() {
    el.btnVisionWarm.disabled = true;
    try {
      const response = await fetch("/api/vision/warmup", { method: "POST" });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || "HTTP " + response.status);
      addNotice("Visão local aquecida (" + payload.model + ", " + payload.seconds + "s).");
      await refreshVisionStatus();
    } catch (err) {
      addNotice(err.message, "error");
    } finally {
      el.btnVisionWarm.disabled = false;
    }
  }

  async function toggleOffline() {
    const force = !!el.offlineToggle.checked;
    el.offlineToggle.disabled = true;
    try {
      const response = await fetch("/api/offline", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ force_local: force }),
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      if (config) config.offline = data;
      el.localTag.hidden = !data.force_local;
      addNotice(
        data.force_local
          ? "Modo local ligado: respondo com o que aprendi e com as ferramentas, sem internet."
          : "Modo local desligado: volto a usar o cérebro configurado."
      );
    } catch (err) {
      el.offlineToggle.checked = !force;
      addNotice("Não consegui mudar o modo local: " + err.message, "error");
    } finally {
      el.offlineToggle.disabled = false;
    }
  }

  async function saveUser() {
    const response = await fetch("/api/user", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: el.userName.value, city: el.userCity.value }),
    });
    if (response.ok) {
      config.user = await response.json();
      addNotice("Preferências salvas.");
      el.dialog.close();
    } else {
      addNotice("Não consegui salvar as preferências.", "error");
    }
  }

  async function wipeMemory() {
    if (!confirm("Apagar toda a memória (histórico e fatos)? Não dá para desfazer.")) return;
    const response = await fetch("/api/memory/wipe", { method: "POST" });
    if (response.ok) {
      config.memory = await response.json();
      fillSettings();
      addNotice("Memória apagada.");
      el.log.innerHTML = "";
    } else {
      addNotice("Falha ao apagar a memória.", "error");
    }
  }

  function bindEvents() {
    el.form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(el.input.value);
    });

    el.input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        submit(el.input.value);
      }
    });
    el.input.addEventListener("input", autoresize);

    el.mic.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      startListening();
    });
    window.addEventListener("pointerup", () => stopListening());
    window.addEventListener("pointercancel", () => stopListening());

    window.addEventListener("keydown", (event) => {
      const tag = (event.target.tagName || "").toLowerCase();
      if (event.code !== "Space" || tag === "textarea" || tag === "input" || event.repeat) return;
      event.preventDefault();
      startListening();
    });
    window.addEventListener("keyup", (event) => {
      if (event.code !== "Space") return;
      event.preventDefault();
      stopListening();
    });

    el.btnSettings.addEventListener("click", () => {
      fillSettings();
      refreshConfig().catch(() => {});
      refreshToolAudit().catch(() => {});
      refreshSkills().catch(() => {});
      refreshNotes().catch(() => {});
      refreshSummary().catch(() => {});
      refreshPushStatus().catch(() => {});
      refreshLocalStatus();
      refreshVisionStatus();
      loadAvatars();
      if (window.mikoNetwork) window.mikoNetwork.refreshPanel();
      el.dialog.showModal();
    });
    el.btnSave.addEventListener("click", saveUser);
    if (el.rollingSummaryEnabled) {
      el.rollingSummaryEnabled.addEventListener("change", toggleRollingSummary);
    }
    if (el.btnSummaryRefresh) {
      el.btnSummaryRefresh.addEventListener("click", () => refreshSummary());
    }
    if (el.btnSummaryClear) el.btnSummaryClear.addEventListener("click", clearSummary);
    if (el.btnNoteAdd) el.btnNoteAdd.addEventListener("click", addNote);
    if (el.btnNoteRefresh) el.btnNoteRefresh.addEventListener("click", () => refreshNotes());
    if (el.noteText) {
      el.noteText.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          addNote();
        }
      });
    }
    if (el.notesList) el.notesList.addEventListener("click", handleNoteAction);
    if (el.btnPet) {
      el.btnPet.addEventListener("click", () => {
        if (petWindow) focusPet();
        else openPetPip();
      });
    }
    if (el.avatarPet) {
      el.avatarPet.addEventListener("click", () => {
        if (petWindow) closePetPip();
        else openPetPip();
      });
    }
    if (el.btnPetFocus) el.btnPetFocus.addEventListener("click", focusPet);
    if (el.musicEnabled) el.musicEnabled.addEventListener("change", onMusicToggle);
    if (el.musicSource) {
      el.musicSource.addEventListener("change", onMusicSourceChange);
    }
    if (el.musicSensitivity) {
      el.musicSensitivity.addEventListener("change", onMusicSensitivityChange);
    }
    if (el.btnMusicResume) {
      el.btnMusicResume.addEventListener("click", onMusicResumeClick);
    }
    if (el.btnMusicProbe) {
      el.btnMusicProbe.addEventListener("click", onMusicProbeClick);
    }
    if (el.btnMusicFile) {
      el.btnMusicFile.addEventListener("click", onMusicFileClick);
    }
    if (el.musicFileInput) {
      el.musicFileInput.addEventListener("change", onMusicFileSelected);
    }
    if (el.btnProactiveSave) el.btnProactiveSave.addEventListener("click", saveProactive);
    if (el.btnPushEnable) el.btnPushEnable.addEventListener("click", enablePush);
    if (el.btnPushDisable) el.btnPushDisable.addEventListener("click", disablePush);
    if (el.btnPushTest) el.btnPushTest.addEventListener("click", testPush);
    if (el.pushDevicesList) {
      el.pushDevicesList.addEventListener("click", handlePushDeviceAction);
    }
    if (el.permWrite) el.permWrite.addEventListener("change", onPermissionToggle);
    if (el.permHome) el.permHome.addEventListener("change", onPermissionToggle);
    if (el.permGame) el.permGame.addEventListener("change", onPermissionToggle);
    if (el.toolAuditList) {
      el.toolAuditList.addEventListener("click", handleAuditAction);
    }
    if (el.btnSkillNew) {
      el.btnSkillNew.addEventListener("click", () => openSkillEditor(null));
    }
    if (el.btnSkillRefresh) {
      el.btnSkillRefresh.addEventListener("click", () => refreshSkills());
    }
    if (el.skillsList) {
      el.skillsList.addEventListener("click", handleSkillAction);
    }
    if (el.skillEditorClose) {
      el.skillEditorClose.addEventListener("click", () => {
        if (el.skillEditorDialog?.open) el.skillEditorDialog.close();
      });
    }
    if (el.skillTriggerType) {
      el.skillTriggerType.addEventListener("change", syncSkillTriggerFields);
    }
    if (el.skillValidate) el.skillValidate.addEventListener("click", validateSkillForm);
    if (el.skillSave) el.skillSave.addEventListener("click", saveSkillForm);
    if (el.skillRunClose) {
      el.skillRunClose.addEventListener("click", () => {
        if (el.skillRunDialog?.open) el.skillRunDialog.close();
      });
    }
    if (el.skillDryRun) el.skillDryRun.addEventListener("click", dryRunSkill);
    if (el.skillExecute) el.skillExecute.addEventListener("click", executeSkill);
    if (el.skillVersionsClose) {
      el.skillVersionsClose.addEventListener("click", () => {
        if (el.skillVersionsDialog?.open) el.skillVersionsDialog.close();
      });
    }
    if (el.skillVersionsList) {
      el.skillVersionsList.addEventListener("click", handleSkillVersionAction);
    }
    if (el.skillProposalAllow) {
      el.skillProposalAllow.addEventListener("click", () => answerSkillProposal(true));
    }
    if (el.skillProposalDeny) {
      el.skillProposalDeny.addEventListener("click", () => answerSkillProposal(false));
    }
    if (el.skillProposalClose) {
      el.skillProposalClose.addEventListener("click", () => answerSkillProposal(false));
    }
    if (el.skillProposalDialog) {
      el.skillProposalDialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        answerSkillProposal(false);
      });
    }
    if (el.toolConfirmAllow) {
      el.toolConfirmAllow.addEventListener("click", () => answerToolConfirm(true));
    }
    if (el.toolConfirmDeny) {
      el.toolConfirmDeny.addEventListener("click", () => answerToolConfirm(false));
    }
    if (el.toolConfirmClose) {
      el.toolConfirmClose.addEventListener("click", () => answerToolConfirm(false));
    }
    if (el.toolConfirmDialog) {
      el.toolConfirmDialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        answerToolConfirm(false);
      });
    }
    if (el.btnRoutineCreate) {
      el.btnRoutineCreate.addEventListener("click", createRoutine);
    }
    if (el.routineText) {
      el.routineText.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          createRoutine();
        }
      });
    }
    if (el.routinesList) {
      el.routinesList.addEventListener("click", handleRoutineAction);
    }
    if (el.voiceChip) el.voiceChip.addEventListener("click", openVoiceSheet);
    if (el.btnMore) {
      el.btnMore.addEventListener("click", (event) => {
        event.stopPropagation();
        setMoreOpen(el.moreMenu ? el.moreMenu.hidden : false);
      });
    }
    if (el.moreMenu) {
      el.moreMenu.addEventListener("click", (event) => {
        const button = event.target.closest("[data-target]");
        if (!button) return;
        const target = document.getElementById(button.dataset.target);
        if (target) target.click();
        setMoreOpen(false);
      });
    }
    document.addEventListener("click", (event) => {
      if (!el.moreMenu || el.moreMenu.hidden) return;
      if (el.moreMenu.contains(event.target) || el.btnMore.contains(event.target)) return;
      setMoreOpen(false);
    });
    if (el.btnAvatarToggle) {
      el.btnAvatarToggle.addEventListener("click", () => {
        setAvatarExpanded(!document.body.classList.contains("avatar-expanded"));
      });
    }
    if (el.settingsNav) {
      el.settingsNav.addEventListener("click", (event) => {
        const button = event.target.closest("[data-target]");
        if (!button) return;
        const target = document.getElementById(button.dataset.target);
        if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }
    el.btnWipe.addEventListener("click", wipeMemory);
    el.btnResetUsage.addEventListener("click", resetUsage);
    el.btnCamera.addEventListener("click", toggleCamera);
    if (el.btnFlipCamera) el.btnFlipCamera.addEventListener("click", flipCamera);
    el.btnLook.addEventListener("click", () => manualLook(""));
    if (el.btnReadText) el.btnReadText.addEventListener("click", () => manualLook("read"));
    if (el.btnObjects) el.btnObjects.addEventListener("click", () => manualLook("objects"));
    el.realtimeToggle.addEventListener("change", onRealtimeChange);
    if (el.visionPanelClose) el.visionPanelClose.addEventListener("click", hideVisionPanel);
    if (el.visionCopy) el.visionCopy.addEventListener("click", copyVision);
    if (el.visionSave) el.visionSave.addEventListener("click", saveVision);
    if (el.visionAsk) el.visionAsk.addEventListener("click", askVision);
    el.btnFiles.addEventListener("click", () => openLibrary("files"));
    el.btnFilesSettings.addEventListener("click", () => {
      el.dialog.close();
      openLibrary("files");
    });
    el.btnLearning.addEventListener("click", () => {
      el.dialog.close();
      openLibrary("learning");
    });
    el.btnStyle.addEventListener("click", () => {
      el.dialog.close();
      if (window.mikoStyle) window.mikoStyle.open();
    });
    el.offlineToggle.addEventListener("change", toggleOffline);
    el.btnLocalInstall.addEventListener("click", installLocal);
    el.btnLocalWarm.addEventListener("click", warmLocal);
    el.btnLocalRemove.addEventListener("click", removeLocal);
    el.visionProvider.addEventListener("change", setVisionProvider);
    if (el.visionMode) el.visionMode.addEventListener("change", setVisionConfig);
    if (el.visionLocalModel) {
      el.visionLocalModel.addEventListener("change", setVisionConfig);
    }
    if (el.visionOcrLang) el.visionOcrLang.addEventListener("change", setVisionConfig);
    el.btnVisionInstall.addEventListener("click", installVision);
    el.btnVisionWarm.addEventListener("click", warmVision);
    if (el.avatarSelect) el.avatarSelect.addEventListener("change", onAvatarSelect);
    if (el.avatarRefresh) el.avatarRefresh.addEventListener("click", loadAvatars);
    if (el.avatarApply) el.avatarApply.addEventListener("click", saveAvatar);
    if (el.avatarFace) el.avatarFace.addEventListener("click", faceFraming);
    if (el.avatarZoom) el.avatarZoom.addEventListener("input", onFramingInput);
    if (el.avatarOffsetX) el.avatarOffsetX.addEventListener("input", onFramingInput);
    if (el.avatarOffsetY) el.avatarOffsetY.addEventListener("input", onFramingInput);
    if (el.avatarTestMouth) {
      el.avatarTestMouth.addEventListener("click", () => {
        if (avatar && avatar.testMouth) avatar.testMouth();
      });
    }
    if (el.avatarTestExpressions) {
      el.avatarTestExpressions.addEventListener("click", () => {
        if (avatar && avatar.testExpressions) avatar.testExpressions();
      });
    }
    if (el.avatarAcceptTerms) {
      el.avatarAcceptTerms.addEventListener("change", refreshAvatarInstallButton);
    }
    if (el.avatarInstallStart) {
      el.avatarInstallStart.addEventListener("click", startAvatarInstall);
    }
    if (el.avatarInstallCancel) {
      el.avatarInstallCancel.addEventListener("click", closeAvatarInstall);
    }
    if (el.avatarInstallDialog) {
      el.avatarInstallDialog.addEventListener("close", onAvatarInstallClosed);
    }
    try {
      if (window.matchMedia("(max-width: 720px)").matches) {
        setAvatarExpanded(localStorage.getItem("miko.avatarExpanded") === "1");
      }
    } catch (_) {
      /* modo privado */
    }
    watchKeyboard();
    window.addEventListener("pagehide", () => {
      stopHandsFree();
      if (camera) camera.stop();
    });

    // o navegador só libera áudio depois de um gesto do usuário
    window.addEventListener("pointerdown", () => player.ensure(), { once: true });
  }

  // -------------------------------------------------------------------- boot

  function registerServiceWorker() {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  async function boot() {
    bindEvents();
    setupPetButton();
    startLevelLoop();
    if (window.mikoNetwork) {
      const auth = await window.mikoNetwork.getStatus();
      if (auth && auth.required && !auth.paired) {
        window.mikoNetwork.showPairing(auth);
        return;
      }
    }
    try {
      await refreshConfig();
    } catch (err) {
      addNotice("Não consegui falar com o servidor. Ele está rodando?", "error");
      return;
    }
    if (!window.isSecureContext) {
      addNotice(
        "Este aparelho está em HTTP: voz e câmera ao vivo precisam de HTTPS. " +
          "Texto, TTS e casa continuam funcionando; use os botões de áudio/foto.",
        "notice"
      );
    }
    registerServiceWorker();
    connect();
    await loadAvatars();
    await initAvatar();
    initMusicMode();
    if (musicOn) {
      if (musicSourceValue() === "system") {
        // Compartilhar áudio exige gesto do usuário a cada carregamento.
        musicOn = false;
        localStorage.setItem("miko.musicEnabled", "0");
        fillSettings();
      } else {
        startMusicCapture().catch((err) => {
          addNotice("Modo música não iniciou: " + err.message, "notice");
        });
      }
    }
    setInterval(() => {
      syncMusicPause();
      if (musicOn || musicState.active || musicProbeBusy || musicFileBusy) {
        updateMusicDiagnostics();
      }
    }, 320);
    refreshLocalStatus();
    refreshVisionStatus();
    if (!config.user || !config.user.name) {
      addNotice("Bem-vinda! Abra as configurações e diga seu nome para ela lembrar de você.");
      setTimeout(() => {
        fillSettings();
        el.dialog.showModal();
      }, 900);
    }
  }

  // O painel de arquivos/aprendizados pede uma atualização dos dados de configuração.
  window.mikoRefreshConfig = refreshConfig;
  window.mikoNotice = addNotice;
  window.mikoPet = {
    open: openPetPip,
    close: closePetPip,
    focus: focusPet,
    isOpen: () => Boolean(petWindow),
    supported: pipSupported,
    info: () => ({
      open: Boolean(petWindow),
      canvasWidth: petCanvasEl ? petCanvasEl.clientWidth : 0,
      canvasHeight: petCanvasEl ? petCanvasEl.clientHeight : 0,
      status: petStatusEl ? petStatusEl.textContent : "",
    }),
  };

  boot();
})();
