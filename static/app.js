const TOOLS = {
  extract: {
    title: "Extrair páginas",
    desc: "Selecione e baixe apenas as páginas que precisa.",
    uploadTitle: "Enviar PDF",
    multi: false,
    button: "Extrair e baixar",
    type: "pages",
    outputModes: true,
  },
  remove: {
    title: "Remover páginas",
    desc: "Exclua páginas indesejadas e mantenha o restante.",
    uploadTitle: "Enviar PDF",
    multi: false,
    button: "Remover e baixar",
    type: "pages",
    pageLabel: "Páginas para remover",
  },
  split: {
    title: "Dividir PDF",
    desc: "Separe o documento em vários arquivos.",
    uploadTitle: "Enviar PDF",
    multi: false,
    button: "Dividir e baixar",
    type: "split",
  },
  merge: {
    title: "Juntar PDFs",
    desc: "Combine vários PDFs em um único arquivo.",
    uploadTitle: "Enviar PDFs",
    multi: true,
    button: "Juntar e baixar",
    type: "merge",
    dropHint: "Selecione dois ou mais PDFs (pode adicionar mais depois)",
  },
  rotate: {
    title: "Girar páginas",
    desc: "Rotacione páginas em 90°, 180° ou 270°.",
    uploadTitle: "Enviar PDF",
    multi: false,
    button: "Girar e baixar",
    type: "rotate",
  },
  reorder: {
    title: "Reordenar páginas",
    desc: "Defina uma nova ordem para todas as páginas.",
    uploadTitle: "Enviar PDF",
    multi: false,
    button: "Reordenar e baixar",
    type: "reorder",
  },
  protect: {
    title: "Proteger com senha",
    desc: "Adicione senha de abertura ao PDF.",
    uploadTitle: "Enviar PDF",
    multi: false,
    button: "Proteger e baixar",
    type: "password",
    passwordLabel: "Nova senha",
    passwordConfirm: true,
  },
  unlock: {
    title: "Remover senha",
    desc: "Desbloqueie um PDF protegido (é necessário saber a senha).",
    uploadTitle: "Enviar PDF",
    multi: false,
    button: "Desbloquear e baixar",
    type: "password",
    passwordLabel: "Senha atual",
  },
};

const state = {
  tool: "extract",
  files: [],
  totalPages: 0,
  selectedPages: new Set(),
  syncing: false,
};

const $ = (id) => document.getElementById(id);

function show(el) { el.classList.remove("hidden"); }
function hide(el) { el.classList.add("hidden"); }

function showError(el, msg) { el.textContent = msg; show(el); }
function hideError(el) { hide(el); el.textContent = ""; }

function pagesToRanges(pages) {
  if (!pages.length) return "";
  const ranges = [];
  let start = pages[0], end = pages[0];
  for (let i = 1; i < pages.length; i++) {
    if (pages[i] === end + 1) end = pages[i];
    else {
      ranges.push(start === end ? `${start}` : `${start}-${end}`);
      start = end = pages[i];
    }
  }
  ranges.push(start === end ? `${start}` : `${start}-${end}`);
  return ranges.join(", ");
}

function parsePagesInput(spec, total) {
  const pages = [], seen = new Set();
  for (const part of spec.split(",")) {
    const t = part.trim();
    if (!t) continue;
    if (t.includes("-")) {
      const m = t.match(/^(\d+)\s*-\s*(\d+)$/);
      if (!m) throw new Error(`Intervalo inválido: "${t}"`);
      const a = +m[1], b = +m[2];
      if (a > b) throw new Error(`Intervalo inválido: "${t}"`);
      for (let p = a; p <= b; p++) {
        if (p < 1 || p > total) throw new Error(`Página ${p} fora do intervalo (1–${total})`);
        if (!seen.has(p)) { seen.add(p); pages.push(p); }
      }
    } else if (/^\d+$/.test(t)) {
      const p = +t;
      if (p < 1 || p > total) throw new Error(`Página ${p} fora do intervalo (1–${total})`);
      if (!seen.has(p)) { seen.add(p); pages.push(p); }
    } else throw new Error(`Página inválida: "${t}"`);
  }
  if (!pages.length) throw new Error("Informe ao menos uma página.");
  return pages;
}

