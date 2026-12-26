const STORAGE_NAME = "mangpai-guide-read-v1";
const state = {
  steps: [], diagrams: [], glossary: [], currentStep: 0,
  filter: "all", query: "", visited: loadVisited(),
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const arrowIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 19 19 5M8 5h11v11"/></svg>';

function escapeHTML(value) {
  return String(value).replace(/[&<>'"]/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
  })[char]);
}

function loadVisited() {
  try {
    const value = JSON.parse(localStorage.getItem(STORAGE_NAME) || "[]");
    return new Set(Array.isArray(value) ? value.filter((item) => typeof item === "string") : []);
  } catch {
    return new Set();
  }
}

function saveVisited() {
  try { localStorage.setItem(STORAGE_NAME, JSON.stringify([...state.visited])); } catch { /* Session state remains usable. */ }
}

async function fetchJSON(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}: ${path}`);
  return response.json();
}

async function loadContent() {
  $("#loadError").hidden = true;
  $("#catalog").hidden = true;
  $("#emptyState").hidden = true;
  $("#libraryStatus").textContent = "正在载入图库……";
  $("#retryLoad").disabled = true;
  try {
    const [steps, diagrams, glossary] = await Promise.all([
      fetchJSON("./content/steps.json"),
      fetchJSON("./content/diagrams.json"),
      fetchJSON("./content/glossary.json"),
    ]);
    state.steps = steps;
    state.diagrams = diagrams;
    state.glossary = glossary;
    state.visited = new Set([...state.visited].filter((id) => diagrams.some((item) => item.id === id)));
    $("#readProgress").max = diagrams.length;
    renderStepper();
    renderStep();
    renderGlossary();
    renderCatalog();
    $("#catalog").hidden = false;
  } catch (error) {
    $("#libraryStatus").textContent = "载入失败";
    $("#loadError").hidden = false;
    $("#loadError").querySelector("p").textContent = `请检查本地文件是否完整，然后重试（${error.message}）。`;
  } finally {
    $("#retryLoad").disabled = false;
  }
}

function diagramById(id) {
  return state.diagrams.find((item) => item.id === id);
}

function renderStepper() {
  $("#stepper").innerHTML = state.steps.map((step, index) => `
    <button class="step-tab" id="step-tab-${index}" type="button" role="tab"
      aria-selected="${index === state.currentStep}" aria-controls="stepPanel"
      tabindex="${index === state.currentStep ? 0 : -1}" data-step="${index}">
      <span class="step-dot" aria-hidden="true"></span>
      <span>${String(index + 1).padStart(2, "0")}　${escapeHTML(step.short)}</span>
    </button>`).join("");
}

function renderStep() {
  const step = state.steps[state.currentStep];
  if (!step) return;
  $$(".step-tab").forEach((tab, index) => {
    const selected = index === state.currentStep;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
  });
  const diagram = diagramById(step.diagramId);
  const href = diagram ? diagram.href : "./diagrams/bazi-system-workflow.html";
  $("#stepPanel").setAttribute("aria-labelledby", `step-tab-${state.currentStep}`);
  $("#stepPanel").innerHTML = `
    <h3>${escapeHTML(step.title)}</h3>
    <p class="step-analogy">${escapeHTML(step.analogy)}</p>
    <div class="step-io">
      <div><strong>读入 / INPUT</strong><p>${escapeHTML(step.input)}</p></div>
      <div><strong>输出 / OUTPUT</strong><p>${escapeHTML(step.output)}</p></div>
    </div>
    <p class="step-plain">${escapeHTML(step.plain)}</p>
    <div class="step-links">
      <a class="arrow-link diagram-link" data-diagram-id="${escapeHTML(step.diagramId)}" href="${href}" target="_blank" rel="noopener">${escapeHTML(step.linkText)}${arrowIcon}</a>
      <button class="underlined-button glossary-open" type="button">查看这一步的术语</button>
    </div>`;
  $("#stepPosition").textContent = `${state.currentStep + 1} / ${state.steps.length}`;
  $("#prevStep").disabled = state.currentStep === 0;
  $("#nextStep").disabled = state.currentStep === state.steps.length - 1;
  bindGlossaryButtons();
}

function goToStep(index, focusTab = false) {
  if (!state.steps.length) return;
  state.currentStep = Math.max(0, Math.min(index, state.steps.length - 1));
  renderStep();
  if (focusTab) $(`#step-tab-${state.currentStep}`).focus();
}

function renderGlossary() {
  $("#glossaryList").innerHTML = state.glossary.map((item) => `
    <div><dt>${escapeHTML(item.term)}</dt><dd>${escapeHTML(item.plain)}</dd></div>`).join("");
}

function filteredDiagrams() {
  const query = state.query.trim().toLocaleLowerCase("zh-CN");
  return state.diagrams.filter((item) => {
    const categoryMatch = state.filter === "all" || item.category === state.filter;
    if (!categoryMatch) return false;
    if (!query) return true;
    const haystack = [item.title, item.description, item.level, ...item.keywords].join(" ").toLocaleLowerCase("zh-CN");
    return haystack.includes(query);
  });
}

function renderCatalog() {
  const items = filteredDiagrams();
  const groups = [];
  for (const item of items) {
    let group = groups.find((entry) => entry.id === item.group);
    if (!group) {
      group = { id: item.group, label: item.groupLabel, items: [] };
      groups.push(group);
    }
    group.items.push(item);
  }
  $("#catalog").innerHTML = groups.map((group) => `
    <section class="catalog-group" aria-label="${escapeHTML(group.label)}">
      <h3 class="catalog-group-title">${escapeHTML(group.label)}</h3>
      <div class="catalog-list">
        ${group.items.map((item) => diagramRow(item)).join("")}
      </div>
    </section>`).join("");
  $("#emptyState").hidden = items.length > 0;
  $("#catalog").hidden = items.length === 0;
  updateProgress();
}

