/* Carregador opcional de Live2D (pixi-live2d-display).
   Usa os arquivos locais de ui/vendor/ e cai para o CDN se faltarem.
   O Cubism Core é proprietário: ele fica em ui/vendor/live2dcubismcore.min.js.

   Opções (3º argumento):
     coreUrl, zoom, offsetX, offsetY, focus, mouthGain, expressions
   O enquadramento pode ser ajustado ao vivo com setFraming(). */
(function () {
  "use strict";

  const loaded = {};

  const CDN = {
    pixi: "https://cdn.jsdelivr.net/npm/pixi.js@6.5.10/dist/browser/pixi.min.js",
    display: "https://cdn.jsdelivr.net/npm/pixi-live2d-display@0.4.0/dist/cubism4.min.js",
  };

  // Ordem de fallback quando o modelo não traz um mapa de expressões.
  const MOOD_ORDER = [
    "happy",
    "sad",
    "angry",
    "surprised",
    "thinking",
    "listening",
    "relaxed",
  ];

  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

  function loadScript(src, timeout = 15000) {
    if (loaded[src]) return Promise.resolve();
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.async = true;
      const timer = setTimeout(() => reject(new Error("tempo esgotado: " + src)), timeout);
      script.onload = () => {
        clearTimeout(timer);
        loaded[src] = true;
        resolve();
      };
      script.onerror = () => {
        clearTimeout(timer);
        reject(new Error("falha ao carregar " + src));
      };
      document.head.appendChild(script);
    });
  }

  async function loadFirst(local, cdn) {
    try {
      await loadScript(local);
    } catch (err) {
      console.warn("[Live2D] " + err.message + " — usando CDN");
      await loadScript(cdn);
    }
  }

  function expressionNames(model) {
    const settings = (model.internalModel && model.internalModel.settings) || {};
    return (settings.expressions || [])
      .map((item) => (typeof item === "string" ? item : item && item.Name))
      .filter(Boolean);
  }

  function contentBox(model) {
    const width = (model.internalModel && model.internalModel.width) || 1;
    const height = (model.internalModel && model.internalModel.height) || 1;
    const fallback = { x: 0, y: 0, w: width, h: height };
    try {
      const core = model.internalModel.coreModel;
      const count = core.getDrawableCount ? core.getDrawableCount() : 0;
      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (let i = 0; i < count; i += 1) {
        const vertices = core.getDrawableVertexCount
          ? core.getDrawableVertexCount(i)
          : 0;
        const positions = core.getDrawableVertexPositions
          ? core.getDrawableVertexPositions(i)
          : null;
        if (!positions || !vertices) continue;
        for (let j = 0; j < vertices * 2; j += 2) {
          const x = (positions[j] + 1) * 0.5 * width;
          const y = (1 - positions[j + 1]) * 0.5 * height;
          if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
          if (x < minX) minX = x;
          if (x > maxX) maxX = x;
          if (y < minY) minY = y;
          if (y > maxY) maxY = y;
        }
      }
      const w = Math.min(width, Math.max(0, maxX)) - Math.min(width, Math.max(0, minX));
      const h = Math.min(height, Math.max(0, maxY)) - Math.min(height, Math.max(0, minY));
      if (!Number.isFinite(w) || !Number.isFinite(h) || w < width * 0.05 || h < height * 0.05) {
        return fallback;
      }
      return {
        x: Math.min(width, Math.max(0, minX)),
        y: Math.min(height, Math.max(0, minY)),
        w,
        h,
      };
    } catch (_) {
      return fallback;
    }
  }

  function lipParams(model) {
    const settings = (model.internalModel && model.internalModel.settings) || {};
    const groups = settings.groups || [];
    const lip = groups.find(
      (group) => String((group && group.Name) || "").toLowerCase() === "lipsync"
    );
    return (lip && lip.Ids ? lip.Ids : []).map(String);
  }

  window.loadLive2DModel = async function (canvas, modelUrl, options) {
    const opts = typeof options === "string" ? { coreUrl: options } : options || {};
    window.__mikoLive2D = { status: "loading", model: modelUrl };
    try {
      if (opts.coreUrl) await loadScript(opts.coreUrl);
      if (!window.Live2DCubismCore) {
        throw new Error(
          "Cubism Core ausente: coloque live2dcubismcore.min.js em ui/vendor/"
        );
      }
      await loadFirst("/static/vendor/pixi.min.js", CDN.pixi);
      await loadFirst("/static/vendor/cubism4.min.js", CDN.display);
      if (!window.PIXI || !window.PIXI.live2d) {
        throw new Error("pixi-live2d-display não carregou");
      }

      const mobile =
        /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "") ||
        (navigator.maxTouchPoints || 0) > 1;
      const app = new PIXI.Application({
        view: canvas,
        width: Math.max(1, Math.round(canvas.clientWidth || 300)),
        height: Math.max(1, Math.round(canvas.clientHeight || 200)),
        transparent: true,
        backgroundAlpha: 0,
        autoDensity: true,
        resolution: Math.min(window.devicePixelRatio || 1, mobile ? 1.5 : 2),
        antialias: true,
      });

      const model = await PIXI.live2d.Live2DModel.from(modelUrl, { autoInteract: false });
      // O container permite balançar o modelo no ritmo da música com pivô na base.
      const musicRoot = new PIXI.Container();
      musicRoot.addChild(model);
      app.stage.addChild(musicRoot);
      let pivotPoint = { x: 0, y: 0 };

      const focus = opts.focus === "full" ? "full" : "face";
      const content = contentBox(model);
      const framing = {
        zoom: clamp(Number(opts.zoom) || 1, 1, 6),
        offsetX: clamp(Number(opts.offsetX) || 0, -0.5, 0.5),
        offsetY: clamp(Number(opts.offsetY) || 0, -0.5, 0.9),
      };

      let fitted = { w: 0, h: 0 };
      function fit() {
        const w = app.screen.width;
        const h = app.screen.height;
        const base = Math.min(w / content.w, h / content.h) * 0.96;
        const scale = base * framing.zoom;
        const drawW = content.w * scale;
        const drawH = content.h * scale;
        model.scale.set(scale);
        model.x =
          (w - drawW) / 2 - content.x * scale + framing.offsetX * w;
        if (focus === "face") {
          // Ancora o topo (cabeça) e deixa o corpo ser cortado embaixo.
          model.y = h * 0.02 + framing.offsetY * h - content.y * scale;
        } else {
          model.y =
            h - drawH - Math.max(2, h * 0.01) -
            content.y * scale + framing.offsetY * h;
        }
        pivotPoint = { x: w * 0.5, y: h * 1.02 };
        musicRoot.pivot.set(pivotPoint.x, pivotPoint.y);
        musicRoot.position.set(pivotPoint.x, pivotPoint.y);
        fitted = { w, h };
      }
      function refreshSize() {
        const rect = canvas.getBoundingClientRect();
        if (rect.width < 1 || rect.height < 1) return;
        const w = Math.max(1, Math.round(rect.width));
        const h = Math.max(1, Math.round(rect.height));
        if (w !== app.screen.width || h !== app.screen.height) {
          app.renderer.resize(w, h);
        }
        fit();
      }
      refreshSize();
      window.addEventListener("resize", refreshSize);
      const sizeObserver =
        typeof ResizeObserver !== "undefined"
          ? new ResizeObserver(() => refreshSize())
          : null;
      if (sizeObserver) sizeObserver.observe(canvas);

      // Boca: usa o grupo LipSync do modelo e cai para ParamMouthOpenY.
      const core = model.internalModel.coreModel;
      const lip = lipParams(model);
      const mouthDetected = lip.length > 0;
      const mouthParam =
        lip.find((id) => /open/i.test(id)) || lip[0] || "ParamMouthOpenY";
      const formParam =
        lip.find((id) => /form/i.test(id)) ||
        (lip.length ? null : "ParamMouthForm");
      const mouthGain = clamp(Number(opts.mouthGain) || 1.7, 0.5, 3);

      const setParam = (id, value) => {
        if (!id) return;
        try {
          core.setParameterValueById(id, value);
        } catch (_) {
          /* parâmetros variam por modelo */
        }
      };

      // A boca é aplicada no ticker do Pixi, depois das motions, para que
      // nenhuma animação abra a boca quando não há áudio tocando.
      let presence = "idle";
      let emotion = "neutral";
      let voiceEmotion = "neutral";
      let mouthLevel = 0;
      let testUntil = 0;
      let expressionTimer = null;
      let lastExpression = null;
      let musicActive = false;
      let musicWeight = 0;
      let musicBpm = 0;
      let musicEnergy = 0;
      let musicMood = "neutral";
      let musicConfidence = 0;
      let musicBeatPhase = 0;
      let musicBeatAt = 0;
      let lastMusicTs = performance.now();
      const mouthPriority =
        (window.PIXI && PIXI.UPDATE_PRIORITY && PIXI.UPDATE_PRIORITY.LOW) ?? 0;

      const applyMouth = () => {
        const now = performance.now();
        let open = 0;
        if (now < testUntil) {
          open = 0.15 + 0.85 * Math.abs(Math.sin((testUntil - now) / 180));
        } else if (presence === "talking") {
          open = Math.min(1, mouthLevel * mouthGain);
        }
        setParam(mouthParam, open);
        if (formParam) {
          const form = presence === "talking" ? 0.4 - Math.min(1, mouthLevel) * 0.5 : 0.4;
          setParam(formParam, form);
        }
      };
      app.ticker.add(applyMouth, null, mouthPriority);

      const names = expressionNames(model);
      const map = opts.expressions || {};

      function expressionFor(nextMood) {
        const mapped = map[nextMood];
        if (mapped && names.includes(mapped)) return mapped;
        if (names.includes(nextMood)) return nextMood;
        const index = MOOD_ORDER.indexOf(nextMood);
        if (index >= 0 && names[index]) return names[index];
        return null;
      }

      // O pixi-live2d-display indexa as expressões por número; o nome vem do
      // .model3.json. Convertemos o nome para o índice antes de chamar.
      function applyExpression(name) {
        const index = names.indexOf(name);
        if (index < 0) return false;
        try {
          model.expression(index);
          return true;
        } catch (_) {
          return false;
        }
      }

      function resetExpression() {
        try {
          const manager = model.internalModel.motionManager.expressionManager;
          if (manager && typeof manager.resetExpression === "function") {
            manager.resetExpression();
          }
        } catch (_) {
          /* modelos sem expressão */
        }
      }

      function musicInfo() {
        return {
          active: musicActive,
          weight: musicWeight,
          bpm: musicBpm,
          energy: musicEnergy,
          mood: musicMood,
          confidence: musicConfidence,
        };
      }

      function snapshot() {
        return {
          mouthParam,
          formParam,
          mouthDetected,
          expressions: names.slice(),
          expression: lastExpression,
          emotion,
          presence,
          mood: presence,
          framing: { ...framing },
          music: musicInfo(),
        };
      }

      function desiredEmotion() {
        if (presence === "talking" || voiceEmotion !== "neutral") return voiceEmotion;
        if (musicWeight >= 0.5 && presence !== "thinking") return musicMood;
        return "neutral";
      }

      function syncEmotion() {
        const target = desiredEmotion();
        if (target !== emotion) applyEmotion(target);
      }

      // Balanço suave no ritmo detectado + expressão de música quando ociosa.
      const applyMusic = () => {
        const now = performance.now();
        const dt = Math.min(0.25, Math.max(0, (now - lastMusicTs) / 1000));
        lastMusicTs = now;
        const target = musicActive
          ? presence === "talking"
            ? 0
            : presence === "thinking"
              ? 0.35
              : 1
          : 0;
        musicWeight += (target - musicWeight) * Math.min(1, dt * 3.2);
        if (musicWeight < 0.002) musicWeight = 0;
        const bpm = musicBpm > 0 ? musicBpm : 96;
        const beatNorm =
          musicBeatPhase + Math.max(0, now / 1000 - musicBeatAt) * (bpm / 60);
        const phase = beatNorm * Math.PI * 2;
        const beatWave = Math.sin(phase);
        const amplitude = Math.min(1, 0.35 + musicEnergy * 0.9);
        const sway =
          musicWeight * (0.025 + 0.022 * musicEnergy) * amplitude * beatWave;
        const bob =
          musicWeight *
          Math.pow(Math.max(0, Math.sin(phase)), 2) *
          (0.002 + 0.007 * musicEnergy) *
          app.screen.height;
        musicRoot.pivot.set(pivotPoint.x, pivotPoint.y);
        musicRoot.position.set(
          pivotPoint.x + musicWeight * 0.0035 * app.screen.width * beatWave,
          pivotPoint.y + bob
        );
        musicRoot.rotation = sway;
        const targetEmotion = desiredEmotion();
        if (targetEmotion !== emotion) applyEmotion(targetEmotion);
      };
      app.ticker.add(applyMusic, null, mouthPriority);

      function updateInfo() {
        if (window.__mikoLive2D) window.__mikoLive2D.info = snapshot();
      }

      // O PIXI redimensiona o renderer de forma assíncrona (resizeTo/ResizeObserver),
      // então refazemos o encaixe quando o tamanho da tela muda de verdade.
      const onTick = () => {
        if (app.screen.width !== fitted.w || app.screen.height !== fitted.h) fit();
      };
      app.ticker.add(onTick);

      const onVisibility = () => {
        if (document.hidden) app.ticker.stop();
        else app.ticker.start();
      };
      document.addEventListener("visibilitychange", onVisibility);

      try {
        model.motion("idle");
      } catch (_) {
        /* alguns modelos não têm motion "idle" */
      }

      window.__mikoLive2D = {
        status: "ready",
        model: modelUrl,
        width: model.width,
        height: model.height,
        motions: Object.keys((model.internalModel.motionManager.definitions) || {}),
        info: snapshot(),
        app,
        model,
      };

      function applyEmotion(next) {
        const value = next || "neutral";
        if (expressionTimer) {
          clearInterval(expressionTimer);
          expressionTimer = null;
        }
        if (value === emotion) {
          updateInfo();
          return;
        }
        emotion = value;
        resetExpression();
        if (emotion === "neutral") {
          lastExpression = null;
        } else {
          const name = expressionFor(emotion);
          if (name && applyExpression(name)) lastExpression = name;
          else lastExpression = null;
        }
        updateInfo();
      }

      return {
        setLevel(value) {
          mouthLevel = Math.max(0, Math.min(1, Number(value) || 0));
        },
        setPresence(next) {
          presence = next || "idle";
          syncEmotion();
          updateInfo();
        },
        setEmotion(next) {
          voiceEmotion = next || "neutral";
          syncEmotion();
        },
        setMusic(state) {
          const next = state || {};
          const wasActive = musicActive;
          musicActive = Boolean(next.active);
          musicBpm = Number(next.bpm) || 0;
          musicEnergy = Math.max(0, Math.min(1, Number(next.energy) || 0));
          musicConfidence = Math.max(0, Math.min(1, Number(next.confidence) || 0));
          if (musicActive) {
            musicMood = next.mood === "relaxed" ? "relaxed" : "happy";
            musicBeatPhase = Math.max(0, Math.min(1, Number(next.beat_phase) || 0));
            musicBeatAt = performance.now() / 1000;
          }
          if (!wasActive && musicActive) lastMusicTs = performance.now();
          syncEmotion();
          updateInfo();
        },
        musicInfo() {
          return musicInfo();
        },
        refreshSize() {
          refreshSize();
        },
        // Compatibilidade com chamadas antigas.
        setMood(next) {
          const value = next || "idle";
          if (["happy", "sad", "angry", "surprised", "relaxed"].includes(value)) {
            voiceEmotion = value;
            applyEmotion(value);
          } else if (value === "idle") {
            presence = "idle";
            voiceEmotion = "neutral";
            applyEmotion("neutral");
          } else {
            presence = value === "talking" ? "talking" : value;
            syncEmotion();
            updateInfo();
          }
        },
        setFraming(next) {
          if (next) {
            if (next.zoom != null) framing.zoom = clamp(Number(next.zoom) || 1, 1, 6);
            if (next.offsetX != null) {
              framing.offsetX = clamp(Number(next.offsetX) || 0, -0.5, 0.5);
            }
            if (next.offsetY != null) {
              framing.offsetY = clamp(Number(next.offsetY) || 0, -0.5, 0.9);
            }
            fit();
            updateInfo();
          }
          return { ...framing };
        },
        testMouth(ms) {
          testUntil = performance.now() + Math.max(300, Number(ms) || 2200);
          return true;
        },
        testExpressions() {
          if (!names.length) return false;
          if (expressionTimer) clearInterval(expressionTimer);
          let index = 0;
          const step = () => {
            if (index >= names.length) {
              clearInterval(expressionTimer);
              expressionTimer = null;
              lastExpression = null;
              emotion = "neutral";
              resetExpression();
              updateInfo();
              return;
            }
            if (applyExpression(names[index])) lastExpression = names[index];
            index += 1;
            updateInfo();
          };
          step();
          expressionTimer = setInterval(step, 850);
          return true;
        },
        info() {
          return snapshot();
        },
        destroy() {
          window.removeEventListener("resize", refreshSize);
          if (sizeObserver) sizeObserver.disconnect();
          document.removeEventListener("visibilitychange", onVisibility);
          if (expressionTimer) clearInterval(expressionTimer);
          expressionTimer = null;
          app.ticker.remove(onTick);
          app.ticker.remove(applyMouth);
          app.ticker.remove(applyMusic);
          app.destroy(true, { children: true });
        },
      };
    } catch (err) {
      window.__mikoLive2D = { status: "error", error: String(err), model: modelUrl };
      throw err;
    }
  };
})();