function closeSidebar() {
  $("sidebar").classList.remove("open");
  $("sidebar-overlay").classList.remove("visible");
  $("sidebar-overlay").classList.add("hidden");
  $("menu-toggle").setAttribute("aria-expanded", "false");
  document.body.style.overflow = "";
}

function openSidebar() {
  $("sidebar").classList.add("open");
  const overlay = $("sidebar-overlay");
  overlay.classList.remove("hidden");
  requestAnimationFrame(() => overlay.classList.add("visible"));
  $("menu-toggle").setAttribute("aria-expanded", "true");
  document.body.style.overflow = "hidden";
}

function isMobileLayout() {
  return window.matchMedia("(max-width: 767px)").matches;
}

function updateLayoutState() {
  const main = document.querySelector(".workspace-main");
  const optionsVisible = !$("section-options").classList.contains("hidden");
  main?.classList.toggle("has-options", optionsVisible && state.files.length > 0);

  const actionVisible = !$("section-action").classList.contains("hidden");
  const mobileBar = $("mobile-action-bar");
  if (isMobileLayout() && actionVisible) {
    mobileBar.classList.add("visible");
    mobileBar.classList.remove("hidden");
  } else {
    mobileBar.classList.remove("visible");
    mobileBar.classList.add("hidden");
  }
}

function enableSection(el) {
  el.classList.remove("card-disabled");
  el.querySelectorAll("input, button, textarea, select").forEach((n) => { n.disabled = false; });
}

function disableSection(el) {
  el.classList.add("card-disabled");
  el.querySelectorAll("input, button, textarea, select").forEach((n) => { n.disabled = true; });
}

function buildToolNav() {
  const nav = $("tool-nav");
  nav.innerHTML = "";
  for (const [id, tool] of Object.entries(TOOLS)) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `tool-btn${id === state.tool ? " active" : ""}`;
    btn.dataset.tool = id;
    btn.textContent = tool.title;
    btn.addEventListener("click", () => {
      switchTool(id);
      if (isMobileLayout()) closeSidebar();
    });
    nav.appendChild(btn);
  }
}

function switchTool(toolId) {
  if (toolId !== state.tool && state.files.length) {
    clearSession();
  }
  state.tool = toolId;
  state.selectedPages.clear();
  document.querySelectorAll(".tool-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tool === toolId);
  });
  const tool = TOOLS[toolId];
  $("tool-title").textContent = tool.title;
  $("tool-desc").textContent = tool.desc;
  $("mobile-tool-title").textContent = tool.title;
  $("upload-title").textContent = tool.uploadTitle;
  $("dropzone-title").textContent = tool.multi
    ? "Arraste os PDFs aqui ou clique para selecionar"
    : "Arraste o PDF aqui ou clique para selecionar";
  $("dropzone-hint").textContent = tool.dropHint || "Arquivos .pdf";
  $("file-input").multiple = !!tool.multi;
  $("btn-process-label").textContent = tool.button;
  $("btn-process-mobile-label").textContent = tool.button;
  renderOptions();
  updateProcessButton();
  updateLayoutState();
}

