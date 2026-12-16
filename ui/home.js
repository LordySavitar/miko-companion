/* Miko — painel da casa inteligente local. */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const el = {
    dialog: $("#homeDialog"),
    btnHome: $("#btnHome"),
    addSimulator: $("#homeAddSimulator"),
    discover: $("#homeDiscover"),
    refresh: $("#homeRefresh"),
    mqttStatus: $("#homeMqttStatus"),
    bleStatus: $("#homeBleStatus"),
    bleAllowlist: $("#homeBleAllowlist"),
    bleSave: $("#homeBleSave"),
    discovered: $("#homeDiscovered"),
    pending: $("#homePending"),
    pendingText: $("#homePendingText"),
    confirmYes: $("#homeConfirmYes"),
    confirmNo: $("#homeConfirmNo"),
    rooms: $("#homeRooms"),
    devices: $("#homeDevices"),
    scenes: $("#homeScenes"),
    sceneForm: $("#homeSceneForm"),
    sceneName: $("#homeSceneName"),
    sceneAction: $("#homeSceneAction"),
    audit: $("#homeAudit"),
    deviceForm: $("#homeDeviceForm"),
    name: $("#homeName"),
    room: $("#homeRoom"),
    kind: $("#homeKind"),
    adapter: $("#homeAdapter"),
    address: $("#homeAddress"),
    aliases: $("#homeAliases"),
    config: $("#homeConfig"),
    alexaStatus: $("#alexaStatus"),
    alexaEnabled: $("#alexaEnabled"),
    alexaProvider: $("#alexaProvider"),
    alexaProviderHint: $("#alexaProviderHint"),
    alexaDevice: $("#alexaDevice"),
    alexaSave: $("#alexaSave"),
    alexaRefreshDevices: $("#alexaRefreshDevices"),
    alexaMessage: $("#alexaMessage"),
    alexaSpeak: $("#alexaSpeak"),
    alexaRoutine: $("#alexaRoutine"),
    alexaRoutineRun: $("#alexaRoutineRun"),
    alexaVolume: $("#alexaVolume"),
    alexaVolumeSet: $("#alexaVolumeSet"),
    alexaStop: $("#alexaStop"),
    alexaAudit: $("#alexaAudit"),
    alexaBadge: $("#alexaBadge"),
    alexaLocalPanel: $("#alexaLocalPanel"),
    alexaLocalPort: $("#alexaLocalPort"),
    alexaBridgeStatus: $("#alexaBridgeStatus"),
    alexaExpose: $("#alexaExpose"),
    remoteDialog: $("#firetvRemoteDialog"),
    remoteTitle: $("#firetvRemoteTitle"),
    remoteStatus: $("#firetvRemoteStatus"),
    remoteClose: $("#firetvRemoteClose"),
    remoteApps: $("#firetvRemoteApps"),
  };

  const KIND = {
    light: "Luz",
    plug: "Tomada",
    lock: "Fechadura",
    garage: "Portão",
    heater: "Aquecedor",
    sensor: "Sensor",
    generic: "Aparelho",
    tv: "TV / Fire TV",
  };

  let snapshot = null;
  let alexaSnapshot = null;
  let remoteDeviceId = null;
  let remoteBusy = false;
  let remoteReturnHome = false;
  let remoteMessage = "";

  function notify(message, kind) {
    if (window.mikoNotice) window.mikoNotice(message, kind);
  }

  async function api(path, options) {
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.detail || "HTTP " + response.status);
    }
    return data;
  }

  function node(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = text;
    return item;
  }

  function update(data) {
    if (!data) return;
    snapshot = data;
    render();
  }

  function updateAlexa(data) {
    if (!data) return;
    alexaSnapshot = data;
    if (el.alexaProvider && data.provider) {
      el.alexaProvider.value = data.provider;
    }
    renderAlexa();
  }

  function render() {
    if (!snapshot) return;
    renderRooms();
    renderDevices();
    renderScenes();
    renderAudit();
    renderPending();
    renderMqttStatus();
    renderBleStatus();
    renderAlexa();
    if (el.remoteDialog && el.remoteDialog.open) renderRemoteStatus();
  }

  function remoteDevice() {
    if (!snapshot || !remoteDeviceId) return null;
    return (snapshot.devices || []).find((item) => item.id === remoteDeviceId) || null;
  }

  function renderRemoteStatus() {
    const device = remoteDevice();
    if (!device) {
      if (el.remoteStatus) el.remoteStatus.textContent = "Aparelho não encontrado";
      return;
    }
    const state = device.state || {};
    const parts = [];
    if (state.online === false) parts.push("offline");
    else parts.push("online");
    if (state.current_app) parts.push("app " + state.current_app);
    if (state.model) parts.push(state.model);
    if (remoteBusy) parts.push("enviando…");
    if (remoteMessage) parts.push(remoteMessage);
    if (el.remoteTitle) el.remoteTitle.textContent = device.name || "Fire TV";
    if (el.remoteStatus) el.remoteStatus.textContent = parts.join(" · ");
  }

  function renderRemoteApps(device) {
    if (!el.remoteApps) return;
    el.remoteApps.innerHTML = "";
    const apps = (device && device.apps) || {};
    const names = Object.keys(apps);
    for (const name of names) {
      const button = node("button", "", name);
      button.type = "button";
      button.title = "Abrir " + name + " (" + apps[name] + ")";
      button.addEventListener("click", () => sendRemote("launch_app", name));
      el.remoteApps.appendChild(button);
    }
  }

  function setRemoteBusy(busy) {
    remoteBusy = Boolean(busy);
    if (!el.remoteDialog) return;
    el.remoteDialog
      .querySelectorAll("[data-remote-action], #firetvRemoteApps button")
      .forEach((button) => {
        button.disabled = remoteBusy;
      });
    renderRemoteStatus();
  }

  async function sendRemote(action, value) {
    if (!remoteDeviceId || remoteBusy) return;
    if (navigator.vibrate) {
      try {
        navigator.vibrate(12);
      } catch (_) {
        /* sem vibração neste aparelho */
      }
    }
    remoteMessage = "";
    setRemoteBusy(true);
    try {
      const data = await api(
        "/api/home/devices/" + encodeURIComponent(remoteDeviceId) + "/action",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action,
            value: value === undefined ? null : value,
          }),
        }
      );
      if (data.state) update(data.state);
      remoteMessage = data.ok === false ? data.reply || "falhou" : "";
      if (data.ok === false && data.reply) notify(data.reply, "error");
    } catch (err) {
      remoteMessage = err.message || "erro";
      notify("Não consegui enviar ao Fire TV: " + err.message, "error");
    } finally {
      setRemoteBusy(false);
    }
  }

  function openRemote(device) {
    if (!el.remoteDialog || !device) return;
    remoteDeviceId = device.id;
    remoteBusy = false;
    remoteMessage = "";
    remoteReturnHome = Boolean(el.dialog && el.dialog.open);
    if (el.dialog && el.dialog.open) el.dialog.close();
    if (el.remoteApps) renderRemoteApps(device);
    renderRemoteStatus();
    if (!el.remoteDialog.open) {
      if (typeof el.remoteDialog.showModal === "function") el.remoteDialog.showModal();
      else el.remoteDialog.setAttribute("open", "");
    }
  }

  function closeRemote() {
    if (!el.remoteDialog) return;
    if (el.remoteDialog.open) el.remoteDialog.close();
    else {
      el.remoteDialog.removeAttribute("open");
      if (remoteReturnHome && el.dialog) {
        remoteReturnHome = false;
        if (!el.dialog.open) el.dialog.showModal();
      }
    }
  }

  function renderAlexaMode(provider, data) {
    if (el.alexaBadge) {
      el.alexaBadge.textContent =
        provider === "local" ? "ponte local" : "nuvem opt-in";
    }
    if (el.alexaProviderHint) {
      const info = (data.providers || []).find((item) => item.id === provider);
      const note = info && info.note ? info.note : "—";
      el.alexaProviderHint.textContent =
        provider === "local"
          ? note
          : note +
            " Conecte com: python scripts/alexa_login.py --email seu@email.com";
    }
    if (el.alexaLocalPanel) {
      el.alexaLocalPanel.hidden = provider !== "local";
    }
  }

  function renderAlexaLocal(data, provider) {
    renderAlexaMode(provider, data);
    const bridge = data.local_bridge || {};
    if (el.alexaLocalPort && document.activeElement !== el.alexaLocalPort) {
      el.alexaLocalPort.value = String(data.local_port || bridge.port || 80);
    }
    if (el.alexaBridgeStatus) {
      let status = "";
      if (bridge.running) {
        const count = (bridge.exposed || []).length;
        status =
          "Ponte local ativa em " +
          (bridge.url || "") +
          " · " +
          count +
          (count === 1 ? " aparelho exposto" : " aparelhos expostos");
        if (bridge.ssdp_active === false && bridge.ssdp_error) {
          status += " · SSDP indisponível: " + bridge.ssdp_error;
        }
      } else if (bridge.error) {
        status = "Ponte local com erro: " + bridge.error;
      } else if (!data.enabled) {
        status = "Ponte local desligada. Ative e salve para iniciar.";
      } else {
        status = "Ponte local desligada. Salve para iniciar.";
      }
      el.alexaBridgeStatus.textContent = status;
    }
    if (!el.alexaExpose) return;
    const candidates = Array.isArray(bridge.candidates) ? bridge.candidates : [];
    const saved = Array.isArray(data.local_expose) ? data.local_expose : [];
    const signature = JSON.stringify({
      c: candidates.map((item) => [
        item.id,
        item.name,
        item.room || "",
        Boolean(item.dimmable),
      ]),
      e: saved,
    });
    if (el.alexaExpose.dataset.sig === signature) return;
    el.alexaExpose.dataset.sig = signature;
    el.alexaExpose.innerHTML = "";
    if (!candidates.length) {
      el.alexaExpose.appendChild(
        node(
          "p",
          "hint",
          "Nenhum aparelho compatível cadastrado (luzes ou tomadas com liga/desliga)."
        )
      );
      return;
    }
    for (const item of candidates) {
      const label = node("label", "switch-row");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = item.id;
      input.checked = saved.includes(item.id);
      const text = document.createElement("span");
      text.textContent =
        (item.name || item.id) +
        (item.room ? " · " + item.room : "") +
        (item.dimmable ? " · brilho" : " · liga/desliga");
      label.appendChild(input);
      label.appendChild(text);
      el.alexaExpose.appendChild(label);
    }
  }

  function selectedAlexaExpose() {
    if (!el.alexaExpose) return [];
    return Array.from(
      el.alexaExpose.querySelectorAll('input[type="checkbox"]:checked')
    ).map((input) => input.value);
  }

  function renderAlexa() {
    if (!el.alexaStatus) return;
    const data = alexaSnapshot || {
      enabled: false,
      provider: "alexapy",
      ready: false,
      devices: [],
      providers: [],
      message: "Carregando…",
      audit: [],
    };
    const provider =
      (el.alexaProvider && el.alexaProvider.value) || data.provider || "alexapy";
    let text = data.message || "—";
    if (data.last_error) text += " Último erro: " + data.last_error;
    el.alexaStatus.textContent = text;
    if (el.alexaEnabled) el.alexaEnabled.checked = Boolean(data.enabled);
    if (el.alexaDevice) {
      const current = data.default_device || "";
      el.alexaDevice.innerHTML = "";
      const all = document.createElement("option");
      all.value = "";
      all.textContent = "Todos os Echoes (anúncio)";
      el.alexaDevice.appendChild(all);
      const devices = data.devices || [];
      for (const device of devices) {
        const option = document.createElement("option");
        option.value = device.serial || "";
        option.textContent =
          (device.name || device.serial) +
          (device.serial ? " · " + device.serial : "") +
          (device.online === false ? " (offline)" : "");
        el.alexaDevice.appendChild(option);
      }
      if (current && !devices.some((device) => device.serial === current)) {
        const extra = document.createElement("option");
        extra.value = current;
        extra.textContent = current + " (não listado)";
        el.alexaDevice.appendChild(extra);
      }
      el.alexaDevice.value = current;
      el.alexaDevice.disabled = provider === "local";
    }
    renderAlexaLocal(data, provider);
    const localMode = provider === "local";
    const ready = Boolean(data.ready) && !localMode;
    for (const button of [
      el.alexaRefreshDevices,
      el.alexaSpeak,
      el.alexaRoutineRun,
      el.alexaVolumeSet,
      el.alexaStop,
    ]) {
      if (!button) continue;
      button.disabled = !ready;
      button.title = ready
        ? ""
        : localMode
          ? "Disponível só no provedor Alexa na nuvem"
          : "Conecte e ative o Echo/Alexa primeiro";
    }
    if (el.alexaAudit) {
      el.alexaAudit.innerHTML = "";
      const audit = (data.audit || []).slice(0, 12);
      if (!audit.length) {
        el.alexaAudit.appendChild(node("li", "hint", "Nenhuma ação no Echo ainda."));
      } else {
        for (const entry of audit) {
          const item = node("li", entry.ok ? "home-audit-ok" : "home-audit-error");
          const when = String(entry.at || "").replace("T", " ").slice(0, 16);
          const detail = entry.ok ? entry.detail : entry.error || entry.detail;
          item.textContent = when + " · " + (entry.action || "echo") + " · " + detail;
          el.alexaAudit.appendChild(item);
        }
      }
    }
  }

  async function saveAlexa() {
    const rawPort = el.alexaLocalPort ? Number(el.alexaLocalPort.value) : NaN;
    const localPort =
      Number.isFinite(rawPort) && rawPort > 0 ? Math.round(rawPort) : null;
    try {
      const data = await api("/api/alexa/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: Boolean(el.alexaEnabled && el.alexaEnabled.checked),
          provider: (el.alexaProvider && el.alexaProvider.value) || "alexapy",
          default_device: (el.alexaDevice && el.alexaDevice.value) || "",
          local_port: localPort,
          local_expose: selectedAlexaExpose(),
        }),
      });
      if (data.state) updateAlexa(data.state);
      notify("Integração Echo/Alexa salva.");
    } catch (err) {
      notify("Não consegui salvar o Echo/Alexa: " + err.message, "error");
    }
  }

  async function refreshAlexaDevices() {
    try {
      const data = await api("/api/alexa/devices", { method: "POST" });
      if (data.state) updateAlexa(data.state);
      notify(
        (data.devices || []).length
          ? "Echoes atualizados (" + (data.devices || []).length + ")."
          : "Nenhum Echo encontrado na conta."
      );
    } catch (err) {
      notify("Não consegui atualizar os Echoes: " + err.message, "error");
    }
  }

  async function alexaPost(path, payload) {
    try {
      const data = await api(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload || {}),
      });
      if (data.state) updateAlexa(data.state);
      if (data.reply) notify(data.reply);
      return data;
    } catch (err) {
      notify("Não consegui falar com o Echo: " + err.message, "error");
      return null;
    }
  }

  async function speakAlexa() {
    const message = (el.alexaMessage && el.alexaMessage.value || "").trim();
    if (!message) {
      notify("Escreva a mensagem que o Echo deve falar.", "notice");
      return;
    }
    const data = await alexaPost("/api/alexa/speak", {
      message,
      device: (el.alexaDevice && el.alexaDevice.value) || "",
    });
    if (data && el.alexaMessage) el.alexaMessage.value = "";
  }

  async function runAlexaRoutine() {
    const utterance = (el.alexaRoutine && el.alexaRoutine.value || "").trim();
    if (!utterance) {
      notify("Informe o nome da rotina Alexa.", "notice");
      return;
    }
    if (!window.confirm("Executar a rotina “" + utterance + "” no Echo?")) return;
    const data = await alexaPost("/api/alexa/routine", { utterance });
    if (data && el.alexaRoutine) el.alexaRoutine.value = "";
  }

  async function setAlexaVolume() {
    const level = Math.round(Number(el.alexaVolume && el.alexaVolume.value));
    if (!Number.isFinite(level) || level < 0 || level > 100) {
      notify("Informe o volume de 0 a 100.", "notice");
      return;
    }
    await alexaPost("/api/alexa/volume", { level });
  }

  async function stopAlexa() {
    await alexaPost("/api/alexa/stop", {});
  }

  function renderRooms() {
    if (!el.rooms) return;
    el.rooms.innerHTML = "";
    const rooms = snapshot.rooms || [];
    const total = (snapshot.devices || []).length;
    const summary = node(
      "span",
      "home-summary",
      total
        ? total + (total === 1 ? " aparelho" : " aparelhos") +
          (rooms.length ? " em " + rooms.length + (rooms.length === 1 ? " sala" : " salas") : "")
        : "Nenhum aparelho cadastrado ainda."
    );
    el.rooms.appendChild(summary);
  }

  function renderPending() {
    if (!el.pending) return;
    const pending = snapshot.pending;
    el.pending.hidden = !pending;
    if (pending) {
      el.pendingText.textContent = pending.prompt;
    }
  }

  function renderMqttStatus() {
    if (!el.mqttStatus || !snapshot) return;
    const mqtt = snapshot.mqtt || {};
    let text = mqtt.available
      ? "MQTT: paho-mqtt disponível"
      : "MQTT: instale requirements-mqtt.txt para usar o adaptador mqtt";
    const brokers = Array.isArray(mqtt.brokers) ? mqtt.brokers : [];
    if (brokers.length) {
      text +=
        " · " +
        brokers
          .map((item) => {
            const where = item.host + ":" + item.port;
            const state = item.connected ? "conectado" : "desconectado";
            return where + " (" + state + ")";
          })
          .join(", ");
    } else if (mqtt.available) {
      text += " · nenhum broker conectado ainda";
    }
    const kasa = snapshot.kasa || {};
    if (kasa.available === false) {
      text += " · Kasa/Tapo: instale requirements-kasa.txt";
    } else if (kasa.available) {
      text += " · Kasa/Tapo disponível";
    }
    el.mqttStatus.textContent = text;
  }

  function renderBleStatus() {
    if (!el.bleStatus || !snapshot) return;
    const ble = snapshot.ble || {};
    const allowlist = Array.isArray(ble.allowlist) ? ble.allowlist : [];
    if (el.bleAllowlist && document.activeElement !== el.bleAllowlist) {
      el.bleAllowlist.value = allowlist.join(", ");
    }
    let text = ble.available
      ? "BLE: bleak disponível"
      : "BLE: instale requirements-ble.txt para usar Bluetooth LE";
    text += allowlist.length
      ? " · allowlist com " + allowlist.length + " UUID(s)"
      : " · allowlist vazia (BLE desativado)";
    el.bleStatus.textContent = text;
  }

  async function saveBleAllowlist() {
    if (!el.bleAllowlist) return;
    const allowlist = (el.bleAllowlist.value || "")
      .split(/[,\s]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    try {
      const data = await api("/api/home/ble", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ allowlist }),
      });
      if (data.state) update(data.state);
      notify("Allowlist BLE salva (" + (data.allowlist || []).length + " UUID(s)).");
    } catch (err) {
      notify("Não consegui salvar a allowlist BLE: " + err.message, "error");
    }
  }

  function stateText(device) {
    const state = device.state || {};
    const feminine = ["light", "plug", "lock"].includes(device.kind);
    const parts = [];
    if ("on" in state) {
      if (state.on) parts.push(feminine ? "ligada" : "ligado");
      else parts.push(feminine ? "desligada" : "desligado");
    }
    if (typeof state.brightness === "number") parts.push(state.brightness + "%");
    if ("locked" in state) parts.push(state.locked ? "trancada" : "destrancada");
    if ("open" in state) parts.push(state.open ? "aberto" : "fechado");
    if (typeof state.temperature === "number") parts.push(state.temperature + " °C");
    if (typeof state.humidity === "number") parts.push("umidade " + state.humidity + "%");
    if ("value" in state && typeof state.value !== "boolean") {
      parts.push(String(state.value) + (state.unit ? " " + state.unit : ""));
    }
    if (state.current_app) parts.push("app " + state.current_app);
    if (state.online === false) parts.push("offline");
    return parts.join(" · ") || "sem estado";
  }

  function mediaActions(device) {
    const row = node("div", "home-card-actions");
    const buttons = [
      ["previous", "⏮", "Anterior"],
      ["play_pause", "▶/⏸", "Play/Pause"],
      ["next", "⏭", "Próximo"],
      ["stop", "⏹", "Parar"],
      ["home", "🏠", "Tela inicial"],
      ["back", "↩", "Voltar"],
    ];
    for (const [action, label, title] of buttons) {
      const button = node("button", "", label);
      button.type = "button";
      button.title = title;
      button.addEventListener("click", () => act(device, action));
      row.appendChild(button);
    }
    const apps = device.apps || {};
    const names = Object.keys(apps);
    if (names.length) {
      const appsRow = node("div", "home-card-actions");
      appsRow.appendChild(node("span", "home-apps-label", "Apps:"));
      for (const name of names) {
        const button = node("button", "", name);
        button.type = "button";
        button.title = "Abrir " + name + " (" + apps[name] + ")";
        button.addEventListener("click", () => act(device, "launch_app", name));
        appsRow.appendChild(button);
      }
      return [row, appsRow];
    }
    return [row];
  }

  function renderDevices() {
    if (!el.devices) return;
    el.devices.innerHTML = "";
    const devices = snapshot.devices || [];
    if (!devices.length) {
      const hint = node(
        "p",
        "hint",
        "Cadastre um aparelho abaixo ou toque em “Adicionar simulador” para testar."
      );
      el.devices.appendChild(hint);
      return;
    }
    const groups = new Map();
    for (const device of devices) {
      const room = device.room || "Sem sala";
      if (!groups.has(room)) groups.set(room, []);
      groups.get(room).push(device);
    }
    for (const [room, items] of groups) {
      const section = node("section", "home-room");
      section.appendChild(node("h3", "", room));
      const grid = node("div", "home-grid");
      for (const device of items) grid.appendChild(deviceCard(device));
      section.appendChild(grid);
      el.devices.appendChild(section);
    }
  }

  function deviceCard(device) {
    const card = node("article", "home-card");
    const head = node("div", "home-card-head");
    head.appendChild(node("strong", "", device.name));
    head.appendChild(node("span", "home-kind", KIND[device.kind] || device.kind));
    card.appendChild(head);
    card.appendChild(node("p", "home-state", stateText(device)));

    const actions = node("div", "home-card-actions");
    const caps = device.capabilities || [];
    const state = device.state || {};

    if (caps.includes("on_off")) {
      const on = !!state.on;
      const button = node("button", on ? "" : "primary", on ? "Desligar" : "Ligar");
      button.type = "button";
      button.addEventListener("click", () => act(device, on ? "off" : "on"));
      actions.appendChild(button);
    }
    if (caps.includes("lock")) {
      const locked = state.locked !== false;
      const button = node("button", locked ? "" : "primary", locked ? "Destrancar" : "Trancar");
      button.type = "button";
      button.addEventListener("click", () => act(device, locked ? "unlock" : "lock"));
      actions.appendChild(button);
    }
    if (caps.includes("open_close")) {
      const open = !!state.open;
      const button = node("button", open ? "" : "primary", open ? "Fechar" : "Abrir");
      button.type = "button";
      button.addEventListener("click", () => act(device, open ? "close" : "open"));
      actions.appendChild(button);
    }

    if (caps.includes("media") || device.kind === "tv") {
      const remote = node("button", "primary", "📱 Controle remoto");
      remote.type = "button";
      remote.addEventListener("click", () => openRemote(device));
      actions.appendChild(remote);
    }

    const remove = node("button", "danger", "Remover");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      if (!window.confirm("Remover “" + device.name + "”?")) return;
      try {
        const data = await api("/api/home/devices/" + encodeURIComponent(device.id), {
          method: "DELETE",
        });
        update(data.state);
        notify("Aparelho removido.");
      } catch (err) {
        notify("Não consegui remover: " + err.message, "error");
      }
    });
    actions.appendChild(remove);
    card.appendChild(actions);

    if (caps.includes("media") || device.kind === "tv") {
      for (const row of mediaActions(device)) card.appendChild(row);
    }

    if (caps.includes("brightness")) {
      const row = node("label", "home-brightness");
      row.appendChild(node("span", "", "Brilho"));
      const range = document.createElement("input");
      range.type = "range";
      range.min = "0";
      range.max = "100";
      range.step = "5";
      range.value = String(typeof state.brightness === "number" ? state.brightness : 100);
      range.addEventListener("change", () => act(device, "brightness", Number(range.value)));
      row.appendChild(range);
      card.appendChild(row);
    }
    return card;
  }

  async function act(device, action, value) {
    try {
      const data = await api(
        "/api/home/devices/" + encodeURIComponent(device.id) + "/action",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action, value: value === undefined ? null : value }),
        }
      );
      if (data.state) update(data.state);
      if (data.reply) notify(data.reply, data.kind === "error" ? "error" : undefined);
    } catch (err) {
      notify("Não consegui: " + err.message, "error");
    }
  }

  function renderScenes() {
    if (!el.scenes) return;
    el.scenes.innerHTML = "";
    const scenes = snapshot.scenes || [];
    if (!scenes.length) {
      el.scenes.appendChild(node("li", "hint", "Nenhuma cena criada."));
      return;
    }
    for (const scene of scenes) {
      const item = node("li", "home-scene");
      item.appendChild(node("span", "", scene.name));
      const run = node("button", "", "Executar");
      run.type = "button";
      run.addEventListener("click", () => runScene(scene));
      item.appendChild(run);
      el.scenes.appendChild(item);
    }
  }

  async function runScene(scene) {
    try {
      const data = await api(
        "/api/home/scenes/" + encodeURIComponent(scene.id) + "/run",
        { method: "POST" }
      );
      if (data.state) update(data.state);
      if (data.reply) notify(data.reply, data.kind === "error" ? "error" : undefined);
    } catch (err) {
      notify("Não consegui executar a cena: " + err.message, "error");
    }
  }

  function renderAudit() {
    if (!el.audit) return;
    el.audit.innerHTML = "";
    const audit = (snapshot.audit || []).slice(0, 25);
    if (!audit.length) {
      el.audit.appendChild(node("li", "hint", "Nada registrado ainda."));
      return;
    }
    const names = new Map((snapshot.devices || []).map((d) => [d.id, d.name]));
    for (const entry of audit) {
      const item = node("li", entry.ok ? "home-audit-ok" : "home-audit-error");
      const when = String(entry.at || "").replace("T", " ").slice(0, 16);
      const who = names.get(entry.device_id) || "casa";
      const detail = entry.ok ? entry.detail : entry.error || entry.detail;
      item.textContent = when + " · " + who + " · " + detail;
      el.audit.appendChild(item);
    }
  }

  async function confirmAction(accept) {
    try {
      const data = await api("/api/home/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ accept: !!accept }),
      });
      if (data.state) update(data.state);
      if (data.reply) notify(data.reply, data.kind === "error" ? "error" : undefined);
    } catch (err) {
      notify("Não consegui confirmar: " + err.message, "error");
    }
  }

  async function addSimulator() {
    try {
      const data = await api("/api/home/simulator", { method: "POST" });
      if (data.state) update(data.state);
      notify(
        "Simulador adicionado. Rode “python scripts/fake_device.py” se ainda não estiver rodando."
      );
    } catch (err) {
      notify("Não consegui adicionar o simulador: " + err.message, "error");
    }
  }

  function renderDiscovered(data) {
    if (!el.discovered) return;
    const devices = Array.isArray(data.devices) ? data.devices : [];
    const brokers = Array.isArray(data.brokers) ? data.brokers : [];
    el.discovered.innerHTML = "";
    el.discovered.hidden = !(devices.length || brokers.length);
    if (!devices.length && !brokers.length) return;

    const title = node("h3", "", "Encontrados na rede local");
    el.discovered.appendChild(title);
    const list = node("div", "home-discovered-list");
    el.discovered.appendChild(list);

    for (const broker of brokers) {
      const row = node("div", "home-discovered-item");
      const label = node(
        "span",
        "",
        "MQTT · " + (broker.name || "broker") + " · " + (broker.address || "")
      );
      row.appendChild(label);
      if (broker.source) row.appendChild(node("span", "meta", "fonte: " + broker.source));
      const use = node("button", "", "Usar broker");
      use.type = "button";
      use.addEventListener("click", () => {
        if (el.adapter) el.adapter.value = "mqtt";
        if (el.address) el.address.value = broker.address || "";
        if (el.config) {
          el.config.placeholder =
            '{"state_topic":"miko/demo/state","command_topic":"miko/demo/set"}';
        }
        const add = el.dialog && el.dialog.querySelector(".home-add");
        if (add) add.open = true;
        notify("Broker preenchido. Escolha o aparelho e configure os tópicos MQTT.");
      });
      row.appendChild(use);
      list.appendChild(row);
    }

    for (const candidate of devices) {
      const row = node("div", "home-discovered-item");
      const name = candidate.name || "Dispositivo UPnP";
      const detail = [KIND[candidate.kind] || candidate.kind || "genérico", candidate.address || ""]
        .filter(Boolean)
        .join(" · ");
      row.appendChild(node("span", "", name + " · " + detail));
      const metaParts = ["fonte: " + (candidate.source || "ssdp")];
      if (candidate.description) metaParts.push(candidate.description);
      if (!candidate.supported) metaParts.push("não reconhecido");
      row.appendChild(node("span", "meta", metaParts.join(" · ")));
      if (candidate.already_known) {
        row.appendChild(node("span", "meta", "já cadastrado"));
      } else if (candidate.type === "ble") {
        const use = node("button", "primary", "Usar BLE");
        use.type = "button";
        use.title = "Preencher endereço e service_uuid; complete as características no JSON";
        use.addEventListener("click", () => {
          if (el.adapter) el.adapter.value = "ble";
          if (el.address) el.address.value = candidate.address || "";
          if (el.config) {
            const uuids = Array.isArray(candidate.allowed_uuids)
              ? candidate.allowed_uuids
              : [];
            el.config.value = JSON.stringify(
              {
                service_uuid: (uuids[0] || (candidate.config || {}).service_uuid || "").slice(0, 8),
                state_char_uuid: "",
                value_type: "uint8",
                state_key: "value",
                command_char_uuid: "",
                command_encoding: "hex",
                command_payloads: { on: "01", off: "00" },
              },
              null,
              2
            );
          }
          const add = el.dialog && el.dialog.querySelector(".home-add");
          if (add) add.open = true;
          notify("BLE preenchido. Complete service_uuid/state_char_uuid (e comando, se houver) e adicione.");
        });
        row.appendChild(use);
      } else if (candidate.supported) {
        const add = node("button", "primary", "Adicionar");
        add.type = "button";
        add.addEventListener("click", () => addDiscovered(candidate, add));
        row.appendChild(add);
      }
      list.appendChild(row);
    }
  }

  async function addDiscovered(candidate, button) {
    if (button) button.disabled = true;
    try {
      const data = await api("/api/home/devices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: candidate.name || "Dispositivo",
          room: "",
          kind: candidate.kind || "plug",
          adapter: candidate.adapter || "http",
          address: candidate.address || "",
          capabilities: candidate.capabilities || null,
          config: candidate.config || {},
          aliases: [],
        }),
      });
      if (data.state) update(data.state);
      if (button) button.textContent = "Adicionado";
      notify("Aparelho adicionado: " + (candidate.name || candidate.address) + ".");
      if (el.discovered) {
        const rows = [...el.discovered.querySelectorAll(".home-discovered-item")];
        for (const row of rows) {
          if (row.textContent.includes(candidate.address || "")) {
            const btn = row.querySelector("button");
            if (btn) {
              btn.disabled = true;
              btn.textContent = "Adicionado";
            }
          }
        }
      }
    } catch (err) {
      if (button) button.disabled = false;
      notify("Não consegui adicionar: " + err.message, "error");
    }
  }

  async function discover() {
    try {
      if (el.discover) el.discover.disabled = true;
      const data = await api("/api/home/discover", { method: "POST" });
      if (snapshot) {
        snapshot.mqtt = {
          ...(snapshot.mqtt || {}),
          available: Boolean(data.mqtt_available),
        };
        renderMqttStatus();
      }
      renderDiscovered(data);
      notify(data.message || "Nenhum dispositivo encontrado.", "notice");
      if (Array.isArray(data.warnings) && data.warnings.length) {
        notify(data.warnings.join(" "), "error");
      }
    } catch (err) {
      notify("Não consegui procurar: " + err.message, "error");
    } finally {
      if (el.discover) el.discover.disabled = false;
    }
  }

  async function addDevice(event) {
    event.preventDefault();
    let config = {};
    const rawConfig = (el.config.value || "").trim();
    if (rawConfig) {
      try {
        config = JSON.parse(rawConfig);
      } catch (_) {
        notify("A configuração JSON está inválida.", "error");
        return;
      }
    }
    const aliases = (el.aliases.value || "")
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    try {
      const data = await api("/api/home/devices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: el.name.value.trim(),
          room: el.room.value.trim(),
          kind: el.kind.value,
          adapter: el.adapter.value,
          address: el.address.value.trim(),
          aliases,
          config,
        }),
      });
      if (data.state) update(data.state);
      el.deviceForm.reset();
      notify("Aparelho adicionado.");
    } catch (err) {
      notify("Não consegui adicionar: " + err.message, "error");
    }
  }

  async function createScene(event) {
    event.preventDefault();
    const name = (el.sceneName.value || "").trim();
    if (!name) return;
    const action = el.sceneAction.value === "all_on" ? "on" : "off";
    try {
      const data = await api("/api/home/scenes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, actions: [{ all: action }] }),
      });
      if (data.state) update(data.state);
      el.sceneForm.reset();
      notify("Cena criada.");
    } catch (err) {
      notify("Não consegui criar a cena: " + err.message, "error");
    }
  }

  async function refresh() {
    try {
      const [homeData, alexaData] = await Promise.all([
        api("/api/home"),
        api("/api/alexa").catch(() => null),
      ]);
      update(homeData);
      if (alexaData) updateAlexa(alexaData);
    } catch (err) {
      notify("Não consegui carregar a casa: " + err.message, "error");
    }
  }

  function open() {
    if (!el.dialog) return;
    if (!el.dialog.open) el.dialog.showModal();
    refresh();
  }

  if (el.btnHome) el.btnHome.addEventListener("click", open);
  if (el.addSimulator) el.addSimulator.addEventListener("click", addSimulator);
  if (el.discover) el.discover.addEventListener("click", discover);
  if (el.bleSave) el.bleSave.addEventListener("click", saveBleAllowlist);
  if (el.refresh) el.refresh.addEventListener("click", refresh);
  if (el.confirmYes) el.confirmYes.addEventListener("click", () => confirmAction(true));
  if (el.confirmNo) el.confirmNo.addEventListener("click", () => confirmAction(false));
  if (el.deviceForm) el.deviceForm.addEventListener("submit", addDevice);
  if (el.sceneForm) el.sceneForm.addEventListener("submit", createScene);
  if (el.alexaSave) el.alexaSave.addEventListener("click", saveAlexa);
  if (el.alexaProvider) {
    el.alexaProvider.addEventListener("change", () => {
      if (alexaSnapshot) renderAlexa();
    });
  }
  if (el.alexaRefreshDevices) {
    el.alexaRefreshDevices.addEventListener("click", refreshAlexaDevices);
  }
  if (el.alexaSpeak) el.alexaSpeak.addEventListener("click", speakAlexa);
  if (el.alexaRoutineRun) {
    el.alexaRoutineRun.addEventListener("click", runAlexaRoutine);
  }
  if (el.alexaVolumeSet) {
    el.alexaVolumeSet.addEventListener("click", setAlexaVolume);
  }
  if (el.alexaStop) el.alexaStop.addEventListener("click", stopAlexa);
  if (el.remoteDialog) {
    el.remoteDialog
      .querySelectorAll("[data-remote-action]")
      .forEach((button) => {
        button.addEventListener("click", () =>
          sendRemote(button.dataset.remoteAction)
        );
      });
    el.remoteDialog.addEventListener("close", () => {
      if (remoteReturnHome && el.dialog && !el.dialog.open) {
        remoteReturnHome = false;
        if (typeof el.dialog.showModal === "function") el.dialog.showModal();
        refresh();
      }
      remoteReturnHome = false;
    });
  }
  if (el.remoteClose) el.remoteClose.addEventListener("click", closeRemote);

  window.mikoHome = { open, update, refresh };
})();
