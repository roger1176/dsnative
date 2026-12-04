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
let state = { phase: "loading", title: "Abrindo o DSNative", detail: "", devices: [], configurations: {} };
let api;
let pending = null;
let viewKey;
let modelKey;
let draft = "";
let configurationDraft;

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
  return button("connect", "Conectar", state.phase === "loading" || (state.devices.length > 0 && !state.selected));
}

function deviceField(visibleLabel = false) {
  return `<label class="${visibleLabel ? "profile-label" : "sr-only"}" for="device">Controle cadastrado</label>
    <select id="device" class="wide-input" ${state.busy ? "disabled" : ""}>
      <option value="" disabled ${state.selected ? "" : "selected"}>Selecione um controle</option>
      ${state.devices.map(item => `<option value="${escape(item.id)}" ${state.selected === item.id ? "selected" : ""}>${escape(item.name)}</option>`).join("")}
    </select>`;
}

function savedDevice() {
  if (!state.devices.length) return "";
  return `<section class="panel panel-stack saved-profile">
    <div class="panel-head"><h2>Dispositivo cadastrado</h2>${deviceField()}</div>
    ${notice()}
  </section>`;
}

function nameForm() {
  if (!state.can_save) return "";
  return `<form id="device-form" class="panel panel-stack">
    <label for="controller-name"><strong>Nome do controle</strong></label>
    <div class="light-actions">
      <input id="controller-name" class="profile-input" maxlength="32" value="${escape(draft)}" autocomplete="off" required>
      <button class="primary-button" type="submit">Salvar controle</button>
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
      <div class="hero-visual" aria-hidden="true"><div class="controller-art"></div></div>
      <div class="hero-content">
        <p><span class="status ${isReady() ? "good" : state.phase === "error" ? "warn" : ""}"><span class="dot"></span>${escape(state.title)}</span></p>
        <h2>DualSense</h2>
        ${state.devices.length ? `<div class="hero-profile">${deviceField(true)}
          ${state.active_configuration ? `<small>Perfil ativo · ${escape(state.active_configuration)}</small>` : ""}
        </div>` : ""}
        <p>${escape(state.detail)}</p>
        <div class="dashboard-actions">${toggleConnection()}</div>
      </div>
    </section>
    <div class="cards">
      ${metric("Bateria", battery, state.battery == null ? "" : `<div class="progress"><span style="width:${state.battery}%"></span></div>`)}
      ${metric("Conexão física", isReady() ? "Bluetooth" : state.phase === "link_lost" ? "Interrompida" : "—")}
      ${metric("USB virtual", isReady() ? "Ativo" : state.phase === "link_lost" ? "Em espera" : "Inativo")}
    </div>
    <section class="overview-enrollment">
      <div><h2>Cadastro de controles</h2>${notice()}</div>
      ${button("add", "Adicionar novo controle", state.busy || state.phase === "loading", true)}
    </section>`;
}

function controls() {
  const saved = state.phase === "already_saved";
  const title = saved && !state.active_name ? "Controles já cadastrados" : state.title;
  const detail = saved && state.active_name
    ? `“${state.active_name}” já está cadastrado. Clique em Conectar para usar esse controle.`
    : state.detail;
  const step = state.phase === "blinking" ? `Controle ${state.position} de ${state.total}` : "";
  return `<section class="panel">
    <div class="panel-head">
      <div><h2>${escape(title)}</h2><p>${escape(detail)}</p>${step ? `<p class="good">${step}</p>` : ""}</div>
    </div>
    ${state.phase === "confirmed" ? "" : `<div class="dashboard-actions">${toggleConnection()}
      ${state.busy ? "" : button("add", "Adicionar novo controle", state.phase === "loading", true)}</div>`}
  </section>${state.phase === "confirmed" ? nameForm() : ""}${savedDevice() || notice()}`;
}

