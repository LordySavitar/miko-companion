/* Miko — acesso pela rede local, pareamento e painel de rede. */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const el = {
    overlay: $("#pairOverlay"),
    code: $("#pairCode"),
    name: $("#pairName"),
    button: $("#pairButton"),
    error: $("#pairError"),
    hint: $("#pairHint"),
    infoNetwork: $("#infoNetwork"),
    infoHttps: $("#infoNetworkHttps"),
    urls: $("#networkUrls"),
    toggle: $("#networkToggle"),
    httpsToggle: $("#networkHttpsToggle"),
    hostname: $("#networkHostname"),
    save: $("#btnNetworkSave"),
    refresh: $("#btnNetworkRefresh"),
    pair: $("#btnNetworkPair"),
    pairBox: $("#networkPairBox"),
    qr: $("#networkQr"),
    pairCode: $("#networkCode"),
    pairExpiry: $("#networkExpiry"),
    devices: $("#networkDevices"),
    note: $("#networkNote"),
  };

  let status = { required: false, paired: true, network: false, https: false, urls: [] };
  let panel = null;

  function notify(message, kind) {
    if (window.mikoNotice) window.mikoNotice(message, kind);
  }

  async function fetchJson(path, options) {
    const response = await fetch(path, options);
    let data = {};
    try {
      data = await response.json();
    } catch (_) {
      data = {};
    }
    if (!response.ok) {
      const error = new Error(data.detail || "HTTP " + response.status);
      error.status = response.status;
      throw error;
    }
    return data;
  }

  async function getStatus() {
    try {
      status = await fetchJson("/api/auth/status");
    } catch (err) {
      // servidor antigo (sem rede local) ou offline: segue o fluxo normal
      status = {
        required: false,
        paired: true,
        network: false,
        https: false,
        urls: [],
        error: err.message,
      };
    }
    return status;
  }

  function showPairing(info) {
    if (!el.overlay) return;
    el.overlay.hidden = false;
    document.body.classList.add("pairing");
    if (info && info.urls && info.urls.length) {
      el.hint.textContent =
        "No PC, abra Configurações → Rede local e gere um código. " +
        "Este aparelho está em " + info.urls[0] + ".";
    }
    const params = new URLSearchParams((location.hash || "").replace(/^#/, ""));
    const token = params.get("pair");
    if (token && !el.overlay.dataset.autopair) {
      el.overlay.dataset.autopair = "1";
      el.name.value = "Celular";
      pair("", token, "Celular");
    }
  }

  function hidePairing() {
    if (el.overlay) el.overlay.hidden = true;
    document.body.classList.remove("pairing");
  }

  async function pair(code, token, name) {
    if (!el.button) return;
    el.button.disabled = true;
    el.error.textContent = "";
    try {
      await fetchJson("/api/auth/pair", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: (code || "").trim(),
          token: (token || "").trim(),
          name: (name || "Aparelho").trim(),
        }),
      });
      hidePairing();
      location.href = location.pathname;
    } catch (err) {
      el.error.textContent = err.message;
    } finally {
      el.button.disabled = false;
    }
  }

  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(
        () => notify("Endereço copiado."),
        () => notify("Não consegui copiar.", "error")
      );
      return;
    }
    const input = document.createElement("input");
    input.value = text;
    document.body.appendChild(input);
    input.select();
    try {
      document.execCommand("copy");
      notify("Endereço copiado.");
    } catch (_) {
      notify("Copie manualmente: " + text, "notice");
    }
    input.remove();
  }

  function renderPanel(info) {
    panel = info;
    if (el.infoNetwork) {
      const mdns = info.mdns_active ? " · mDNS ativo" : " · mDNS inativo";
      el.infoNetwork.textContent = info.enabled
        ? info.https
          ? "Ativa com HTTPS" + mdns
          : "Ativa em HTTP (voz/câmera limitadas)" + mdns
        : "Desativada (só este PC)";
    }
    if (el.infoHttps) {
      const cert = info.cert || {};
      const certNote =
        cert.current_ip && !cert.ip_matches_cert
          ? " · certificado do IP antigo (reinicie)"
          : cert.ip_matches_cert
            ? " · certificado ok"
            : "";
      el.infoHttps.textContent = info.https
        ? "Sim" + certNote
        : info.certs_ready
          ? "Certificado pronto, HTTPS desligado"
          : "Não (rode scripts/network-setup.ps1)";
    }
    if (el.urls) {
      el.urls.innerHTML = "";
      const urls = info.urls || [];
      for (const url of urls) {
        const row = document.createElement("div");
        row.className = "network-url";
        const link = document.createElement("span");
        link.textContent = url;
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = "Copiar";
        button.addEventListener("click", () => copy(url));
        row.append(link, button);
        el.urls.appendChild(row);
      }
      if (!urls.length) {
        const hint = document.createElement("p");
        hint.className = "hint";
        hint.textContent = "Nenhum IP de rede detectado.";
        el.urls.appendChild(hint);
      }
    }
    if (el.toggle) {
      el.toggle.checked = !!info.enabled;
      el.toggle.disabled = !info.local;
    }
    if (el.httpsToggle) {
      el.httpsToggle.checked = !!info.https;
      el.httpsToggle.disabled = !info.local;
    }
    if (el.hostname) {
      el.hostname.value = info.hostname || "miko.local";
      el.hostname.disabled = !info.local;
    }
    if (el.save) el.save.disabled = !info.local;
    if (el.pair) el.pair.disabled = !info.enabled || !info.local;
    if (el.note) {
      el.note.textContent = info.local
        ? "As configurações de rede e o pareamento só podem ser alterados neste PC."
        : "Este aparelho já está pareado. Para gerenciar a rede, use o PC.";
    }
    if (el.pairBox) {
      if (info.pairing) {
        el.pairBox.hidden = false;
        if (el.pairCode) el.pairCode.textContent = info.pairing.code;
        if (el.qr) {
          el.qr.innerHTML = "";
          const img = document.createElement("img");
          img.alt = "QR de pareamento";
          img.src = "/api/network/qr?ts=" + Date.now();
          img.addEventListener("error", () => img.remove());
          el.qr.appendChild(img);
        }
        if (el.pairExpiry) {
          el.pairExpiry.textContent = "expira em " + info.pairing.expires_in + "s";
        }
      } else {
        el.pairBox.hidden = true;
      }
    }
    if (el.devices) {
      el.devices.innerHTML = "";
      const devices = info.devices || [];
      if (!devices.length) {
        const item = document.createElement("li");
        item.className = "hint";
        item.textContent = "Nenhum aparelho pareado ainda.";
        el.devices.appendChild(item);
      }
      for (const device of devices) {
        const item = document.createElement("li");
        item.className = "network-device";
        const label = document.createElement("span");
        const when = device.last_seen
          ? new Date(device.last_seen * 1000).toLocaleString()
          : "—";
        label.textContent = device.name + " · " + when;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "danger";
        remove.textContent = "Revogar";
        remove.disabled = !info.local;
        remove.addEventListener("click", () => revoke(device));
        item.append(label, remove);
        el.devices.appendChild(item);
      }
    }
  }

  async function refreshPanel() {
    try {
      const info = await fetchJson("/api/network");
      renderPanel(info);
    } catch (err) {
      if (err.status === 401) {
        showPairing(status);
        return;
      }
      if (el.infoNetwork) el.infoNetwork.textContent = "Erro: " + err.message;
    }
  }

  async function startPairing() {
    try {
      await fetchJson("/api/network/pairing", { method: "POST" });
      await refreshPanel();
      if (el.pairBox) el.pairBox.hidden = false;
    } catch (err) {
      notify("Não consegui gerar o código: " + err.message, "error");
    }
  }

  async function revoke(device) {
    if (!window.confirm("Revogar o acesso de “" + device.name + "”?")) return;
    try {
      await fetchJson("/api/network/devices/" + encodeURIComponent(device.id), {
        method: "DELETE",
      });
      notify("Aparelho revogado.");
      await refreshPanel();
    } catch (err) {
      notify("Não consegui revogar: " + err.message, "error");
    }
  }

  async function saveConfig() {
    if (!panel || !panel.local) return;
    try {
      const data = await fetchJson("/api/network/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: !!el.toggle.checked,
          https: !!el.httpsToggle.checked,
          hostname: (el.hostname.value || "miko.local").trim(),
        }),
      });
      notify(data.message || "Reinicie o servidor para aplicar.", "notice");
      await refreshPanel();
    } catch (err) {
      notify("Não consegui salvar: " + err.message, "error");
    }
  }

  if (el.button) {
    el.button.addEventListener("click", () => pair(el.code.value, "", el.name.value));
  }
  if (el.code) {
    el.code.addEventListener("keydown", (event) => {
      if (event.key === "Enter") pair(el.code.value, "", el.name.value);
    });
  }
  if (el.save) el.save.addEventListener("click", saveConfig);
  if (el.refresh) el.refresh.addEventListener("click", refreshPanel);
  if (el.pair) el.pair.addEventListener("click", startPairing);

  window.mikoNetwork = {
    getStatus,
    showPairing,
    hidePairing,
    refreshPanel,
    startPairing,
    pair,
  };
})();