function renderFileList() {
  const list = $("file-list");
  const actions = $("upload-actions");

  if (!state.files.length) {
    hide(list);
    hide(actions);
    show($("dropzone-content"));
    return;
  }

  hide($("dropzone-content"));
  show(list);
  show(actions);
  list.innerHTML = "";

  state.files.forEach((file, index) => {
    const item = document.createElement("div");
    item.className = "file-item";
    item.innerHTML = `
      <div class="file-icon">PDF</div>
      <div class="file-details">
        <strong>${file.filename}</strong>
        <span>${file.encrypted ? "Protegido por senha" : `${file.total_pages} página${file.total_pages !== 1 ? "s" : ""}`}</span>
      </div>
      ${state.tool === "merge" ? `
        <div class="file-order-btns">
          <button type="button" class="btn-icon" data-move="up" data-index="${index}" title="Subir" ${index === 0 ? "disabled" : ""}>↑</button>
          <button type="button" class="btn-icon" data-move="down" data-index="${index}" title="Descer" ${index === state.files.length - 1 ? "disabled" : ""}>↓</button>
        </div>` : ""}
    `;
    list.appendChild(item);
  });

  list.querySelectorAll("[data-move]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const i = +btn.dataset.index;
      const dir = btn.dataset.move === "up" ? -1 : 1;
      const j = i + dir;
      if (j < 0 || j >= state.files.length) return;
      [state.files[i], state.files[j]] = [state.files[j], state.files[i]];
      renderFileList();
      updateProcessButton();
    });
  });

  if (state.tool !== "merge" && state.files[0]) {
    state.totalPages = state.files[0].total_pages;
  }
}

function renderPageGrid(container) {
  container.innerHTML = "";
  const toolbar = document.createElement("div");
  toolbar.className = "visual-toolbar";
  toolbar.innerHTML = `
    <button type="button" class="btn-ghost btn-sm" id="dyn-select-all">Selecionar todas</button>
    <button type="button" class="btn-ghost btn-sm" id="dyn-clear-all">Limpar</button>
  `;
  const grid = document.createElement("div");
  grid.className = "page-grid";
  grid.id = "page-grid";

  for (let i = 1; i <= state.totalPages; i++) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `page-btn${state.selectedPages.has(i) ? " selected" : ""}`;
    btn.dataset.page = i;
    btn.textContent = i;
    btn.addEventListener("click", () => {
      state.selectedPages.has(i) ? state.selectedPages.delete(i) : state.selectedPages.add(i);
      syncPageUI();
      updateProcessButton();
    });
    grid.appendChild(btn);
  }

  container.appendChild(toolbar);
  container.appendChild(grid);

  toolbar.querySelector("#dyn-select-all").addEventListener("click", () => {
    state.selectedPages = new Set(Array.from({ length: state.totalPages }, (_, k) => k + 1));
    syncPageUI();
    updateProcessButton();
  });
  toolbar.querySelector("#dyn-clear-all").addEventListener("click", () => {
    state.selectedPages.clear();
    syncPageUI();
    updateProcessButton();
  });
}

function syncPageUI() {
  const input = $("pages-input");
  if (!input) return;
  state.syncing = true;
  const sorted = [...state.selectedPages].sort((a, b) => a - b);
  input.value = pagesToRanges(sorted);
  document.querySelectorAll(".page-btn").forEach((btn) => {
    btn.classList.toggle("selected", state.selectedPages.has(+btn.dataset.page));
  });
  const summary = $("page-summary");
  if (summary) {
    summary.textContent = sorted.length
      ? `${pagesToRanges(sorted)} (${sorted.length} pág.)`
      : "Nenhuma selecionada";
  }
  state.syncing = false;
}

