/* Carregador opcional de Live2D (pixi-live2d-display).
   Usa os arquivos locais de ui/vendor/ e cai para o CDN se faltarem.
   O Cubism Core é proprietário: ele fica em ui/vendor/live2dcubismcore.min.js. */
(function () {
  "use strict";

  const loaded = {};

  const CDN = {
    pixi: "https://cdn.jsdelivr.net/npm/pixi.js@6.5.10/dist/browser/pixi.min.js",
    display: "https://cdn.jsdelivr.net/npm/pixi-live2d-display@0.4.0/dist/cubism4.min.js",
  };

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

  window.loadLive2DModel = async function (canvas, modelUrl, coreUrl) {
    window.__mikoLive2D = { status: "loading", model: modelUrl };
    try {
      if (coreUrl) await loadScript(coreUrl);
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

      const app = new PIXI.Application({
        view: canvas,
        transparent: true,
        backgroundAlpha: 0,
        autoDensity: true,
        resolution: Math.min(window.devicePixelRatio || 1, 2),
        resizeTo: canvas.parentElement,
        antialias: true,
      });

      const model = await PIXI.live2d.Live2DModel.from(modelUrl, { autoInteract: false });
      app.stage.addChild(model);

      let fitted = { w: 0, h: 0 };
      function fit() {
        // O tamanho natural do modelo vem do canvas do .model3.json (ex.: 2400x4500).
        // Lemos o tamanho com escala 1 para a conta não se acumular a cada resize.
        model.scale.set(1);
        const naturalW = model.width || 1;
        const naturalH = model.height || 1;
        const w = app.screen.width;
        const h = app.screen.height;
        const scale = Math.min(w / naturalW, h / naturalH) * 0.96;
        const drawW = naturalW * scale;
        const drawH = naturalH * scale;
        model.scale.set(scale);
        model.x = (w - drawW) / 2;
        model.y = h - drawH - Math.max(2, h * 0.01);
        fitted = { w, h };
      }
      fit();
      window.addEventListener("resize", fit);

      // A boca é aplicada no ticker do Pixi, depois das motions, para que
      // nenhuma animação abra a boca quando não há áudio tocando.
      let mood = "idle";
      let mouthLevel = 0;
      const mouthPriority =
        (window.PIXI && PIXI.UPDATE_PRIORITY && PIXI.UPDATE_PRIORITY.LOW) ?? 0;
      const applyMouth = () => {
        try {
          const core = model.internalModel.coreModel;
          const open = mood === "talking" ? Math.min(1, mouthLevel * 1.7) : 0;
          core.setParameterValueById("ParamMouthOpenY", open);
          core.setParameterValueById(
            "ParamMouthForm",
            mood === "talking" ? 0.4 - Math.min(1, mouthLevel) : 0.4
          );
        } catch (_) {
          /* parâmetros variam por modelo */
        }
      };
      app.ticker.add(applyMouth, null, mouthPriority);

      // O PIXI redimensiona o renderer de forma assíncrona (resizeTo/ResizeObserver),
      // então refazemos o encaixe quando o tamanho da tela muda de verdade.
      const onTick = () => {
        if (app.screen.width !== fitted.w || app.screen.height !== fitted.h) fit();
      };
      app.ticker.add(onTick);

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
        app,
        model,
      };

      return {
        setLevel(value) {
          mouthLevel = Math.max(0, Math.min(1, Number(value) || 0));
        },
        setMood(next) {
          mood = next || "idle";
          try {
            if (mood === "happy") model.expression("happy");
            else if (mood === "sad") model.expression("sad");
          } catch (_) {
            /* silencioso */
          }
        },
        destroy() {
          window.removeEventListener("resize", fit);
          app.ticker.remove(onTick);
          app.ticker.remove(applyMouth);
          app.destroy(true, { children: true });
        },
      };
    } catch (err) {
      window.__mikoLive2D = { status: "error", error: String(err), model: modelUrl };
      throw err;
    }
  };
})();