function configurations() {
  const active = state.active_configuration;
  const level = configurationDraft ?? state.configurations[active];
  return `<section class="panel">
    <div class="panel-head"><h2>Dispositivo</h2>${deviceField(true)}</div>
    ${!active ? "<p>Selecione um controle cadastrado para editar seus perfis.</p>" : ""}
    ${!state.devices.length ? `<div class="dashboard-actions">${button("add", "Adicionar novo controle", state.busy)}</div>` : ""}
  </section>
  ${active ? `<form id="configuration-form" class="panel panel-stack">
    <div class="panel-head"><label for="configuration">Perfil ativo</label>
      <select class="wide-input" id="configuration" ${state.busy ? "disabled" : ""}>
        ${Object.keys(state.configurations).map(name => `<option ${name === active ? "selected" : ""}>${escape(name)}</option>`).join("")}
      </select>
    </div>
    <label class="setting-row" for="haptics-intensity">Intensidade da háptica nativa
      <input id="haptics-intensity" type="range" min="0" max="100" value="${level}" ${state.busy ? "disabled" : ""}>
      <output id="haptics-level" for="haptics-intensity">${level}%</output>
    </label>
    <div class="dashboard-actions">${button("save-configuration", "Salvar ajustes", state.busy)}</div>
    <div class="panel-head configuration-create"><input id="new-configuration" maxlength="32" class="profile-input"
      placeholder="Nome do novo perfil" aria-label="Nome do novo perfil" ${state.busy ? "disabled" : ""}>
      <button class="quiet-button" type="submit" ${state.busy ? "disabled" : ""}>Criar perfil</button></div>
    <p>${state.busy ? "Desconecte para editar os perfis." : "Os ajustes são aplicados ao conectar este dispositivo."}</p>
  </form>` : ""}
  ${notice()}`;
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
  perfis: configurations,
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
    : confirmed ? "Controle confirmado. Dê um nome ao dispositivo para salvar." : "Gire o modelo para ver o controle de outro ângulo.";
  if (key !== modelKey) {
    if (blink) model.show(color, 12, true);
    else model.show(color, 0);
    modelKey = key;
  }
}

function render(force = false) {
  const route = page();
  const key = JSON.stringify([route, state.phase, state.title, state.detail, state.battery, state.charging, state.busy,
    state.adding, state.stopping, state.devices, state.selected, state.can_save, state.notice, state.position, state.total,
    state.installed_version, state.active_name, state.active_configuration, state.configurations]);
  if (force || viewKey !== key) {
    const focused = document.activeElement;
    const id = focused?.id;
    const action = focused?.dataset.action;
    content.setAttribute("data-route", route);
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
  if (state.selected !== next.selected || state.active_configuration !== next.active_configuration
      || state.configurations?.[next.active_configuration] !== next.configurations?.[next.active_configuration]) {
    configurationDraft = undefined;
  }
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
  if (event.target.id === "haptics-intensity") {
    configurationDraft = event.target.valueAsNumber;
    document.querySelector("#haptics-level").value = `${configurationDraft}%`;
  }
});
content.addEventListener("change", event => {
  if (event.target.id === "device") invoke("select_device", event.target.value || null);
  if (event.target.id === "configuration") invoke("configure", state.selected, event.target.value, null, false);
});
content.addEventListener("submit", event => {
  event.preventDefault();
  if (event.target.id === "device-form") invoke("save_device", draft);
  if (event.target.id === "configuration-form") {
    const name = document.querySelector("#new-configuration").value.trim();
    invoke("configure", state.selected, name, document.querySelector("#haptics-intensity").valueAsNumber, true);
  }
});
content.addEventListener("click", event => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (action === "add") {
    location.hash = "controles";
    invoke("add_controller");
  } else if (action === "connect" || action === "disconnect") {
    invoke(action);
  } else if (action === "save-configuration") {
    invoke("configure", state.selected, state.active_configuration, document.querySelector("#haptics-intensity").valueAsNumber, false);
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