function renderOptions() {
  const section = $("section-options");
  const body = $("options-body");
  const tool = TOOLS[state.tool];

  if (!state.files.length || (state.tool === "merge" && state.files.length < 2)) {
    hide(section);
    return;
  }

  if (state.tool !== "merge" && state.files[0]?.encrypted && state.tool !== "unlock") {
    body.innerHTML = `<div class="alert">Este PDF está protegido. Use <strong>Remover senha</strong> antes de outras operações.</div>`;
    show(section);
    enableSection(section);
    return;
  }

  show(section);
  enableSection(section);
  body.innerHTML = "";

  if (tool.type === "pages") {
    body.innerHTML = `
      <div class="tabs inner-tabs">
        <button type="button" class="tab active" data-panel="ranges">Por intervalo</button>
        <button type="button" class="tab" data-panel="visual">Seleção visual</button>
      </div>
      <div class="tab-panel active" id="opt-ranges">
        <label class="label" for="pages-input">${tool.pageLabel || "Páginas"}</label>
        <input type="text" id="pages-input" class="input" placeholder="Ex: 1-8, 14-17, 21">
        <p class="hint">Números (<code>21</code>) ou intervalos (<code>10-15</code>), separados por vírgula.</p>
      </div>
      <div class="tab-panel" id="opt-visual"></div>
      <div class="selection-summary"><span class="summary-label">Selecionadas:</span> <span id="page-summary">Nenhuma</span></div>
      ${tool.outputModes ? `
        <div class="output-options" style="margin-top:1rem">
          <label class="radio-card"><input type="radio" name="output-mode" value="single" checked>
            <div class="radio-card-body"><strong>Um único PDF</strong><span>Todas as páginas em um arquivo</span></div>
          </label>
          <label class="radio-card"><input type="radio" name="output-mode" value="separate">
            <div class="radio-card-body"><strong>Arquivos separados (ZIP)</strong><span>Uma página por PDF</span></div>
          </label>
        </div>` : ""}
    `;
    renderPageGrid($("opt-visual"));
    const input = $("pages-input");
    input.addEventListener("input", () => {
      if (state.syncing) return;
      try {
        state.selectedPages = new Set(parsePagesInput(input.value, state.totalPages));
        syncPageUI();
      } catch {
        state.selectedPages.clear();
        $("page-summary").textContent = "Inválido";
      }
      updateProcessButton();
    });
    body.querySelectorAll(".inner-tabs .tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        body.querySelectorAll(".inner-tabs .tab").forEach((t) => t.classList.remove("active"));
        body.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
        tab.classList.add("active");
        $(`opt-${tab.dataset.panel}`).classList.add("active");
      });
    });
  }

  if (tool.type === "split") {
    body.innerHTML = `
      <div class="output-options">
        <label class="radio-card"><input type="radio" name="split-mode" value="all" checked>
          <div class="radio-card-body"><strong>Cada página separada</strong><span>Gera um PDF por página em um ZIP</span></div>
        </label>
        <label class="radio-card"><input type="radio" name="split-mode" value="ranges">
          <div class="radio-card-body"><strong>Por intervalos</strong><span>Cada intervalo vira um PDF no ZIP</span></div>
        </label>
      </div>
      <div class="hidden" id="split-ranges-wrap" style="margin-top:1rem">
        <label class="label" for="split-ranges">Intervalos</label>
        <input type="text" id="split-ranges" class="input" placeholder="Ex: 1-10, 11-20, 21-30">
        <p class="hint">Cada parte separada por vírgula gera um arquivo.</p>
      </div>
    `;
    body.querySelectorAll('input[name="split-mode"]').forEach((r) => {
      r.addEventListener("change", () => {
        document.getElementById("split-ranges-wrap").classList.toggle("hidden", r.value !== "ranges" || !r.checked);
        updateProcessButton();
      });
    });
  }

  if (tool.type === "merge") {
    body.innerHTML = `
      <p class="hint">Ordem dos arquivos no PDF final (use ↑ ↓ para reorganizar):</p>
      <ol class="merge-order" id="merge-order"></ol>
    `;
    const ol = $("merge-order");
    state.files.forEach((f) => {
      const li = document.createElement("li");
      li.textContent = f.filename;
      ol.appendChild(li);
    });
  }

  if (tool.type === "rotate") {
    body.innerHTML = `
      <label class="label" for="rotate-angle">Rotação</label>
      <select id="rotate-angle" class="input">
        <option value="90">90° horário</option>
        <option value="180">180°</option>
        <option value="270">90° anti-horário (270°)</option>
      </select>
      <div class="output-options" style="margin-top:1rem">
        <label class="radio-card"><input type="radio" name="rotate-scope" value="all" checked>
          <div class="radio-card-body"><strong>Todas as páginas</strong></div>
        </label>
        <label class="radio-card"><input type="radio" name="rotate-scope" value="selected">
          <div class="radio-card-body"><strong>Páginas selecionadas</strong></div>
        </label>
      </div>
      <div class="hidden" id="rotate-pages-wrap" style="margin-top:1rem">
        <label class="label" for="pages-input">Páginas para girar</label>
        <input type="text" id="pages-input" class="input" placeholder="Ex: 1, 3-5">
      </div>
    `;
    body.querySelectorAll('input[name="rotate-scope"]').forEach((r) => {
      r.addEventListener("change", () => {
        $("rotate-pages-wrap").classList.toggle("hidden", r.value !== "selected" || !r.checked);
        updateProcessButton();
      });
    });
  }

  if (tool.type === "reorder") {
    body.innerHTML = `
      <label class="label" for="order-input">Nova ordem (todas as ${state.totalPages} páginas)</label>
      <input type="text" id="order-input" class="input" placeholder="Ex: 3, 1, 2, 4-${state.totalPages}">
      <p class="hint">Liste todas as páginas na ordem desejada. Use intervalos para facilitar.</p>
    `;
  }

  if (tool.type === "password") {
    body.innerHTML = `
      <label class="label" for="password-input">${tool.passwordLabel}</label>
      <input type="password" id="password-input" class="input" autocomplete="new-password">
      ${tool.passwordConfirm ? `
        <label class="label" for="password-confirm" style="margin-top:0.75rem">Confirmar senha</label>
        <input type="password" id="password-confirm" class="input" autocomplete="new-password">
      ` : ""}
    `;
    body.querySelectorAll("input").forEach((i) => i.addEventListener("input", updateProcessButton));
  }

  updateProcessButton();
}

