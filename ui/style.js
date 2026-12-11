/* Miko — personalidade: tom, tamanho, emojis, voz e prévia ao vivo. */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const el = {
    dialog: $("#styleDialog"),
    tone: $("#styleTone"),
    verbosity: $("#styleVerbosity"),
    emojis: $("#styleEmojis"),
    formality: $("#styleFormality"),
    pace: $("#stylePace"),
    humor: $("#styleHumor"),
    humorLabel: $("#styleHumorLabel"),
    nickname: $("#styleNickname"),
    avoid: $("#styleAvoid"),
    preview: $("#stylePreview"),
    save: $("#styleSave"),
    importButton: $("#styleImport"),
    reset: $("#styleReset"),
    summary: $("#styleSummary"),
  };
  if (!el.dialog) return;

  const HUMOR_LABEL = ["sem piadas", "humor leve", "pode brincar mais"];
  let timer = null;

  function notify(text, kind) {
    if (typeof window.mikoNotice === "function") window.mikoNotice(text, kind);
  }

  function draft() {
    return {
      tone: el.tone.value,
      verbosity: el.verbosity.value,
      emojis: el.emojis.value,
      formality: el.formality.value,
      pace: el.pace.value,
      humor: Number(el.humor.value) || 0,
      nickname: el.nickname.value.trim(),
      avoid: el.avoid.value
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
    };
  }

  function fill(profile) {
    if (!profile) return;
    el.tone.value = profile.tone || "calmo";
    el.verbosity.value = profile.verbosity || "media";
    el.emojis.value = profile.emojis || "poucos";
    el.formality.value = profile.formality || "informal";
    el.pace.value = profile.pace || "normal";
    el.humor.value = String(profile.humor ?? 1);
    el.nickname.value = profile.nickname || "";
    el.avoid.value = (profile.avoid || []).join(", ");
    updateHumorLabel();
    if (el.summary && profile.summary) el.summary.textContent = profile.summary;
  }

  function updateHumorLabel() {
    el.humorLabel.textContent = HUMOR_LABEL[Number(el.humor.value)] || HUMOR_LABEL[1];
  }

  function renderSamples(samples) {
    if (!samples) return;
    el.preview.innerHTML = "";
    const labels = {
      greeting: "Saudação",
      offline: "Modo local",
      empathy: "Quando você está mal",
    };
    for (const key of ["greeting", "offline", "empathy"]) {
      if (!samples[key]) continue;
      const card = document.createElement("div");
      card.className = "style-sample";
      const label = document.createElement("span");
      label.className = "style-sample-label";
      label.textContent = labels[key] || key;
      const text = document.createElement("p");
      text.textContent = samples[key];
      card.append(label, text);
      el.preview.appendChild(card);
    }
  }

  async function requestPreview() {
    try {
      const response = await fetch("/api/style/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(draft()),
      });
      if (!response.ok) return;
      renderSamples((await response.json()).samples);
    } catch (_) {
      /* prévia é opcional */
    }
  }

  function schedulePreview() {
    if (timer) window.clearTimeout(timer);
    timer = window.setTimeout(requestPreview, 200);
  }

  async function load() {
    try {
      const response = await fetch("/api/style");
      if (!response.ok) return;
      const data = await response.json();
      fill(data.profile);
      renderSamples(data.samples);
    } catch (_) {
      notify("Não consegui carregar a personalidade.", "error");
    }
  }

  async function save() {
    el.save.disabled = true;
    try {
      const response = await fetch("/api/style", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(draft()),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      fill(data.profile);
      renderSamples(data.samples);
      notify("Personalidade salva: " + (data.summary || ""));
      if (typeof window.mikoRefreshConfig === "function") window.mikoRefreshConfig();
    } catch (err) {
      notify("Não consegui salvar: " + err.message, "error");
    } finally {
      el.save.disabled = false;
    }
  }

  async function importLearnings() {
    try {
      const response = await fetch("/api/style/import", { method: "POST" });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      fill(data.profile);
      renderSamples(data.samples);
      const changed = (data.changed || []).length;
      notify(
        changed
          ? "Importei " + changed + " ajuste(s) dos seus aprendizados."
          : "Nada novo para importar dos aprendizados."
      );
      if (typeof window.mikoRefreshConfig === "function") window.mikoRefreshConfig();
    } catch (err) {
      notify("Não consegui importar: " + err.message, "error");
    }
  }

  async function reset() {
    if (!window.confirm("Voltar a personalidade ao padrão?")) return;
    try {
      const response = await fetch("/api/style/reset", { method: "POST" });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      fill(data.profile);
      renderSamples(data.samples);
      notify("Personalidade restaurada ao padrão.");
      if (typeof window.mikoRefreshConfig === "function") window.mikoRefreshConfig();
    } catch (err) {
      notify("Não consegui restaurar: " + err.message, "error");
    }
  }

  function open() {
    if (!el.dialog.open) el.dialog.showModal();
    load();
  }

  el.humor.addEventListener("input", () => {
    updateHumorLabel();
    schedulePreview();
  });
  for (const control of [
    el.tone,
    el.verbosity,
    el.emojis,
    el.formality,
    el.pace,
    el.nickname,
    el.avoid,
  ]) {
    control.addEventListener("change", schedulePreview);
    control.addEventListener("input", schedulePreview);
  }
  el.save.addEventListener("click", save);
  el.importButton.addEventListener("click", importLearnings);
  el.reset.addEventListener("click", reset);

  window.mikoStyle = { open, refresh: load };
})();
