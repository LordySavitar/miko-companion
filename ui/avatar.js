/* Avatar canvas embutido: bonequinha estilizada que reage à voz.
   Serve de fallback quando não há um modelo Live2D configurado. */
(function () {
  "use strict";

  const SKIN = "#ffe4d6";
  const SKIN_SHADE = "#f4c8b8";
  const HAIR_1 = "#6d3fa8";
  const HAIR_2 = "#b06ad4";
  const HAIR_3 = "#e08ad0";
  const EYE_1 = "#7c3aed";
  const EYE_2 = "#f472b6";
  const OUTFIT_1 = "#241a3c";
  const OUTFIT_2 = "#3a2a5e";

  function createDollAvatar(canvas) {
    const ctx = canvas.getContext("2d", { alpha: true });
    let w = 0, h = 0, dpr = 1;
    let t = 0, last = 0;
    let level = 0, targetLevel = 0;
    let presence = "idle";
    let emotion = "neutral";
    let musicActive = false;
    let musicWeight = 0;
    let musicBpm = 0;
    let musicEnergy = 0;
    let musicMood = "neutral";
    let musicBeatPhase = 0;
    let musicBeatAt = 0;
    let blink = 0, blinkTimer = 2 + Math.random() * 3;
    let look = { x: 0, y: 0 };

    const particles = Array.from({ length: 26 }, () => ({
      x: Math.random(),
      y: Math.random(),
      r: 0.6 + Math.random() * 1.8,
      v: 0.006 + Math.random() * 0.014,
      p: Math.random() * Math.PI * 2,
    }));

    function resize() {
      const rect = canvas.getBoundingClientRect();
      w = Math.max(240, rect.width);
      h = Math.max(240, rect.height);
      dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function drawBackground() {
      const g = ctx.createLinearGradient(0, 0, 0, h);
      g.addColorStop(0, "#1b1230");
      g.addColorStop(1, "#0d0918");
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, w, h);

      const glow = ctx.createRadialGradient(w * 0.5, h * 0.38, 10, w * 0.5, h * 0.38, w * 0.6);
      glow.addColorStop(0, "rgba(154, 84, 255, .30)");
      glow.addColorStop(0.6, "rgba(120, 40, 160, .10)");
      glow.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, w, h);

      for (const p of particles) {
        const a = 0.15 + 0.45 * (0.5 + 0.5 * Math.sin(t * 0.8 + p.p));
        ctx.globalAlpha = a;
        ctx.fillStyle = p.r > 1.6 ? "#f0abfc" : "#c4b5fd";
        ctx.beginPath();
        ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }

    function headPath(s, R) {
      ctx.beginPath();
      ctx.ellipse(0, 0, R * 0.86, R, 0, 0, Math.PI * 2);
    }

    function drawCharacter(dt) {
      const s = Math.min(w / 520, h / 640);
      const cx = w / 2;
      const cy = h * 0.54;
      const R = 118 * s;
      const musicBpmSafe = musicBpm > 0 ? musicBpm : 96;
      const nowSec = performance.now() / 1000;
      const beat =
        musicBeatPhase +
        Math.max(0, nowSec - musicBeatAt) * (musicBpmSafe / 60);
      const beatWave = Math.sin(beat * Math.PI * 2);
      const musicBob =
        musicWeight *
        Math.pow(Math.max(0, Math.sin(beat * Math.PI * 2)), 2) *
        (1.8 + 5.2 * musicEnergy) *
        s;
      const bob =
        Math.sin(t * 1.4) * 3 * s +
        (presence === "talking" ? Math.sin(t * 9) * 1.2 * s : 0) +
        musicBob;
      const swayAngle = musicWeight * (0.028 + 0.022 * musicEnergy) * beatWave;
      const swayX = musicWeight * 3.5 * s * beatWave;

      ctx.save();
      ctx.translate(cx + swayX, cy + bob);
      ctx.rotate(swayAngle);

      // aura
      const auraA = 0.12 + level * 0.35 + (presence === "thinking" ? 0.15 : 0);
      const aura = ctx.createRadialGradient(0, R * 0.1, R * 0.2, 0, R * 0.1, R * 2.1);
      aura.addColorStop(0, `rgba(244, 114, 182, ${auraA * 0.5})`);
      aura.addColorStop(1, "rgba(244, 114, 182, 0)");
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(0, R * 0.1, R * 2.1, 0, Math.PI * 2);
      ctx.fill();

      // cabelo de trás
      ctx.fillStyle = HAIR_1;
      ctx.beginPath();
      ctx.ellipse(0, R * 0.12, R * 1.24, R * 1.42, 0, 0, Math.PI * 2);
      ctx.fill();

      // corpo / ombros
      const body = ctx.createLinearGradient(0, R * 1.1, 0, R * 2.4);
      body.addColorStop(0, OUTFIT_2);
      body.addColorStop(1, OUTFIT_1);
      ctx.fillStyle = body;
      ctx.beginPath();
      ctx.ellipse(0, R * 2.0, R * 1.08, R * 0.95, 0, Math.PI, Math.PI * 2);
      ctx.fill();

      // gola
      ctx.strokeStyle = "#8b5cf6";
      ctx.lineWidth = 3 * s;
      ctx.beginPath();
      ctx.moveTo(-R * 0.34, R * 1.2);
      ctx.quadraticCurveTo(0, R * 1.5, R * 0.34, R * 1.2);
      ctx.stroke();

      // pescoço
      ctx.fillStyle = SKIN_SHADE;
      ctx.fillRect(-R * 0.22, R * 0.72, R * 0.44, R * 0.6);

      // orelhas
      ctx.fillStyle = SKIN;
      for (const side of [-1, 1]) {
        ctx.beginPath();
        ctx.ellipse(side * R * 0.84, R * 0.06, R * 0.16, R * 0.22, 0, 0, Math.PI * 2);
        ctx.fill();
      }

      // rosto
      const face = ctx.createLinearGradient(0, -R, 0, R);
      face.addColorStop(0, "#fff1e8");
      face.addColorStop(1, SKIN);
      headPath(s, R);
      ctx.fillStyle = face;
      ctx.fill();

      // bochechas
      ctx.globalAlpha =
        0.35 +
        (emotion === "happy" ? 0.2 : 0) +
        (musicMood === "happy" ? musicWeight * 0.2 : musicWeight * 0.06);
      ctx.fillStyle = "#fb7185";
      for (const side of [-1, 1]) {
        ctx.beginPath();
        ctx.ellipse(side * R * 0.52, R * 0.38, R * 0.17, R * 0.1, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;

      // olhos
      const blinkOpen = Math.max(0.08, 1 - blink);
      const eyeScale =
        (presence === "listening" ? 1.08 : 1) +
        (musicMood === "happy" ? musicWeight * 0.03 : 0);
      const eyeY = R * 0.08;
      const eyeX = R * 0.36;
      const eyeW = R * 0.27;
      const eyeH = R * 0.3 * blinkOpen * eyeScale;

      for (const side of [-1, 1]) {
        // esclera
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.ellipse(side * eyeX, eyeY, eyeW, eyeH, 0, 0, Math.PI * 2);
        ctx.fill();

        if (blinkOpen > 0.25) {
          // íris
          const iris = ctx.createLinearGradient(
            side * eyeX - eyeW, eyeY - eyeH, side * eyeX + eyeW, eyeY + eyeH
          );
          iris.addColorStop(0, EYE_1);
          iris.addColorStop(1, EYE_2);
          ctx.fillStyle = iris;
          ctx.beginPath();
          ctx.ellipse(
            side * eyeX + look.x * R * 0.05,
            eyeY + look.y * R * 0.04,
            eyeW * 0.72,
            eyeH * 0.8,
            0, 0, Math.PI * 2
          );
          ctx.fill();

          // pupila
          ctx.fillStyle = "#1b0f2e";
          ctx.beginPath();
          ctx.ellipse(
            side * eyeX + look.x * R * 0.05,
            eyeY + look.y * R * 0.04,
            eyeW * 0.3,
            eyeH * 0.42,
            0, 0, Math.PI * 2
          );
          ctx.fill();

          // brilho
          ctx.fillStyle = "rgba(255,255,255,.9)";
          ctx.beginPath();
          ctx.arc(side * eyeX - eyeW * 0.28, eyeY - eyeH * 0.3, R * 0.055, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // sobrancelhas
      ctx.strokeStyle = HAIR_1;
      ctx.lineWidth = 3.2 * s;
      ctx.lineCap = "round";
      for (const side of [-1, 1]) {
        const lift =
          emotion === "sad"
            ? -R * 0.02
            : emotion === "surprised"
              ? R * 0.05
              : musicMood === "happy"
                ? R * 0.012 * musicWeight
                : 0;
        ctx.beginPath();
        ctx.moveTo(side * eyeX - R * 0.16, -R * 0.24 + lift);
        ctx.quadraticCurveTo(side * eyeX, -R * 0.3 + lift, side * eyeX + R * 0.16, -R * 0.25 + lift);
        ctx.stroke();
      }

      // nariz
      ctx.fillStyle = SKIN_SHADE;
      ctx.beginPath();
      ctx.ellipse(0, R * 0.3, R * 0.035, R * 0.025, 0, 0, Math.PI * 2);
      ctx.fill();

      // boca
      const open = Math.max(0, Math.min(1, level * 1.5));
      ctx.fillStyle = "#c2416b";
      ctx.strokeStyle = "#c2416b";
      ctx.lineWidth = 2.6 * s;
      if (open > 0.06) {
        const mh = R * (0.04 + open * 0.16);
        ctx.beginPath();
        ctx.ellipse(0, R * 0.52, R * 0.13 * (0.8 + open * 0.4), mh, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "#7f1d3a";
        ctx.beginPath();
        ctx.ellipse(0, R * 0.52 + mh * 0.25, R * 0.08, mh * 0.45, 0, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.beginPath();
        const baseSmile =
          emotion === "happy" ? 0.1 : emotion === "sad" ? -0.04 : 0.04;
        const musicSmile =
          musicMood === "happy" ? 0.075 * musicWeight : 0.035 * musicWeight;
        const smile = baseSmile + musicSmile;
        ctx.moveTo(-R * 0.12, R * 0.52);
        ctx.quadraticCurveTo(0, R * (0.52 + smile), R * 0.12, R * 0.52);
        ctx.stroke();
      }

      // franja
      const hair = ctx.createLinearGradient(-R, -R, R, R * 0.4);
      hair.addColorStop(0, HAIR_2);
      hair.addColorStop(1, HAIR_3);
      ctx.fillStyle = hair;
      ctx.beginPath();
      ctx.moveTo(-R * 0.92, -R * 0.12);
      ctx.quadraticCurveTo(-R * 0.95, -R * 1.05, 0, -R * 1.08);
      ctx.quadraticCurveTo(R * 0.95, -R * 1.05, R * 0.92, -R * 0.12);
      ctx.quadraticCurveTo(R * 0.62, -R * 0.52, R * 0.3, -R * 0.34);
      ctx.quadraticCurveTo(R * 0.05, -R * 0.62, -R * 0.24, -R * 0.4);
      ctx.quadraticCurveTo(-R * 0.55, -R * 0.62, -R * 0.92, -R * 0.12);
      ctx.fill();

      // mechas laterais
      for (const side of [-1, 1]) {
        ctx.fillStyle = HAIR_2;
        ctx.beginPath();
        ctx.moveTo(side * R * 0.84, -R * 0.3);
        ctx.quadraticCurveTo(side * R * 1.1, R * 0.5, side * R * 0.78, R * 1.05);
        ctx.quadraticCurveTo(side * R * 0.62, R * 0.4, side * R * 0.68, -R * 0.25);
        ctx.fill();
      }

      // presilha
      ctx.fillStyle = "#fbbf24";
      ctx.beginPath();
      ctx.arc(-R * 0.66, -R * 0.46, R * 0.1, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#fef3c7";
      ctx.beginPath();
      ctx.arc(-R * 0.69, -R * 0.49, R * 0.035, 0, Math.PI * 2);
      ctx.fill();

      ctx.restore();
    }

    function update(dt) {
      t += dt;
      targetLevel = Math.max(0, Math.min(1, targetLevel));
      level += (targetLevel - level) * Math.min(1, dt * 14);
      const musicTarget = musicActive
        ? presence === "talking"
          ? 0
          : presence === "thinking"
            ? 0.35
            : 1
        : 0;
      musicWeight += (musicTarget - musicWeight) * Math.min(1, dt * 3.2);

      blinkTimer -= dt;
      if (blinkTimer <= 0) {
        blink += dt * 9;
        if (blink >= 1) {
          blink = 0;
          blinkTimer = 2.2 + Math.random() * 3.5;
        }
      }

      if (presence === "thinking") {
        look.x += (-0.7 - look.x) * Math.min(1, dt * 3);
        look.y += (-0.8 - look.y) * Math.min(1, dt * 3);
      } else if (presence === "listening") {
        look.x += (0.2 - look.x) * Math.min(1, dt * 6);
        look.y += (-0.2 - look.y) * Math.min(1, dt * 6);
      } else {
        look.x += (0 - look.x) * Math.min(1, dt * 4);
        look.y += (0 - look.y) * Math.min(1, dt * 4);
      }

      for (const p of particles) {
        p.y -= p.v * dt;
        p.x += Math.sin(t * 0.5 + p.p) * 0.0004;
        if (p.y < -0.05) {
          p.y = 1.05;
          p.x = Math.random();
        }
      }
    }

    function frame(ts) {
      raf = requestAnimationFrame(frame);
      if (!last) last = ts;
      const dt = Math.min(0.05, (ts - last) / 1000);
      if (ts - last < 32) return; // ~30 fps, poupa CPU
      last = ts;
      update(dt);
      drawBackground();
      drawCharacter(dt);
    }

    let raf = 0;
    const ro = new ResizeObserver(resize);
    ro.observe(canvas);
    resize();
    raf = requestAnimationFrame(frame);

    return {
      setLevel(v) { targetLevel = v; },
      setPresence(next) { presence = next || "idle"; },
      setEmotion(next) {
        emotion = next || "neutral";
        if (emotion === "surprised") { blink = 0; blinkTimer = 4; }
      },
      setMusic(state) {
        const next = state || {};
        musicActive = Boolean(next.active);
        musicBpm = Number(next.bpm) || 0;
        musicEnergy = Math.max(0, Math.min(1, Number(next.energy) || 0));
        if (musicActive) {
          musicMood = next.mood === "relaxed" ? "relaxed" : "happy";
          musicBeatPhase = Math.max(0, Math.min(1, Number(next.beat_phase) || 0));
          musicBeatAt = performance.now() / 1000;
        }
      },
      musicInfo() {
        return {
          active: musicActive,
          weight: musicWeight,
          bpm: musicBpm,
          energy: musicEnergy,
          mood: musicMood,
        };
      },
      refreshSize() {
        resize();
      },
      // Compatibilidade com chamadas antigas.
      setMood(m) {
        const value = m || "idle";
        if (["happy", "sad", "angry", "surprised", "relaxed"].includes(value)) {
          emotion = value;
          if (value === "surprised") { blink = 0; blinkTimer = 4; }
        } else if (value === "idle") {
          presence = "idle";
          emotion = "neutral";
        } else {
          presence = value;
        }
      },
      destroy() {
        cancelAnimationFrame(raf);
        ro.disconnect();
      },
    };
  }

  window.createDollAvatar = createDollAvatar;
})();