function updateProcessButton() {
  const btn = $("btn-process");
  const action = $("section-action");
  const tool = TOOLS[state.tool];

  if (!state.files.length) {
    hide(action);
    updateLayoutState();
    return;
  }

  show(action);
  enableSection(action);

  let ready = true;

  if (tool.type === "merge") ready = state.files.length >= 2;
  if (tool.type === "pages") ready = state.selectedPages.size > 0;
  if (tool.type === "split") {
    const mode = document.querySelector('input[name="split-mode"]:checked')?.value;
    if (mode === "ranges") ready = !!$("split-ranges")?.value.trim();
  }
  if (tool.type === "rotate") {
    const scope = document.querySelector('input[name="rotate-scope"]:checked')?.value;
    if (scope === "selected") {
      try {
        parsePagesInput($("pages-input")?.value || "", state.totalPages);
      } catch { ready = false; }
    }
  }
  if (tool.type === "reorder") ready = !!$("order-input")?.value.trim();
  if (tool.type === "password") {
    const pwd = $("password-input")?.value || "";
    if (tool.passwordConfirm) {
      ready = pwd.length > 0 && pwd === ($("password-confirm")?.value || "");
    } else {
      ready = pwd.length > 0;
    }
  }
  if (state.files[0]?.encrypted && state.tool !== "unlock") ready = false;

  btn.disabled = !ready;
  const btnMobile = $("btn-process-mobile");
  if (btnMobile) btnMobile.disabled = !ready;
  updateLayoutState();
}

