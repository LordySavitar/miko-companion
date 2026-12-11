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

  function createCamera({ video, maxSide = 768, quality = 0.72 }) {
    let stream = null;
    let active = false;

    function supported() {
      return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    }

    async function start() {
      if (active) return true;
      if (!supported()) throw new Error("este navegador não expõe a câmera");
      stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: "user",
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      });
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

    function snapshot() {
      if (!active || !video.videoWidth || !video.videoHeight) return null;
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
      return {
        data: canvas.toDataURL("image/jpeg", quality),
        hash: averageHash(canvas),
        width,
        height,
      };
    }

    return {
      start,
      stop,
      snapshot,
      supported,
      get active() {
        return active;
      },
    };
  }

  window.createCamera = createCamera;
  window.hammingDistance = hamming;
})();