function diagramRow(item) {
  const read = state.visited.has(item.id);
  return `
    <article class="diagram-row${read ? " is-read" : ""}" data-diagram-row="${escapeHTML(item.id)}">
      <span class="read-dot" aria-hidden="true"></span>
      <div class="diagram-main">
        <div class="diagram-meta"><span>${escapeHTML(item.level)}</span><span>${read ? "已读" : "未读"}</span></div>
        <a class="diagram-title diagram-link" data-diagram-id="${escapeHTML(item.id)}" href="${item.href}" target="_blank" rel="noopener" aria-label="打开${escapeHTML(item.title)}（新标签页）">${escapeHTML(item.title)}${arrowIcon}</a>
        <p class="diagram-description">${escapeHTML(item.description)}</p>
      </div>
      <a class="quiet-button diagram-open diagram-link" data-diagram-id="${escapeHTML(item.id)}" href="${item.href}" target="_blank" rel="noopener">打开图</a>
    </article>`;
}

function updateProgress() {
  const count = state.visited.size;
  const total = state.diagrams.length;
  $("#readCount").textContent = `${count} / ${total}`;
  $("#readProgress").value = count;
  $("#readProgress").setAttribute("aria-valuetext", `已读 ${count} 张，共 ${total} 张`);
  const visible = filteredDiagrams().length;
  $("#libraryStatus").textContent = `显示 ${visible} / ${total} 张图 · 已读 ${count} 张`;
}

function markVisited(id) {
  if (!diagramById(id) || state.visited.has(id)) return;
  state.visited.add(id);
  saveVisited();
  renderCatalog();
}

function openDialog(id) {
  const dialog = document.getElementById(id);
  if (dialog && !dialog.open) dialog.showModal();
}

function closeDialog(id) {
  const dialog = document.getElementById(id);
  if (dialog?.open) dialog.close();
}

function bindGlossaryButtons() {
  $$(".glossary-open").forEach((button) => {
    if (button.dataset.bound === "true") return;
    button.dataset.bound = "true";
    button.addEventListener("click", () => {
      closeDialog("menuDialog");
      openDialog("glossaryDialog");
    });
  });
}

function resetFilters() {
  state.filter = "all";
  state.query = "";
  $("#diagramSearch").value = "";
  $$("[data-filter]").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.filter === "all")));
  renderCatalog();
}

function setupNavigationObserver() {
  const sections = ["start", "walkthrough", "library", "boundaries"].map((id) => document.getElementById(id));
  let scheduled = false;
  const update = () => {
    scheduled = false;
    const readingLine = scrollY + innerHeight * 0.3;
    let current = sections[0].id;
    for (const section of sections) {
      const top = section.getBoundingClientRect().top + scrollY;
      if (top <= readingLine) current = section.id;
    }
    $$("[data-nav]").forEach((link) => link.classList.toggle("is-active", link.dataset.nav === current));
  };
  const schedule = () => {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(update);
  };
  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  update();
}

function bindStaticEvents() {
  bindGlossaryButtons();
  $("#menuOpen").addEventListener("click", () => openDialog("menuDialog"));
  $$("[data-close]").forEach((button) => button.addEventListener("click", () => closeDialog(button.dataset.close)));
  $$("dialog").forEach((dialog) => dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    const outside = event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom;
    if (outside) dialog.close();
  }));
  $$(".menu-nav a").forEach((link) => link.addEventListener("click", () => closeDialog("menuDialog")));

  $("#stepper").addEventListener("click", (event) => {
    const tab = event.target.closest("[data-step]");
    if (tab) goToStep(Number(tab.dataset.step));
  });
  $("#stepper").addEventListener("keydown", (event) => {
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    let next = state.currentStep;
    if (event.key === "ArrowRight") next = (next + 1) % state.steps.length;
    if (event.key === "ArrowLeft") next = (next - 1 + state.steps.length) % state.steps.length;
    if (event.key === "Home") next = 0;
    if (event.key === "End") next = state.steps.length - 1;
    goToStep(next, true);
  });
  $("#prevStep").addEventListener("click", () => goToStep(state.currentStep - 1));
  $("#nextStep").addEventListener("click", () => goToStep(state.currentStep + 1));

  $("#diagramSearch").addEventListener("input", (event) => { state.query = event.target.value; renderCatalog(); });
  $$("[data-filter]").forEach((button) => button.addEventListener("click", () => {
    state.filter = button.dataset.filter;
    $$("[data-filter]").forEach((item) => item.setAttribute("aria-pressed", String(item === button)));
    renderCatalog();
  }));
  $("#clearFilters").addEventListener("click", resetFilters);
  $("#retryLoad").addEventListener("click", loadContent);

  document.addEventListener("click", (event) => {
    const link = event.target.closest(".diagram-link");
    if (link) markVisited(link.dataset.diagramId);
  });

  $("#resetOpen").addEventListener("click", () => openDialog("resetDialog"));
  $("#resetConfirm").addEventListener("click", () => {
    state.visited.clear();
    saveVisited();
    renderCatalog();
    closeDialog("resetDialog");
  });
}

bindStaticEvents();
setupNavigationObserver();
loadContent();
