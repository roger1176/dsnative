"use strict";

const content = document.querySelector("#content");
const navigation = document.querySelector("#navigation");
const theme = document.querySelector("#theme");
const announcement = document.querySelector("#announcement");
const updateNotice = document.querySelector("#update-notice");
const updateVersion = document.querySelector("#update-version");
const updateLink = document.querySelector("#update-link");
const stage = document.querySelector("#light-stage");
const charts = window.DSNativeCharts;
const model = new window.DSNativeControllerPreview(
  document.querySelector("#controller-model"),
  document.querySelector("#model-turn"),
  document.querySelector("#model-status"),
);
const monitor = { previous: null, points: [] };
const labels = new Map(pages.map(([id, label]) => [id, label]));
const chart = {
  haptics: () => charts.panel("haptics", "Háptica nativa", "pacotes Bluetooth/s"),
  rumble: () => charts.panel("rumble", "Vibração convencional", "comandos HID/s"),
  usb: () => charts.panel("usb_audio", "Fluxo USB Audio", "pacotes USB/s"),
};
let state = { phase: "loading", title: "Abrindo o DSNative", detail: "", profiles: [] };
let api;
let pending = null;
let viewKey;
let modelKey;
let draft = "";

const page = () => labels.has(location.hash.slice(1)) ? location.hash.slice(1) : "visao-geral";
const escape = value => String(value ?? "").replace(/[&<>"']/g, char =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
const isReady = () => state.phase === "ready";
const formatted = value => value.toLocaleString("pt-BR");

navigation.innerHTML = pages.map(([id, label, path]) => `
  <a href="#${id}" data-page="${id}">
    <svg viewBox="0 0 24 24" width="19" height="19" fill="none" aria-hidden="true">
      <path d="${path}" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>${label}</a>`).join("");

function button(action, label, disabled = false, quiet = false) {
  return `<button type="button" class="${quiet ? "quiet-button" : "primary-button"}" data-action="${action}"
    ${disabled ? "disabled" : ""}>${label}</button>`;
}

function metric(label, value, extra = "") {
  return `<section class="panel"><span class="metric-label">${label}</span><strong class="metric">${value}</strong>${extra}</section>`;
}

function toggleConnection() {
  if (state.busy) {
    return button("disconnect", state.stopping ? "Encerrando…" : isReady() || state.phase.endsWith("lost")
      ? "Desconectar" : "Cancelar", state.stopping);
  }
  return button("connect", "Conectar", state.phase === "loading");
}

function profileField() {
  return `<label class="sr-only" for="profile">Perfil do controle</label>
    <select id="profile" class="wide-input" ${state.busy ? "disabled" : ""}>
      <option value="">Escolher ao conectar</option>
      ${state.profiles.map(item => `<option value="${escape(item.id)}" ${state.selected === item.id ? "selected" : ""}>${escape(item.name)}</option>`).join("")}
    </select>`;
}

function nameForm() {
  if (!state.can_save) return "";
  return `<form id="profile-form" class="panel panel-stack">
    <label for="controller-name"><strong>Nome do controle</strong></label>
    <div class="light-actions">
      <input id="controller-name" class="profile-input" maxlength="32" value="${escape(draft)}" autocomplete="off" required>
      <button class="primary-button" type="submit">Salvar perfil</button>
    </div>
  </form>`;
}

function notice() {
  return state.notice ? `<p class="profile-notice" role="status">${escape(state.notice)}</p>` : "";
}

function overview() {
  const battery = state.battery == null ? "—" : `${state.battery}%${state.charging ? " · carregando" : ""}`;
  return `
    <section class="hero">
      <div class="hero-content">
        <small>Controle sem fio</small><h2>DualSense</h2>
        <p><span class="status ${isReady() ? "good" : state.phase === "error" ? "warn" : ""}"><span class="dot"></span>${escape(state.title)}</span></p>
        <p>${escape(state.detail)}</p>
        <div class="dashboard-actions">${toggleConnection()}${button("add", "Adicionar controle", state.busy || state.phase === "loading", true)}</div>
      </div>
      <div class="hero-visual" aria-hidden="true"><div class="controller-art"></div></div>
    </section>
    <div class="cards">
      ${metric("Bateria", battery, state.battery == null ? "" : `<div class="progress"><span style="width:${state.battery}%"></span></div>`)}
      ${metric("Conexão física", isReady() ? "Bluetooth" : state.phase === "link_lost" ? "Interrompida" : "—")}
      ${metric("USB virtual", isReady() ? "Ativo" : state.phase === "link_lost" ? "Em espera" : "Inativo")}
    </div>
    <div class="panel-stack">${chart.haptics()}</div>
    <section class="panel panel-stack"><div class="panel-head"><h2>Perfil do controle</h2>${profileField()}</div></section>
    ${notice()}`;
}

function controls() {
  const step = state.phase === "blinking" ? `Controle ${state.position} de ${state.total}`
    : state.phase === "searching" ? "Procurar" : state.phase === "confirmed" ? "Salvar perfil" : "";
  return `<section class="panel">
    <div class="panel-head">
      <div><h2>${escape(state.title)}</h2><p>${escape(state.detail)}</p>${step ? `<p class="good">${step}</p>` : ""}</div>
      ${state.adding ? toggleConnection() : button("add", "Adicionar controle", state.busy || state.phase === "loading")}
    </div>
  </section>${nameForm()}${notice()}`;
}

const sections = {
  "visao-geral": overview,
  controles: controls,
  emulacao: () => `<section class="panel"><div class="panel-head">
    <div><h2>HID + USB Audio</h2><p>${escape(state.detail)}</p></div>${toggleConnection()}</div></section>
    <div class="cards">${metric("USB virtual", isReady() ? "Ativo" : "Inativo")}
      ${metric("Pacotes USB Audio", '<span data-live="usb_audio">—</span>')}</div>`,
  feedback: () => `<section class="panel"><h2>Atividade do jogo</h2>
      <p>A háptica nativa usa os canais dedicados de USB Audio. Vibração convencional é medida pelos comandos HID.</p>
    </section><div class="feedback-charts">${chart.haptics()}${chart.rumble()}</div>`,
  gatilhos: () => `<section class="panel"><h2>Gatilhos adaptáveis</h2>
    <p>Em jogos compatíveis, o DualSense recebe os comandos dos gatilhos pela ponte.</p></section>`,
  perfis: () => `<section class="panel"><div class="panel-head">
    <div><h2>Perfis salvos</h2><p>Escolha qual DualSense conectar.</p></div>${profileField()}</div>
    <div class="dashboard-actions">${button("add", "Adicionar controle", state.busy || state.phase === "loading")}</div>
    </section>${nameForm()}${notice()}`,
  diagnosticos: () => `<div class="cards">${metric("Pacotes USB Audio", '<span data-live="usb_audio">—</span>')}
    ${metric("Pacotes com háptica", '<span data-live="haptics">—</span>')}
    ${metric("Comandos de vibração", '<span data-live="rumble">—</span>')}</div>
    <div class="panel-stack">${chart.usb()}</div>
    <section class="panel panel-stack"><h2>${escape(state.title)}</h2><p>${escape(state.detail)}</p></section>`,
  configuracoes: () => `<section class="panel"><div class="panel-head"><div><h2>Aparência</h2>
    <p>Escolha o tema da interface.</p></div>${button("theme", "Alternar tema", false, true)}</div></section>
    <section class="panel panel-stack"><div class="panel-head"><h2>Versão instalada</h2>
    <strong>${escape(state.installed_version ? `v${state.installed_version}` : "—")}</strong></div></section>`,
  sobre: () => `<section class="panel"><h2>DSNative</h2><p>DualSense Bluetooth com HID e USB Audio virtual no Windows 11 x64.</p>
    <p>Perfis e diagnósticos da sessão ficam neste computador.</p></section>`,
};

function refreshModel(route) {
  stage.hidden = route !== "controles";
  if (stage.hidden) return;
  const blink = state.phase === "blinking";
  const confirmed = state.phase === "confirmed";
  const color = blink ? "#f5faff" : confirmed ? null : "#328cff";
  const key = blink ? `blink-${state.revision}` : String(color);
  document.querySelector("#light-title").textContent = blink ? "LED de jogador" : "DualSense 3D";
  document.querySelector("#light-detail").textContent = blink ? "O indicador branco pisca no controle que está sendo identificado."
    : confirmed ? "Controle confirmado. Salve o perfil abaixo." : "Gire o modelo para ver o controle de outro ângulo.";
  if (key !== modelKey) {
    if (blink) model.show(color, 12, true);
    else model.show(color, 0);
    modelKey = key;
  }
}

function render(force = false) {
  const route = page();
  const key = JSON.stringify([route, state.phase, state.title, state.detail, state.battery, state.charging, state.busy,
    state.adding, state.stopping, state.profiles, state.selected, state.can_save, state.notice, state.position, state.total,
    state.installed_version]);
  if (force || viewKey !== key) {
    const focused = document.activeElement;
    const id = focused?.id;
    const action = focused?.dataset.action;
    content.innerHTML = `<h1>${labels.get(route)}</h1>${sections[route]()}`;
    for (const link of navigation.querySelectorAll("[data-page]")) {
      if (link.dataset.page === route) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    if (id) document.getElementById(id)?.focus({ preventScroll: true });
    else if (action) content.querySelector(`[data-action="${action}"]`)?.focus({ preventScroll: true });
    viewKey = key;
  }
  for (const node of content.querySelectorAll("[data-live]")) {
    node.textContent = isReady() ? formatted(state[node.dataset.live]) : "—";
  }
  document.querySelector("#light-label").textContent = state.title;
  document.querySelector("#light-chip").style.setProperty("--led", isReady() ? "var(--good)" : "var(--edge)");
  const update = state.update_available && state.update_url ? `Nova versão disponível · v${state.update_available}` : "";
  if (updateVersion.textContent !== update) {
    updateNotice.hidden = !update;
    updateVersion.textContent = update;
    if (update) updateLink.href = state.update_url;
    else updateLink.removeAttribute("href");
  }
  refreshModel(route);
  charts.paint(content, monitor, isReady());
}

function accept(next) {
  const changed = state.phase !== next.phase;
  if (changed || state.active_name !== next.active_name) draft = next.active_name ?? "";
  state = next;
  charts.sample(monitor, state, performance.now());
  render();
  if (changed) {
    announcement.textContent = state.title;
    if (state.phase === "confirmed") document.querySelector("#controller-name")?.focus({ preventScroll: true });
  }
}

async function invoke(method, ...args) {
  if (!api || (pending && method === "snapshot")) return;
  const previous = pending;
  const request = (async () => {
    if (previous) await previous.catch(() => {});
    return api[method](...args);
  })();
  pending = request;
  try {
    accept(await request);
  } catch {
    announcement.textContent = "Não foi possível comunicar com o aplicativo.";
  } finally {
    if (pending === request) pending = null;
  }
}

function toggleTheme() {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === "light" ? "dark" : "light";
  theme.textContent = root.dataset.theme === "light" ? "Tema escuro" : "Tema claro";
  render(true);
}

document.querySelector("#window-minimize").addEventListener("click", () => api?.minimize());
document.querySelector("#window-close").addEventListener("click", () => api?.close());
theme.addEventListener("click", toggleTheme);
window.addEventListener("hashchange", () => render(true));
window.addEventListener("resize", () => charts.paint(content, monitor, isReady()));
content.addEventListener("input", event => {
  if (event.target.id === "controller-name") draft = event.target.value;
});
content.addEventListener("change", event => {
  if (event.target.id === "profile") invoke("select_profile", event.target.value || null);
});
content.addEventListener("submit", event => {
  event.preventDefault();
  if (event.target.id === "profile-form") invoke("save", draft);
});
content.addEventListener("click", event => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (action === "add") {
    location.hash = "controles";
    invoke("add_controller");
  } else if (action === "connect" || action === "disconnect") {
    invoke(action);
  } else if (action === "theme") {
    toggleTheme();
  }
});
window.addEventListener("pywebviewready", () => {
  api = window.pywebview.api;
  invoke("snapshot");
  setInterval(() => invoke("snapshot"), 250);
});
render();
