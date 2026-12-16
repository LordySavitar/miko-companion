/* Miko — painel do Modo Jogo (ponte local, sessões, ações controladas). */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const el = {
    dialog: $("#gamingDialog"),
    btn: $("#btnGaming"),
    status: $("#gamingStatus"),
    enabled: $("#gamingEnabled"),
    agentPermission: $("#gamingAgentPermission"),
    mode: $("#gamingMode"),
    port: $("#gamingPort"),
    save: $("#gamingSave"),
    bridgeStatus: $("#gamingBridgeStatus"),
    token: $("#gamingToken"),
    tokenCopy: $("#gamingTokenCopy"),
    tokenRotate: $("#gamingTokenRotate"),
    fakeStart: $("#gamingFakeStart"),
    fakeStop: $("#gamingFakeStop"),
    panic: $("#gamingPanic"),
    sessions: $("#gamingSessions"),
    active: $("#gamingActive"),
    pending: $("#gamingPending"),
    feed: $("#gamingFeed"),
    audit: $("#gamingAudit"),
  };

  let snapshot = null;

  function notify(message, kind) {
    if (window.mikoNotice) window.mikoNotice(message, kind);
  }

  function node(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = text;
    return item;
  }

  async function api(path, options) {
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.detail || data.error || "HTTP " + response.status);
    }
    return data;
  }

  function update(data) {
    if (!data) return;
    snapshot = data;
    render();
  }

  function render() {
    if (!snapshot) return;
    renderStatus();
    renderBridge();
    renderSessions();
    renderActive();
    renderPending();
    renderFeed();
    renderAudit();
  }

  function renderStatus() {
    if (el.status) el.status.textContent = snapshot.message || "—";
    if (el.enabled && document.activeElement !== el.enabled) {
      el.enabled.checked = Boolean(snapshot.enabled);
    }
    if (el.agentPermission && document.activeElement !== el.agentPermission) {
      el.agentPermission.checked = Boolean(snapshot.agent_permission);
    }
    if (el.mode && document.activeElement !== el.mode) {
      el.mode.value = snapshot.default_mode || "coach";
    }
    if (el.port && document.activeElement !== el.port) {
      el.port.value = String(snapshot.bridge_port || 8781);
    }
  }

  function renderBridge() {
    if (!el.bridgeStatus) return;
    const bridge = snapshot.bridge || {};
    let text = "";
    if (bridge.running) {
      text =
        "Ponte local ativa em " +
        (bridge.url || "http://127.0.0.1:" + bridge.port) +
        " · token exigido no cabeçalho X-Miko-Token";
    } else if (bridge.error) {
      text = "Ponte local com erro: " + bridge.error;
    } else {
      text = "Ponte local desligada. Ative e salve para iniciar.";
    }
    el.bridgeStatus.textContent = text;
    if (el.token && el.token.value !== (bridge.token || "")) {
      el.token.value = bridge.token || "";
    }
  }

  function renderSessions() {
    if (!el.sessions) return;
    el.sessions.innerHTML = "";
    const sessions = snapshot.sessions || [];
    if (!sessions.length) {
      el.sessions.appendChild(
        node(
          "p",
          "hint",
          "Nenhum jogo conectado. Abra o jogo de teste ou conectar um mod/script com o token."
        )
      );
      return;
    }
    for (const session of sessions) {
      const row = node("div", "gaming-session");
      const info = node("div", "gaming-session-info");
      info.appendChild(node("strong", "", session.game || session.id));
      const meta = [
        session.adapter || session.kind,
        session.version ? "v" + session.version : "",
        session.online ? "online" : "offline",
        session.mode_label || session.mode,
      ]
        .filter(Boolean)
        .join(" · ");
      info.appendChild(node("span", "hint", meta));
      row.appendChild(info);
      if (snapshot.active_session === session.id) {
        row.appendChild(node("span", "home-kind", "ativo"));
      } else {
        const select = node("button", "", "Selecionar");
        select.type = "button";
        select.addEventListener("click", () => selectSession(session.id));
        row.appendChild(select);
      }
      el.sessions.appendChild(row);
    }
  }

  function askParams(action) {
    const id = action.id;
    const noParams = new Set([
      "follow_player",
      "come_here",
      "stop",
      "guard_area",
      "collect_nearby_items",
    ]);
    if (noParams.has(id)) return {};
    if (id === "say") {
      const text = window.prompt("Mensagem da Miko no chat do jogo:", "");
      if (text === null) return null;
      return { text };
    }
    if (id === "use_item") {
      const item = window.prompt("Item do inventário:", "");
      if (item === null) return null;
      return { item };
    }
    if (id === "place_block") {
      const block = window.prompt("Bloco para colocar:", "tocha");
      if (block === null) return null;
      return { block };
    }
    if (id === "break_block") {
      const block = window.prompt("Bloco/alvo (opcional):", "");
      if (block === null) return null;
      return block ? { block } : {};
    }
    if (id === "attack_hostile") {
      const target = window.prompt("Alvo (opcional):", "");
      if (target === null) return null;
      return target ? { target } : {};
    }
    const raw = window.prompt("Parâmetros JSON para " + id + " (vazio = {}):", "{}");
    if (raw === null) return null;
    try {
      const parsed = raw.trim() ? JSON.parse(raw) : {};
      if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
        notify("Os parâmetros precisam ser um objeto JSON.", "error");
        return null;
      }
      return parsed;
    } catch (err) {
      notify("JSON inválido: " + err.message, "error");
      return null;
    }
  }

  function renderActive() {
    if (!el.active) return;
    el.active.innerHTML = "";
    const active = snapshot.active;
    if (!active) {
      el.active.appendChild(node("p", "hint", "Nenhuma sessão ativa."));
      return;
    }
    const head = node("div", "gaming-active-head");
    head.appendChild(node("strong", "", active.game || active.id));
    const modeSelect = document.createElement("select");
    modeSelect.setAttribute("aria-label", "Modo do jogo ativo");
    for (const mode of snapshot.modes || []) {
      const option = document.createElement("option");
      option.value = mode.id;
      option.textContent = mode.label + " — " + (mode.note || "");
      modeSelect.appendChild(option);
    }
    modeSelect.value = active.mode;
    modeSelect.addEventListener("change", () => setMode(active.id, modeSelect.value));
    head.appendChild(modeSelect);
    el.active.appendChild(head);

    const modeNote = (snapshot.modes || []).find((item) => item.id === active.mode);
    if (modeNote && modeNote.note) {
      el.active.appendChild(node("p", "hint", modeNote.note));
    }

    const actionsWrap = node("div", "gaming-actions");
    const actions = active.actions || [];
    if (!actions.length) {
      actionsWrap.appendChild(
        node("span", "hint", "Este jogo não declarou ações de controle (só observação).")
      );
    }
    for (const action of actions) {
      const button = node(
        "button",
        action.risk === "high" || action.risk === "medium" ? "danger" : "",
        action.id
      );
      button.type = "button";
      button.title =
        (action.description || action.id) + " · " + (action.risk_label || action.risk);
      button.addEventListener("click", () => runAction(active, action));
      actionsWrap.appendChild(button);
    }
    el.active.appendChild(actionsWrap);

    const stateTitle = node("h4", "", "Estado do jogo");
    el.active.appendChild(stateTitle);
    el.active.appendChild(
      node("pre", "gaming-state", JSON.stringify(active.state || {}, null, 2))
    );
  }

  function renderPending() {
    if (!el.pending) return;
    el.pending.innerHTML = "";
    const pending = snapshot.pending || [];
    for (const item of pending) {
      const row = node("div", "home-pending");
      const params =
        item.params && Object.keys(item.params).length
          ? " " + JSON.stringify(item.params)
          : "";
      row.appendChild(
        node(
          "span",
          "",
          (item.game || item.session_id || "jogo") +
            ": " +
            item.action +
            params +
            " · " +
            (item.risk_label || item.risk || "") +
            " · expira em " +
            item.expires_in +
            "s"
        )
      );
      const yes = node("button", "primary", "Confirmar");
      yes.type = "button";
      yes.addEventListener("click", () => answerPending(item.id, true));
      const no = node("button", "danger", "Cancelar");
      no.type = "button";
      no.addEventListener("click", () => answerPending(item.id, false));
      row.appendChild(yes);
      row.appendChild(no);
      el.pending.appendChild(row);
    }
  }

  function renderFeed() {
    if (!el.feed) return;
    el.feed.innerHTML = "";
    const active = snapshot.active;
    const entries = (active && active.feed) || [];
    if (!entries.length) {
      el.feed.appendChild(node("p", "hint", "Nada aconteceu nesta sessão ainda."));
      return;
    }
    for (const entry of [...entries].reverse()) {
      const item = node(
        "div",
        "gaming-feed-item" + (entry.ok === false ? " home-audit-error" : "")
      );
      const when = String(entry.at || "").replace("T", " ").slice(11, 19);
      item.appendChild(node("span", "meta", when + " · " + (entry.kind || "info")));
      item.appendChild(node("span", "", entry.text || ""));
      el.feed.appendChild(item);
    }
  }

  function renderAudit() {
    if (!el.audit) return;
    el.audit.innerHTML = "";
    const audit = snapshot.audit || [];
    if (!audit.length) {
      el.audit.appendChild(node("li", "hint", "Nenhuma ação auditada ainda."));
      return;
    }
    for (const entry of audit) {
      const item = node("li", entry.ok ? "home-audit-ok" : "home-audit-error");
      const when = String(entry.at || "").replace("T", " ").slice(5, 16);
      const detail =
        (entry.ok ? entry.detail : entry.error || entry.detail) || entry.status || "";
      item.textContent =
        when +
        " · " +
        (entry.game || entry.session_id || "sistema") +
        " · " +
        (entry.action || "ação") +
        " · " +
        (entry.status || "") +
        (detail ? " · " + detail : "");
      el.audit.appendChild(item);
    }
  }

  async function refresh() {
    try {
      update(await api("/api/gaming"));
    } catch (err) {
      notify("Não consegui carregar o Modo Jogo: " + err.message, "error");
    }
  }

  async function saveConfig() {
    try {
      const data = await api("/api/gaming/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: Boolean(el.enabled && el.enabled.checked),
          mode: (el.mode && el.mode.value) || "coach",
          bridge_port: Number(el.port && el.port.value) || 8781,
          agent_permission: Boolean(el.agentPermission && el.agentPermission.checked),
        }),
      });
      if (data.state) update(data.state);
      notify("Modo Jogo salvo.");
    } catch (err) {
      notify("Não consegui salvar o Modo Jogo: " + err.message, "error");
    }
  }

  async function selectSession(sessionId) {
    try {
      const data = await api("/api/gaming/select", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId }),
      });
      if (data.state) update(data.state);
    } catch (err) {
      notify("Não consegui selecionar a sessão: " + err.message, "error");
    }
  }

  async function setMode(sessionId, mode) {
    try {
      const data = await api("/api/gaming/mode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId || null, mode }),
      });
      if (data.state) update(data.state);
      notify("Modo do jogo atualizado.");
    } catch (err) {
      notify("Não consegui mudar o modo: " + err.message, "error");
    }
  }

  async function runAction(active, action) {
    const params = askParams(action);
    if (params === null) return;
    try {
      const data = await api("/api/gaming/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: active.id, action: action.id, params }),
      });
      if (data.state) update(data.state);
      const outcome = data.outcome || {};
      const kind = outcome.ok ? undefined : outcome.needs_confirmation ? "notice" : "error";
      if (outcome.reply) notify(outcome.reply, kind);
    } catch (err) {
      notify("Não consegui enviar a ação: " + err.message, "error");
    }
  }

  async function answerPending(pendingId, accept) {
    try {
      const data = await api("/api/gaming/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pending_id: pendingId, accept }),
      });
      if (data.state) update(data.state);
      const outcome = data.outcome || {};
      if (outcome.reply) notify(outcome.reply, outcome.ok ? undefined : "notice");
    } catch (err) {
      notify("Não consegui responder à confirmação: " + err.message, "error");
    }
  }

  async function startFake() {
    try {
      const data = await api("/api/gaming/fake", { method: "POST" });
      if (data.state) update(data.state);
      notify("Jogo de teste aberto.");
    } catch (err) {
      notify("Não consegui abrir o jogo de teste: " + err.message, "error");
    }
  }

  async function stopFake() {
    try {
      const data = await api("/api/gaming/fake", { method: "DELETE" });
      if (data.state) update(data.state);
      notify("Jogo de teste fechado.");
    } catch (err) {
      notify("Não consegui fechar o jogo de teste: " + err.message, "error");
    }
  }

  async function panic() {
    try {
      const data = await api("/api/gaming/panic", { method: "POST" });
      if (data.state) update(data.state);
      notify(data.message || "Parada de emergência aplicada.");
    } catch (err) {
      notify("Não consegui parar o jogo: " + err.message, "error");
    }
  }

  async function copyToken() {
    const value = (el.token && el.token.value) || "";
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      notify("Token copiado.");
    } catch (_err) {
      if (el.token) el.token.select();
      const ok = document.execCommand && document.execCommand("copy");
      notify(
        ok
          ? "Token copiado."
          : "Não consegui copiar; selecione o campo e copie manualmente.",
        ok ? undefined : "error"
      );
    }
  }

  async function rotateToken() {
    if (
      !window.confirm(
        "Gerar um novo token? Os mods/scripts conectados vão precisar atualizar o token."
      )
    ) {
      return;
    }
    try {
      const data = await api("/api/gaming/token/rotate", { method: "POST" });
      if (data.state) update(data.state);
      notify("Novo token gerado.");
    } catch (err) {
      notify("Não consegui gerar o token: " + err.message, "error");
    }
  }

  function open() {
    if (!el.dialog) return;
    if (!el.dialog.open) el.dialog.showModal();
    refresh();
  }

  if (el.btn) el.btn.addEventListener("click", open);
  if (el.enabled) {
    el.enabled.addEventListener("change", () => {
      if (el.enabled.checked && el.agentPermission) {
        el.agentPermission.checked = true;
      }
    });
  }
  if (el.save) el.save.addEventListener("click", saveConfig);
  if (el.tokenCopy) el.tokenCopy.addEventListener("click", copyToken);
  if (el.tokenRotate) el.tokenRotate.addEventListener("click", rotateToken);
  if (el.fakeStart) el.fakeStart.addEventListener("click", startFake);
  if (el.fakeStop) el.fakeStop.addEventListener("click", stopFake);
  if (el.panic) el.panic.addEventListener("click", panic);

  window.mikoGaming = { open, update, refresh };
})();
