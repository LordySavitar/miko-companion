/* Miko — câmera: quadros para a visão da Miko. Nada é gravado. */
(function () {
  "use strict";

  const HASH_SIZE = 8;

  function hamming(a, b) {
    if (!a || !b || a.length !== b.length) return 64;
    let distance = 0;
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) distance++;
    return distance;
  }

  function averageHash(canvas) {
    const small = document.createElement("canvas");
    small.width = HASH_SIZE;
    small.height = HASH_SIZE;
    const ctx = small.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(canvas, 0, 0, HASH_SIZE, HASH_SIZE);
    const { data } = ctx.getImageData(0, 0, HASH_SIZE, HASH_SIZE);
    const gray = [];
    let sum = 0;
    for (let i = 0; i < data.length; i += 4) {
      const value = data[i] * 0.299 + data[i + 1] * 0.587 + data[i + 2] * 0.114;
      gray.push(value);
      sum += value;
    }
    const mean = sum / gray.length;
    let bits = "";
    for (const value of gray) bits += value >= mean ? "1" : "0";
    return bits;
  }

  function isMobile() {
    const ua = navigator.userAgent || "";
    return (
      /Android|iPhone|iPad|iPod/i.test(ua) ||
      (/Macintosh/i.test(ua) && (navigator.maxTouchPoints || 0) > 1)
    );
  }

  function createCamera({ video, maxSide = 768, quality = 0.72 }) {
    let stream = null;
    let active = false;
    let facing = isMobile() ? "environment" : "user";
    let lastFrameAt = 0;

    function supported() {
      return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    }

    async function start() {
      if (active) return true;
      if (!supported()) throw new Error("este navegador não expõe a câmera");
      const attempts = [facing, facing === "environment" ? "user" : "environment"];
      let lastError = null;
      for (const mode of attempts) {
        try {
          stream = await navigator.mediaDevices.getUserMedia({
            video: {
              facingMode: { ideal: mode },
              width: { ideal: 1280 },
              height: { ideal: 720 },
            },
            audio: false,
          });
          facing = mode;
          break;
        } catch (err) {
          lastError = err;
          stream = null;
        }
      }
      if (!stream) throw lastError || new Error("não consegui abrir a câmera");
      video.srcObject = stream;
      video.muted = true;
      video.playsInline = true;
      try {
        await video.play();
      } catch (_) {
        /* alguns navegadores só tocam depois do primeiro quadro */
      }
      if (!video.videoWidth) {
        await new Promise((resolve) => {
          let done = false;
          const finish = () => {
            if (done) return;
            done = true;
            video.removeEventListener("loadedmetadata", finish);
            resolve();
          };
          video.addEventListener("loadedmetadata", finish);
          setTimeout(finish, 1600);
        });
      }
      active = true;
      return true;
    }

    function stop() {
      if (stream) {
        for (const track of stream.getTracks()) track.stop();
        stream = null;
      }
      try {
        video.pause();
      } catch (_) {
        /* já parado */
      }
      video.srcObject = null;
      active = false;
    }

    async function flip() {
      const wasActive = active;
      if (wasActive) stop();
      facing = facing === "environment" ? "user" : "environment";
      if (wasActive) {
        try {
          await start();
        } catch (_) {
          /* mantém a câmera parada; o usuário pode tentar de novo */
        }
      }
      return facing;
    }

    function waitForFrame(timeout = 1600) {
      return new Promise((resolve) => {
        if (!active || !video || video.readyState < 2) {
          resolve(false);
          return;
        }
        if (video.paused) {
          resolve(false);
          return;
        }
        const startedAt = Number(video.currentTime) || 0;
        let done = false;
        let timer = null;
        let callbackId = null;
        const finish = (ok) => {
          if (done) return;
          done = true;
          if (timer) clearTimeout(timer);
          if (callbackId !== null && video.cancelVideoFrameCallback) {
            try {
              video.cancelVideoFrameCallback(callbackId);
            } catch (_) {
              /* callback já executou */
            }
          }
          resolve(!!ok);
        };
        if (video.requestVideoFrameCallback) {
          callbackId = video.requestVideoFrameCallback(() => finish(true));
        }
        timer = setTimeout(() => {
          finish((Number(video.currentTime) || 0) !== startedAt);
        }, timeout);
        if (!video.requestVideoFrameCallback) {
          const tick = () => {
            if (done) return;
            if ((Number(video.currentTime) || 0) !== startedAt) {
              finish(true);
              return;
            }
            setTimeout(tick, 80);
          };
          tick();
        }
      });
    }

    function snapshot() {
      if (!active || !video.videoWidth || !video.videoHeight) return null;
      if (video.readyState < 2 || video.paused) return null;
      const scale = Math.min(
        1,
        maxSide / Math.max(video.videoWidth, video.videoHeight)
      );
      const width = Math.max(1, Math.round(video.videoWidth * scale));
      const height = Math.max(1, Math.round(video.videoHeight * scale));
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(video, 0, 0, width, height);
      lastFrameAt = Number(video.currentTime) || 0;
      return {
        data: canvas.toDataURL("image/jpeg", quality),
        hash: averageHash(canvas),
        width,
        height,
        frameTime: lastFrameAt,
        facing,
      };
    }

    return {
      start,
      stop,
      flip,
      waitForFrame,
      snapshot,
      supported,
      get active() {
        return active;
      },
      get facing() {
        return facing;
      },
    };
  }

  window.createCamera = createCamera;
  window.hammingDistance = hamming;
})();