async function uploadFiles(fileList) {
  const incoming = [...fileList].filter((f) => f.name.toLowerCase().endsWith(".pdf"));
  if (!incoming.length) {
    showError($("upload-error"), "Selecione arquivo(s) PDF válido(s).");
    return;
  }

  const tool = TOOLS[state.tool];
  const toAnalyze = tool.multi ? incoming : [incoming[0]];

  hideError($("upload-error"));
  hideError($("process-error"));
  hide($("process-success"));
  show($("upload-loading"));

  try {
    if (!tool.multi) {
      state.files = [];
      state.selectedPages.clear();
    }

    for (const file of toAnalyze) {
      const form = new FormData();
      form.append("file", file);

      const res = await fetch("/api/analyze", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erro ao analisar o PDF.");

      state.files.push({
        file,
        filename: data.filename,
        total_pages: data.total_pages,
        encrypted: data.encrypted,
      });
    }

    if (state.tool !== "merge" && state.files[0]) {
      state.totalPages = state.files[0].total_pages;
    }

    renderFileList();
    renderOptions();
    show($("section-options"));
    show($("section-action"));
  } catch (err) {
    showError($("upload-error"), err.message);
  } finally {
    hide($("upload-loading"));
  }
}

function clearSession() {
  state.files = [];
  state.totalPages = 0;
  state.selectedPages.clear();
  $("file-input").value = "";
  hide($("file-list"));
  hide($("upload-actions"));
  hide($("section-options"));
  hide($("section-action"));
  show($("dropzone-content"));
  hideError($("upload-error"));
  hideError($("process-error"));
  hide($("process-success"));
  updateLayoutState();
}

async function processPdf() {
  hideError($("process-error"));
  hide($("process-success"));

  const tool = TOOLS[state.tool];
  const form = new FormData();

  for (const item of state.files) {
    form.append("files", item.file, item.filename);
  }

  form.append("tool", state.tool);

  try {
    if (tool.type === "pages") {
      form.append("pages", pagesToRanges([...state.selectedPages].sort((a, b) => a - b)));
      if (tool.outputModes) {
        form.append("separate", document.querySelector('input[name="output-mode"]:checked')?.value === "separate");
      }
    }
    if (tool.type === "split") {
      form.append("split_mode", document.querySelector('input[name="split-mode"]:checked')?.value || "all");
      if (form.get("split_mode") === "ranges") {
        form.append("pages", $("split-ranges").value.trim());
      }
    }
    if (tool.type === "merge") {
      form.append("file_order", JSON.stringify(state.files.map((f) => f.filename)));
    }
    if (tool.type === "rotate") {
      form.append("angle", $("rotate-angle")?.value || "90");
      const rotateAll = document.querySelector('input[name="rotate-scope"]:checked')?.value === "all";
      form.append("rotate_all", rotateAll);
      if (!rotateAll) form.append("pages", $("pages-input").value.trim());
    }
    if (tool.type === "reorder") form.append("order", $("order-input").value.trim());
    if (tool.type === "password") form.append("password", $("password-input").value);

    $("btn-process").disabled = true;
    $("btn-process-mobile").disabled = true;
    show($("process-spinner"));
    show($("process-spinner-mobile"));

    const res = await fetch("/api/process", { method: "POST", body: form });

    if (!res.ok) {
      const data = await res.json();
      throw new Error(data.detail || "Erro ao processar.");
    }

    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") || "";
    const match = disp.match(/filename="?([^"]+)"?/);
    const filename = match ? match[1] : "resultado.pdf";

    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);

    show($("process-success"));
    $("process-success").textContent = `Download iniciado: ${filename}`;
  } catch (err) {
    showError($("process-error"), err.message);
  } finally {
    hide($("process-spinner"));
    hide($("process-spinner-mobile"));
    updateProcessButton();
  }
}

const dropzone = $("dropzone");
const fileInput = $("file-input");

dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); }
});
dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("dragover"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files);
});

fileInput.addEventListener("change", () => {
  if (fileInput.files.length) uploadFiles(fileInput.files);
});

$("btn-add-file").addEventListener("click", () => fileInput.click());
$("btn-clear-files").addEventListener("click", clearSession);
$("btn-process").addEventListener("click", processPdf);
$("btn-process-mobile").addEventListener("click", processPdf);

$("menu-toggle").addEventListener("click", () => {
  if ($("sidebar").classList.contains("open")) closeSidebar();
  else openSidebar();
});

$("sidebar-close").addEventListener("click", closeSidebar);
$("sidebar-overlay").addEventListener("click", closeSidebar);

window.addEventListener("resize", () => {
  if (!isMobileLayout()) closeSidebar();
  updateLayoutState();
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeSidebar();
});

buildToolNav();
switchTool("extract");
