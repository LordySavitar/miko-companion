/* Miko — painel de arquivos e aprendizados (funciona sem LLM). */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const el = {
    filesDialog: $("#filesDialog"),
    filesList: $("#filesList"),
    filesPath: $("#filesPath"),
    filesUp: $("#filesUp"),
    filesNewFile: $("#filesNewFile"),
    filesNewFolder: $("#filesNewFolder"),
    fileUpload: $("#fileUpload"),
    filesSearch: $("#filesSearch"),
    filesSearchBtn: $("#filesSearchBtn"),
    filesTrash: $("#filesTrash"),
    fileName: $("#fileName"),
    fileMeta: $("#fileMeta"),
    filePreview: $("#filePreview"),
    fileEditor: $("#fileEditor"),
    fileSave: $("#fileSave"),
    fileToggleText: $("#fileToggleText"),
    fileStatus: $("#fileStatus"),
    sheetView: $("#sheetView"),
    sheetTabs: $("#sheetTabs"),
    sheetGrid: $("#sheetGrid"),
    sheetSave: $("#sheetSave"),
    audioView: $("#audioView"),
    audioPlayer: $("#audioPlayer"),
    waveCanvas: $("#waveCanvas"),
    audioSegments: $("#audioSegments"),
    learningDialog: $("#learningDialog"),
    learningForm: $("#learningForm"),
    learningInput: $("#learningInput"),
    learningList: $("#learningList"),
    btnWipeLearning: $("#btnWipeLearning"),
  };
  if (!el.filesDialog || !el.learningDialog) return;

  const state = {
    path: ".",
    current: null,
    newPath: null,
    searching: false,
    inTrash: false,
    lastLoad: 0,
    watchTimer: null,
    table: null,
    tableDirty: false,
    audio: null,
  };
  const TEXT_KINDS = new Set(["text", "csv"]);
  const EDITABLE_SUFFIXES = [
    "txt", "md", "markdown", "csv", "json", "py", "js", "mjs", "html", "css",
    "xml", "yaml", "yml", "ini", "log", "sql", "ts", "tsx", "jsx", "toml",
  ];
  const KIND_LABEL = {
    text: "texto",
    csv: "CSV",
    spreadsheet: "planilha",
    pdf: "PDF",
    docx: "DOCX",
    audio: "áudio",
    unknown: "arquivo",
    dir: "pasta",
  };
  const LEARNING_KIND = {
    preference: "gosto",
    dislike: "não gosto",
    name: "nome",
    style: "estilo",
    note: "lembrete",
    fact: "fato",
  };

  function joinPath(dir, name) {
    return dir && dir !== "." ? dir.replace(/\/+$/, "") + "/" + name : name;
  }

  function parentPath(path) {
    const clean = (path || ".").replace(/\/+$/, "");
    if (!clean || clean === ".") return ".";
    const index = clean.lastIndexOf("/");
    return index < 0 ? "." : clean.slice(0, index) || ".";
  }

  function baseName(path) {
    return (path || "").replace(/\\/g, "/").split("/").pop() || path;
  }

  function humanSize(size) {
    let value = Number(size) || 0;
    const units = ["B", "KB", "MB", "GB"];
    for (let index = 0; index < units.length; index++) {
      if (value < 1024 || index === units.length - 1) {
        return index === 0 ? value + " B" : value.toFixed(1) + " " + units[index];
      }
      value /= 1024;
    }
    return value + " B";
  }

  function fmtTime(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    const minutes = Math.floor(total / 60);
    const rest = total % 60;
    return minutes + ":" + String(rest).padStart(2, "0");
  }

  function setStatus(text, error) {
    el.fileStatus.textContent = text || "";
    el.fileStatus.classList.toggle("bad", !!error);
  }

  async function api(url, options) {
    const response = await fetch(url, options);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.detail || "HTTP " + response.status);
    }
    return payload;
  }

  function confirmDiscard() {
    if (!state.tableDirty) return true;
    return window.confirm("A planilha tem alterações não salvas. Descartar mesmo assim?");
  }

  // --------------------------------------------------------------- arquivos

  function renderEmpty(text) {
    const empty = document.createElement("li");
    empty.className = "files-empty hint";
    empty.textContent = text;
    el.filesList.appendChild(empty);
  }

  function renderEntries(entries) {
    el.filesList.innerHTML = "";
    if (!entries.length) {
      renderEmpty(
        state.inTrash
          ? "A lixeira está vazia."
          : "Pasta vazia. Crie um arquivo ou envie um do seu PC."
      );
      return;
    }
    for (const entry of entries) {
      const li = document.createElement("li");
      li.className = "file-item";

      const button = document.createElement("button");
      button.type = "button";
      button.className = "file-row" + (entry.is_dir ? " dir" : "");
      const icon = document.createElement("span");
      icon.className = "file-icon";
      icon.textContent = entry.is_dir ? "📁" : "📄";
      const name = document.createElement("span");
      name.className = "file-name";
      name.textContent = entry.name + (entry.is_dir ? "/" : "");
      const meta = document.createElement("span");
      meta.className = "file-sub";
      meta.textContent = entry.is_dir
        ? "pasta"
        : (KIND_LABEL[entry.kind] || entry.kind) + " · " + humanSize(entry.size);
      button.append(icon, name, meta);
      button.addEventListener("click", () => {
        if (state.inTrash) return;
        if (entry.is_dir) load(entry.path);
        else openFile(entry.path);
      });

      li.appendChild(button);
      li.appendChild(entryTools(entry));
      el.filesList.appendChild(li);
    }
    el.filesList.scrollTop = 0;
  }

  function entryTools(entry) {
    const tools = document.createElement("div");
    tools.className = "file-tools";
    const make = (label, title, handler) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "file-tool";
      button.textContent = label;
      button.title = title;
      button.setAttribute("aria-label", title);
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        handler();
      });
      return button;
    };
    if (entry.trash) {
      tools.appendChild(make("↩", "Restaurar", () => restoreEntry(entry)));
      return tools;
    }
    tools.appendChild(make("✎", "Renomear", () => renameEntry(entry)));
    tools.appendChild(make("🗑", "Mover para a lixeira", () => deleteEntry(entry)));
    return tools;
  }

  function setBrowseMode() {
    state.inTrash = false;
    el.filesTrash.textContent = "Lixeira";
    el.filesNewFile.disabled = false;
    el.filesNewFolder.disabled = false;
    el.filesSearch.disabled = false;
    el.filesSearchBtn.disabled = false;
    el.fileUpload.disabled = false;
  }

  async function load(path, options) {
    const opts = options || {};
    if (!opts.quiet && !confirmDiscard()) return false;
    if (opts.quiet && state.tableDirty) return false;
    if (!opts.quiet) setStatus("Carregando…");
    setBrowseMode();
    try {
      state.lastLoad = Date.now() / 1000;
      const data = await api("/api/files?path=" + encodeURIComponent(path || "."));
      state.path = data.path || ".";
      state.searching = false;
      el.filesPath.textContent = state.path === "." ? "workspace" : state.path;
      el.filesPath.title = (data.roots && data.roots[0]) || "";
      el.filesUp.disabled = state.path === ".";
      renderEntries(data.entries || []);
      if (!opts.quiet) setStatus("");
      return true;
    } catch (err) {
      setStatus(err.message, true);
      return false;
    }
  }

  async function loadTrash() {
    if (!confirmDiscard()) return;
    setStatus("Carregando lixeira…");
    try {
      const data = await api("/api/files/trash");
      state.inTrash = true;
      el.filesTrash.textContent = "Voltar";
      el.filesPath.textContent = "Lixeira";
      el.filesUp.disabled = true;
      el.filesNewFile.disabled = true;
      el.filesNewFolder.disabled = true;
      el.filesSearch.disabled = true;
      el.filesSearchBtn.disabled = true;
      el.fileUpload.disabled = true;
      renderEntries(data.entries || []);
      setStatus("Itens apagados ficam aqui e podem ser restaurados.");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function renameEntry(entry) {
    const name = window.prompt("Novo nome:", entry.name);
    if (!name || name.trim() === entry.name) return;
    try {
      await api("/api/files/rename", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: entry.path, name: name.trim() }),
      });
      await load(parentPath(entry.path));
      setStatus("Renomeado para " + name.trim() + ".");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function deleteEntry(entry) {
    const what = entry.is_dir ? "a pasta" : "o arquivo";
    if (!window.confirm("Mover " + what + " “" + entry.name + "” para a lixeira?")) return;
    try {
      await api("/api/files/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: entry.path }),
      });
      await load(parentPath(entry.path));
      setStatus("Movido para a lixeira (dá para restaurar em Lixeira).");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function restoreEntry(entry) {
    try {
      await api("/api/files/restore", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: entry.path, folder: "." }),
      });
      await loadTrash();
      setStatus("Restaurado: " + entry.name);
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function showMode(mode) {
    const isEdit = mode === "edit";
    const isSheet = mode === "sheet";
    const isAudio = mode === "audio";
    el.fileEditor.hidden = !isEdit;
    el.sheetView.hidden = !isSheet;
    el.audioView.hidden = !isAudio;
    el.filePreview.hidden = isEdit || isSheet || isAudio;
    el.fileSave.hidden = !isEdit;
    el.sheetSave.hidden = !isSheet;
    el.sheetSave.disabled = !!(state.table && state.table.truncated);
    if (!isAudio) {
      try {
        el.audioPlayer.pause();
      } catch (_) {
        /* sem player ainda */
      }
    }
  }

  function resetView() {
    state.current = null;
    state.newPath = null;
    state.table = null;
    state.tableDirty = false;
    state.audio = null;
    state.searching = false;
    el.fileName.textContent = "Nenhum arquivo aberto";
    el.fileMeta.textContent = "";
    el.fileEditor.value = "";
    el.filePreview.textContent = "";
    el.fileToggleText.hidden = true;
    el.audioPlayer.removeAttribute("src");
    el.audioSegments.innerHTML = "";
    showMode("preview");
    el.filePreview.textContent = "Escolha um arquivo à esquerda para ver o conteúdo.";
    setStatus("");
  }

  function metaLine(kind, size, extra) {
    return (KIND_LABEL[kind] || kind || "arquivo") + " · " + humanSize(size) + (extra || "");
  }

  async function openFile(path, options) {
    const forceText = !!(options && options.forceText);
    if (!confirmDiscard()) return;
    setStatus("Abrindo…");
    try {
      const listing = await api("/api/files?path=" + encodeURIComponent(parentPath(path)));
      const entry = (listing.entries || []).find((item) => item.path === path);
      const kind = entry ? entry.kind : "text";
      if (!forceText && kind === "spreadsheet") return openTable(path);
      if (!forceText && kind === "csv") return openTable(path);
      if (kind === "audio") return openAudio(path);
      if (TEXT_KINDS.has(kind) || forceText) return openText(path, kind);
      return openPreview(path);
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function openText(path, kind) {
    const raw = await api("/api/files/raw?path=" + encodeURIComponent(path));
    state.current = { path, kind, editable: true };
    state.newPath = null;
    state.table = null;
    state.tableDirty = false;
    el.fileName.textContent = baseName(raw.label || path);
    el.fileMeta.textContent = metaLine(kind, raw.size, raw.truncated ? " · prévia parcial" : "");
    el.fileEditor.value = raw.text;
    showMode("edit");
    if (kind === "csv") {
      el.fileToggleText.hidden = false;
      el.fileToggleText.textContent = "Ver como tabela";
      el.fileToggleText.dataset.action = "table";
    } else {
      el.fileToggleText.hidden = true;
    }
    el.fileEditor.focus();
    setStatus("Editando — clique em Salvar para gravar.");
  }

  async function openPreview(path) {
    const file = await api("/api/files/read?path=" + encodeURIComponent(path));
    state.current = { path, kind: file.kind, editable: false };
    state.newPath = null;
    state.table = null;
    state.tableDirty = false;
    el.fileToggleText.hidden = true;
    el.fileName.textContent = baseName(file.path || path);
    const meta = file.meta || {};
    const size = meta.size || (meta.size_mb ? meta.size_mb * 1024 * 1024 : 0);
    const extras = [];
    if (file.truncated) extras.push("prévia parcial");
    if (meta.ocr) extras.push("lido com OCR");
    el.fileMeta.textContent = metaLine(file.kind, size, extras.length ? " · " + extras.join(" · ") : "");
    el.filePreview.textContent =
      file.text || file.summary || "(não encontrei texto nesse arquivo)";
    showMode("preview");
    setStatus(meta.ocr ? "PDF escaneado: texto extraído por OCR local." : "");
  }

  // -------------------------------------------------------------- planilhas

  function colName(index) {
    let name = "";
    let value = index;
    do {
      name = String.fromCharCode(65 + (value % 26)) + name;
      value = Math.floor(value / 26) - 1;
    } while (value >= 0);
    return name;
  }

  async function openTable(path, sheet) {
    if (!confirmDiscard()) return;
    setStatus("Abrindo planilha…");
    try {
      const suffix = sheet ? "&sheet=" + encodeURIComponent(sheet) : "";
      const data = await api(
        "/api/files/table?path=" + encodeURIComponent(path) + suffix
      );
      state.current = { path, kind: data.kind, editable: true };
      state.newPath = null;
      state.table = {
        path,
        kind: data.kind,
        sheet: data.sheet,
        rows: (data.rows || []).map((row) => row.slice()),
        sheets: data.sheets || [],
        total_rows: data.total_rows || (data.rows || []).length,
        total_cols: data.total_cols || 0,
        truncated: !!data.truncated,
      };
      state.tableDirty = false;
      el.fileName.textContent = baseName(path);
      el.fileMeta.textContent =
        (KIND_LABEL[data.kind] || "tabela") +
        " · " +
        state.table.total_rows +
        " × " +
        state.table.total_cols +
        (state.table.truncated ? " · grande" : "");
      renderSheetTabs();
      renderGrid();
      showMode("sheet");
      if (data.kind === "csv") {
        el.fileToggleText.hidden = false;
        el.fileToggleText.textContent = "Editar como texto";
        el.fileToggleText.dataset.action = "text";
      } else {
        el.fileToggleText.hidden = true;
      }
      setStatus(
        state.table.truncated
          ? "Arquivo grande: edição desativada para não perder dados. Abra no Excel/LibreOffice."
          : state.table.kind === "csv"
            ? "Clique nas células para editar. Enter desce uma linha."
            : "Clique nas células para editar. Enter desce uma linha. Fórmulas são salvas como valores."
      );
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function renderSheetTabs() {
    el.sheetTabs.innerHTML = "";
    if (!state.table) return;
    for (const sheet of state.table.sheets) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "sheet-tab" + (sheet.name === state.table.sheet ? " active" : "");
      button.textContent = sheet.name;
      button.title = sheet.rows + " linhas × " + sheet.cols + " colunas";
      button.addEventListener("click", () => {
        if (sheet.name === state.table.sheet) return;
        openTable(state.table.path, sheet.name);
      });
      el.sheetTabs.appendChild(button);
    }
    if (state.table.kind === "spreadsheet") {
      const add = document.createElement("button");
      add.type = "button";
      add.className = "sheet-tab add";
      add.textContent = "+";
      add.title = "Nova aba";
      add.addEventListener("click", createSheet);
      el.sheetTabs.appendChild(add);
    }
  }

  function createSheet() {
    const name = window.prompt("Nome da nova aba:", "Resumo");
    if (!name || !name.trim()) return;
    const clean = name.trim().slice(0, 31);
    if (state.table.sheets.some((sheet) => sheet.name === clean)) {
      openTable(state.table.path, clean);
      return;
    }
    state.table.sheets.push({ name: clean, rows: 0, cols: 0 });
    state.table.sheet = clean;
    state.table.rows = [[""]];
    state.table.total_rows = 1;
    state.table.total_cols = 1;
    state.table.truncated = false;
    state.tableDirty = true;
    renderSheetTabs();
    renderGrid();
    setStatus("Aba “" + clean + "” criada — clique em Salvar planilha.");
  }

  function renderGrid() {
    const table = state.table;
    if (!table) return;
    const rows = table.rows;
    const maxRowLen = rows.reduce((max, row) => Math.max(max, row.length), 0);
    const totalCols = Math.max(table.total_cols || 0, maxRowLen, 1);
    const cols = Math.min(totalCols, 16);
    const totalRows = Math.max(table.total_rows || 0, rows.length, 1);
    const shownRows = Math.min(totalRows, 60);

    for (let index = 0; index < shownRows; index++) {
      if (!Array.isArray(rows[index])) rows[index] = [];
      while (rows[index].length < cols) rows[index].push("");
    }

    const fragment = document.createDocumentFragment();
    const head = document.createElement("tr");
    const corner = document.createElement("th");
    corner.className = "sheet-corner";
    head.appendChild(corner);
    for (let col = 0; col < cols; col++) {
      const th = document.createElement("th");
      th.textContent = colName(col);
      head.appendChild(th);
    }
    fragment.appendChild(head);

    for (let row = 0; row < shownRows; row++) {
      const tr = document.createElement("tr");
      const th = document.createElement("th");
      th.textContent = row + 1;
      tr.appendChild(th);
      for (let col = 0; col < cols; col++) {
        const td = document.createElement("td");
        const input = document.createElement("input");
        input.className = "sheet-cell";
        input.value = rows[row][col] === null || rows[row][col] === undefined
          ? ""
          : String(rows[row][col]);
        input.dataset.row = row;
        input.dataset.col = col;
        input.addEventListener("input", () => {
          state.table.rows[row][col] = input.value;
          state.tableDirty = true;
          setStatus("Alterações não salvas…");
        });
        input.addEventListener("keydown", (event) => {
          if (event.key !== "Enter") return;
          event.preventDefault();
          const next = el.sheetGrid.querySelector(
            'input[data-row="' + (row + 1) + '"][data-col="' + col + '"]'
          );
          if (next) next.focus();
          else saveTable();
        });
        td.appendChild(input);
        tr.appendChild(td);
      }
      fragment.appendChild(tr);
    }

    el.sheetGrid.innerHTML = "";
    el.sheetGrid.appendChild(fragment);
  }

  async function saveTable() {
    if (!state.table) return;
    if (state.table.truncated) {
      setStatus("Arquivo grande demais para editar aqui.", true);
      return;
    }
    setStatus("Salvando planilha…");
    try {
      const result = await api("/api/files/table/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          path: state.table.path,
          sheet: state.table.sheet,
          rows: state.table.rows.map((row) =>
            row.map((cell) => (cell === null || cell === undefined ? "" : cell))
          ),
        }),
      });
      state.tableDirty = false;
      const path = state.table.path;
      const sheet = state.table.sheet;
      await load(parentPath(path), { quiet: true });
      await openTable(path, sheet);
      setStatus(result.summary || "Planilha salva.");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  // ------------------------------------------------------------------ áudio

  async function openAudio(path) {
    setStatus("Analisando áudio…");
    try {
      const [file, wave] = await Promise.all([
        api("/api/files/read?path=" + encodeURIComponent(path)),
        api("/api/files/waveform?path=" + encodeURIComponent(path)).catch(() => ({
          peaks: [],
          available: false,
          duration: 0,
        })),
      ]);
      state.current = { path, kind: "audio", editable: false };
      state.newPath = null;
      state.table = null;
      state.tableDirty = false;
      el.fileToggleText.hidden = true;
      const meta = file.meta || {};
      el.fileName.textContent = baseName(file.path || path);
      const extras = [];
      if (meta.language) extras.push(meta.language);
      if (meta.duration) extras.push(fmtTime(meta.duration));
      el.fileMeta.textContent = metaLine("audio", (meta.size_mb || 0) * 1024 * 1024, extras.length ? " · " + extras.join(" · ") : "");
      el.audioPlayer.src = "/api/files/media?path=" + encodeURIComponent(path);
      el.audioPlayer.load();
      state.audio = {
        duration: Number(meta.duration) || Number(wave.duration) || 0,
        peaks: wave.peaks || [],
        segments: meta.segments || [],
        transcript: (file.text || "").trim(),
        summary: file.summary || "",
      };
      renderSegments();
      drawWave();
      showMode("audio");
      if (state.audio.transcript) {
        setStatus("Transcrição local — o áudio não é gravado.");
      } else {
        setStatus(state.audio.summary || "Sem transcrição disponível para este áudio.");
      }
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function renderSegments() {
    el.audioSegments.innerHTML = "";
    if (!state.audio) return;
    const segments = state.audio.segments || [];
    if (segments.length) {
      for (const segment of segments) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "audio-segment";
        const time = document.createElement("span");
        time.className = "audio-time";
        time.textContent = fmtTime(segment.start);
        const text = document.createElement("span");
        text.className = "audio-text";
        text.textContent = segment.text;
        button.append(time, text);
        button.addEventListener("click", () => seekAudio(segment.start));
        el.audioSegments.appendChild(button);
      }
      return;
    }
    if (state.audio.transcript) {
      const paragraph = document.createElement("p");
      paragraph.className = "audio-transcript";
      paragraph.textContent = state.audio.transcript;
      el.audioSegments.appendChild(paragraph);
    } else {
      const note = document.createElement("p");
      note.className = "hint";
      note.textContent =
        state.audio.summary ||
        "Sem transcrição disponível. Instale o faster-whisper para transcrever áudios localmente.";
      el.audioSegments.appendChild(note);
    }
  }

  function seekAudio(seconds) {
    const duration = el.audioPlayer.duration || (state.audio && state.audio.duration) || 0;
    if (!duration) return;
    el.audioPlayer.currentTime = Math.min(Math.max(0, seconds), duration);
    el.audioPlayer.play().catch(() => {});
    drawWave();
  }

  function drawWave() {
    const canvas = el.waveCanvas;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);
    const audio = state.audio || { peaks: [], duration: 0 };
    const duration = el.audioPlayer.duration || audio.duration || 0;
    const progress = duration ? Math.min(1, el.audioPlayer.currentTime / duration) : 0;
    ctx.fillStyle = "rgba(192,132,252,.25)";
    if (!audio.peaks.length) {
      ctx.fillRect(0, height / 2 - 1, width, 2);
      return;
    }
    const bar = width / audio.peaks.length;
    const middle = height / 2;
    for (let index = 0; index < audio.peaks.length; index++) {
      const value = Math.max(0.02, audio.peaks[index]);
      const barHeight = value * (height - 14);
      ctx.fillStyle =
        index / audio.peaks.length <= progress
          ? "#c084fc"
          : "rgba(156,147,184,.42)";
      ctx.fillRect(
        index * bar,
        middle - barHeight / 2,
        Math.max(1, bar * 0.62),
        barHeight
      );
    }
    if (progress > 0) {
      ctx.fillStyle = "#f472b6";
      ctx.fillRect(progress * width - 1, 0, 2, height);
    }
  }

  // ------------------------------------------------------------ ações gerais

  function newFile() {
    const name = window.prompt(
      "Nome do novo arquivo (ex.: notas.txt, gastos.csv, cartas.md):",
      "notas.txt"
    );
    if (!name) return;
    if (!confirmDiscard()) return;
    const path = joinPath(state.path, name.trim());
    const suffix = (path.split(".").pop() || "").toLowerCase();
    if (!EDITABLE_SUFFIXES.includes(suffix)) {
      setStatus("Para editar texto use .txt, .md, .csv, .json, .py, .js, .html etc.", true);
      return;
    }
    state.newPath = path;
    state.current = null;
    state.table = null;
    state.tableDirty = false;
    el.fileToggleText.hidden = true;
    el.fileName.textContent = baseName(path) + " (novo)";
    el.fileMeta.textContent = "será criado em " + state.path;
    el.fileEditor.value = "";
    showMode("edit");
    el.fileEditor.focus();
    setStatus("Escreva o conteúdo e clique em Salvar.");
  }

  async function saveFile() {
    const path = state.newPath || (state.current && state.current.path);
    if (!path) return;
    setStatus("Salvando…");
    try {
      const result = await api("/api/files/write", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path, content: el.fileEditor.value }),
      });
      state.current = { path, kind: result.kind, editable: true };
      state.newPath = null;
      await load(parentPath(path), { quiet: true });
      await openFile(path);
      setStatus("Salvo às " + new Date().toLocaleTimeString("pt-BR"));
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function newFolder() {
    const name = window.prompt("Nome da nova pasta:");
    if (!name) return;
    try {
      await api(
        "/api/files/folder?path=" + encodeURIComponent(joinPath(state.path, name.trim())),
        { method: "POST" }
      );
      await load(state.path);
      setStatus("Pasta criada.");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function uploadFiles(fileList) {
    if (!fileList || !fileList.length || state.inTrash) return;
    setStatus("Enviando…");
    let done = 0;
    for (const file of fileList) {
      const body = new FormData();
      body.append("file", file, file.name);
      const url =
        "/api/files/upload?path=" + encodeURIComponent(state.path) + "&overwrite=false";
      try {
        await api(url, { method: "POST", body });
        done++;
      } catch (err) {
        if (/já existe/i.test(err.message) && window.confirm("Já existe " + file.name + ". Substituir?")) {
          const retry = new FormData();
          retry.append("file", file, file.name);
          try {
            await api(
              "/api/files/upload?path=" +
                encodeURIComponent(state.path) +
                "&overwrite=true",
              { method: "POST", body: retry }
            );
            done++;
          } catch (second) {
            setStatus(second.message, true);
          }
        } else {
          setStatus(err.message, true);
        }
      }
    }
    el.fileUpload.value = "";
    await load(state.path);
    setStatus(done ? done + " arquivo(s) enviado(s)." : "Nenhum arquivo enviado.");
  }

  function renderSearch(data) {
    el.filesList.innerHTML = "";
    state.searching = true;
    el.filesList.appendChild(
      (() => {
        const head = document.createElement("li");
        head.className = "files-empty hint";
        head.textContent =
          (data.matches || []).length +
          " ocorrência(s) para “" + data.query + "” em " + data.path;
        return head;
      })()
    );
    for (const match of data.matches || []) {
      const li = document.createElement("li");
      li.className = "file-item";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "file-row search-hit";
      const name = document.createElement("span");
      name.className = "file-name";
      name.textContent = match.path + ":" + match.line;
      const sub = document.createElement("span");
      sub.className = "file-sub";
      sub.textContent = match.text;
      button.append(name, sub);
      button.addEventListener("click", () => openFile(match.path));
      li.appendChild(button);
      el.filesList.appendChild(li);
    }
  }

  async function search() {
    const query = el.filesSearch.value.trim();
    if (!query) {
      await load(state.path);
      return;
    }
    setStatus("Procurando…");
    try {
      const data = await api(
        "/api/files/search?q=" + encodeURIComponent(query) +
          "&path=" + encodeURIComponent(state.path)
      );
      renderSearch(data);
      setStatus("");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function startWatching() {
    stopWatching();
    state.watchTimer = window.setInterval(async () => {
      if (!el.filesDialog.open || state.inTrash || state.searching) return;
      if (document.hidden) return;
      try {
        const data = await api(
          "/api/files/recent?since=" +
            state.lastLoad +
            "&path=" +
            encodeURIComponent(state.path)
        );
        if (!data.count) return;
        const ok = await load(state.path, { quiet: true });
        if (ok) {
          const first = (data.entries && data.entries[0] && data.entries[0].name) || "";
          setStatus(
            data.count > 1
              ? data.count + " arquivos novos (ex.: " + first + ")"
              : "Novo arquivo: " + first
          );
        }
      } catch (_) {
        /* pasta temporariamente indisponível */
      }
    }, 5000);
  }

  function stopWatching() {
    if (state.watchTimer) {
      window.clearInterval(state.watchTimer);
      state.watchTimer = null;
    }
  }

  function openFiles() {
    if (!el.filesDialog.open) el.filesDialog.showModal();
    resetView();
    load(state.path);
    startWatching();
  }

  // ------------------------------------------------------------ aprendizados

  function notifyConfig() {
    if (typeof window.mikoRefreshConfig === "function") window.mikoRefreshConfig();
  }

  function updateLearningCount(stats) {
    const count = stats ? stats.total : 0;
    const info = $("#infoLearning");
    if (info) info.textContent = count + " item(ns)";
  }

  function renderLearning(items) {
    el.learningList.innerHTML = "";
    if (!items.length) {
      const empty = document.createElement("li");
      empty.className = "files-empty hint";
      empty.textContent =
        "Nada aprendido ainda. Diga “lembre que eu gosto de café” no chat ou ensine aqui.";
      el.learningList.appendChild(empty);
      return;
    }
    for (const item of items) {
      const li = document.createElement("li");
      li.className = "learning-item";
      const kind = document.createElement("span");
      kind.className = "learning-kind";
      kind.textContent = LEARNING_KIND[item.kind] || item.kind;
      const text = document.createElement("span");
      text.className = "learning-text";
      text.textContent = item.content;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "icon learning-remove";
      remove.title = "Esquecer este item";
      remove.setAttribute("aria-label", "Esquecer este item");
      remove.textContent = "✕";
      remove.addEventListener("click", () => removeLearning(item.id));
      li.append(kind, text, remove);
      el.learningList.appendChild(li);
    }
  }

  async function refreshLearning() {
    try {
      const data = await api("/api/learning");
      renderLearning(data.items || []);
      updateLearningCount(data.stats);
      notifyConfig();
    } catch (err) {
      const li = document.createElement("li");
      li.className = "files-empty bad";
      li.textContent = err.message;
      el.learningList.appendChild(li);
    }
  }

  async function removeLearning(id) {
    try {
      await api("/api/learning/" + id, { method: "DELETE" });
      await refreshLearning();
    } catch (err) {
      window.alert(err.message);
    }
  }

  async function addLearning(event) {
    event.preventDefault();
    const content = el.learningInput.value.trim();
    if (!content) return;
    try {
      await api("/api/learning", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content, kind: "preference" }),
      });
      el.learningInput.value = "";
      await refreshLearning();
    } catch (err) {
      window.alert(err.message);
    }
  }

  async function wipeLearning() {
    if (!window.confirm("Apagar todos os aprendizados? Isso não afeta o histórico da conversa.")) {
      return;
    }
    try {
      await api("/api/learning/wipe", { method: "POST" });
      await refreshLearning();
    } catch (err) {
      window.alert(err.message);
    }
  }

  function openLearning() {
    if (!el.learningDialog.open) el.learningDialog.showModal();
    refreshLearning();
  }

  // ---------------------------------------------------------------- eventos

  el.filesUp.addEventListener("click", () => load(parentPath(state.path)));
  el.filesNewFile.addEventListener("click", newFile);
  el.filesNewFolder.addEventListener("click", newFolder);
  el.filesTrash.addEventListener("click", () => {
    if (state.inTrash) load(state.path);
    else loadTrash();
  });
  el.fileSave.addEventListener("click", saveFile);
  el.sheetSave.addEventListener("click", saveTable);
  el.fileToggleText.addEventListener("click", () => {
    if (!state.current) return;
    if (el.fileToggleText.dataset.action === "table") {
      openTable(state.current.path);
    } else {
      openFile(state.current.path, { forceText: true });
    }
  });
  el.fileUpload.addEventListener("change", () => uploadFiles(el.fileUpload.files));
  el.filesSearchBtn.addEventListener("click", search);
  el.filesSearch.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      search();
    }
  });
  el.learningForm.addEventListener("submit", addLearning);
  el.btnWipeLearning.addEventListener("click", wipeLearning);

  el.audioPlayer.addEventListener("timeupdate", drawWave);
  el.audioPlayer.addEventListener("loadedmetadata", drawWave);
  el.audioPlayer.addEventListener("ended", drawWave);
  el.audioPlayer.addEventListener("error", () => {
    if (!state.audio) return;
    setStatus(
      "O navegador não conseguiu tocar este formato. A transcrição continua disponível.",
      true
    );
  });
  el.waveCanvas.addEventListener("click", (event) => {
    const rect = el.waveCanvas.getBoundingClientRect();
    if (!rect.width) return;
    const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
    const duration =
      el.audioPlayer.duration || (state.audio && state.audio.duration) || 0;
    if (!duration) return;
    el.audioPlayer.currentTime = ratio * duration;
    drawWave();
  });

  el.filesDialog.addEventListener("dragover", (event) => {
    if (state.inTrash) return;
    event.preventDefault();
    el.filesDialog.classList.add("dragging");
  });
  el.filesDialog.addEventListener("dragleave", (event) => {
    if (event.target === el.filesDialog) el.filesDialog.classList.remove("dragging");
  });
  el.filesDialog.addEventListener("drop", (event) => {
    event.preventDefault();
    el.filesDialog.classList.remove("dragging");
    if (state.inTrash) return;
    uploadFiles(event.dataTransfer && event.dataTransfer.files);
  });
  el.filesDialog.addEventListener("close", stopWatching);
  el.filesDialog.addEventListener("cancel", (event) => {
    if (!confirmDiscard()) event.preventDefault();
  });
  const closeButton = el.filesDialog.querySelector('button[value="cancel"]');
  if (closeButton) {
    closeButton.addEventListener("click", (event) => {
      if (!confirmDiscard()) event.preventDefault();
    });
  }

  window.addEventListener("miko:learning", refreshLearning);

  window.mikoLibrary = {
    openFiles,
    openLearning,
    refreshLearning,
    refreshFiles: () => load(state.path),
  };
})();
