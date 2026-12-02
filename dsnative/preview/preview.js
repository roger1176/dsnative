"use strict";

const scenarios = {
  connected: ["Conectado", "O controle está disponível para a ponte.", "good"],
  waiting: ["Aguardando controle", "A interface indica que o controle está indisponível.", ""],
  error: ["Falha na emulação", "Bluetooth disponível. A porta USB virtual requer atenção.", "warn"],
};
const profiles = {
  padrao: { name: "Padrão", intensity: 70, left: 45, right: 55, light: "#328cff" },
  alan: { name: "Bancada Alan Wake 2", intensity: 85, left: 65, right: 65, light: "#9a79ff" },
};
const lighting = {
  app: ["#328cff", "Configuração ativa", "O DualSense está selecionado no DSNative."],
  identify: ["#51dfff", "Identificar controle", "Dois pulsos em ciano indicam o controle selecionado."],
  test: ["#ffa248", "Teste em andamento", "Um pulso laranja acompanha o teste simulado."],
  error: ["#ff506f", "Falha na emulação", "O LED fica vermelho enquanto o USB virtual requer atenção."],
  saved: ["#53e88f", "Cor salva no perfil", "Um pulso verde confirma o salvamento nesta sessão."],
  off: [null, "LED apagado", "Aguardando a conexão do controle."],
};
const state = {
  scenario: "connected", battery: 78, bridge: true, theme: "dark",
  profile: "padrao", intensity: 70, left: 45, right: 55, reports: 0, rumble: 0,
  lightDraft: null,
  enrollment: null, savedControllers: new Map(),
  events: ["Prévia inicializada. Os dados desta sessão são simulados."],
};

const navigation = document.querySelector("#navigation");
const content = document.querySelector("#content");
const announcement = document.querySelector("#announcement");
const theme = document.querySelector("#theme");
const lightStage = document.querySelector("#light-stage");
const lightChip = document.querySelector("#light-chip");
const model = new window.DSNativeControllerPreview(
  document.querySelector("#controller-model"),
  document.querySelector("#model-turn"),
  document.querySelector("#model-status"),
);
const charts = window.DSNativeCharts;
const exampleMonitor = { points: [
  { time: 0, haptics: 0, rumble: 0 }, { time: 8000, haptics: 3, rumble: 0 },
  { time: 16000, haptics: 10, rumble: 1 }, { time: 24000, haptics: 7, rumble: 1 },
  { time: 32000, haptics: 24, rumble: 0 }, { time: 40000, haptics: 19, rumble: 3 },
  { time: 48000, haptics: 8, rumble: 0 }, { time: 56000, haptics: 16, rumble: 0 },
] };
const nativeChart = () => charts.panel("haptics", "Háptica nativa", "pacotes Bluetooth/s");
const pageLabels = new Map(pages.map(([id, name]) => [id, name]));
let cue = null;
let cueTimer = null;
let shownLight = null;
let enrollmentTimer = null;
const simulatedControllers = [1, 2];
navigation.innerHTML = pages.map(([id, name, path]) => `
  <a href="#${id}" data-page="${id}">
    <svg viewBox="0 0 24 24" width="19" height="19" fill="none" aria-hidden="true">
      <path d="${path}" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
    ${name}
  </a>
`).join("");

const active = () => state.scenario === "connected" && state.bridge;
const physical = () => state.scenario === "waiting" ? "Aguardando" : "Bluetooth";
const usb = () => state.scenario === "error" && state.bridge ? "Falha" : active() ? "Ativo" : "Inativo";
const metric = (label, value, extra = "", css = "") => `
  <section class="panel"><span class="metric-label">${label}</span>
  <strong class="metric ${css}">${value}</strong>${extra}</section>`;
const range = (name, label) => `
  <div class="setting-row">
    <label for="${name}">${label}</label>
    <input type="range" id="${name}" data-setting="${name}" min="0" max="100" value="${state[name]}">
    <output for="${name}" data-value="${name}">${state[name]}%</output>
  </div>`;
const button = (action, label, disabled = false) => `
  <button type="button" class="primary-button" data-action="${action}" ${disabled ? "disabled" : ""}>${label}</button>`;
const count = (value, noun) => `${value} ${noun}${value === 1 ? "" : "s"}`;
const escapeHtml = value => value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

function renderEnrollment() {
  const flow = state.enrollment;
  if (!flow) {
    const saved = [...state.savedControllers.values()];
    return `<section class="panel panel-stack"><div class="panel-head">
      <div><h2>Controles cadastrados</h2>${saved.length ? `<ul>${saved.map(name => `<li>${escapeHtml(name)}</li>`).join("")}</ul>` :
        "<p>Identifique um DualSense e salve um nome para ele.</p>"}</div>
      ${button("add-controller", "Adicionar controle", saved.length === simulatedControllers.length)}
    </div></section>`;
  }
  const searching = flow.phase === "searching";
  const confirmed = flow.phase === "confirmed";
  const labels = ["Procurar", "Identificar", "Salvar perfil"];
  const activeStep = searching ? 0 : confirmed ? 2 : 1;
  return `<section class="panel panel-stack" aria-labelledby="add-title">
    <ol class="enrollment-steps" aria-label="Etapas do cadastro">${labels.map((label, index) =>
      `<li ${index === activeStep ? 'aria-current="step"' : ""}>${label}</li>`).join("")}</ol>
    <h2 id="add-title">${searching ? "Procurando DualSense Bluetooth…" : confirmed ? "Controle confirmado" : "Aperte X no controle que está piscando"}</h2>
    ${searching ? "<p>Buscando controles sem perfil.</p>" : confirmed ? "" :
      `<p>Controle ${flow.index + 1} de ${flow.available.length} · LED branco abaixo do touchpad</p>`}
    ${confirmed ? `<div class="enrollment-name"><label for="controller-name">Nome do controle</label>
      <input id="controller-name" type="text" maxlength="32" autocomplete="off" placeholder="Controle da sala"></div>` : ""}
    <p class="enrollment-error" aria-live="polite" id="enrollment-error"></p>
    <div class="light-actions">
      ${confirmed ? button("save-controller", "Salvar perfil") : searching ? "" : button("confirm-controller", "Simular botão X")}
      <button type="button" class="quiet-button" data-action="cancel-controller">Cancelar</button>
    </div>
  </section>`;
}

function blinkCandidate(focus = false) {
  const flow = state.enrollment;
  flow.phase = "blinking";
  flow.cycle = (flow.cycle ?? 0) + 1;
  render(focus ? '[data-action="confirm-controller"]' : null);
  enrollmentTimer = setTimeout(() => {
    flow.index = (flow.index + 1) % flow.available.length;
    blinkCandidate(document.activeElement?.dataset.action === "confirm-controller");
  }, 8000);
}

function cancelEnrollment() {
  clearTimeout(enrollmentTimer);
  state.enrollment = null;
}

function overview() {
  const [status, detail, color] = scenarios[state.scenario];
  const battery = state.scenario === "waiting" ? "—" : `${state.battery}%`;
  const bar = state.scenario === "waiting" ? "" :
    `<div class="progress" aria-hidden="true"><span data-battery-progress style="width:${state.battery}%"></span></div>`;
  return `
    <section class="hero">
      <div class="hero-content">
        <small>Controle sem fio</small>
        <h2>DualSense</h2>
        <p><span class="status ${color}"><span class="dot"></span>${status}</span></p>
        <p>${detail}</p>
      </div>
      <div class="hero-visual" aria-hidden="true"><div class="controller-art"></div></div>
    </section>
    <div class="cards">
      ${metric("Bateria", battery, bar)}
      ${metric("Conexão física", physical())}
      ${metric("USB virtual", usb(), "", active() ? "good" : state.scenario === "error" && state.bridge ? "warn" : "")}
    </div>
    <div class="panel-stack">${nativeChart()}</div>
    <section class="panel scenario">
      <div class="panel-head">
        <div><h2>Simular um estado</h2><p>O cenário afeta as telas e os controles desta demonstração.</p></div>
        <label class="sr-only" for="scenario">Cenário simulado</label>
        <select id="scenario">
          ${Object.entries(scenarios).map(([id, [label]]) =>
            `<option value="${id}" ${id === state.scenario ? "selected" : ""}>${label}</option>`).join("")}
        </select>
      </div>
    </section>`;
}

const renderPages = {
  "visao-geral": overview,
  controles: () => `
    <section class="panel">
      <h2>DualSense</h2><p>Conexão física na demonstração <strong>${physical()}</strong>.</p>
      ${range("battery", "Nível de bateria simulado")}
    </section>
    <section class="panel panel-stack">
      <div class="panel-head">
        <div><h2>Iluminação do controle</h2><p>Experimente uma cor. Só o salvamento altera a cor do perfil nesta sessão.</p></div>
        ${button("identify", "Identificar controle", state.scenario === "waiting")}
      </div>
      <div class="setting-row">
        <label for="light-color">Cor da barra de luz</label>
        <input type="color" id="light-color" value="${state.lightDraft ?? profiles[state.profile].light}" ${state.scenario === "waiting" ? "disabled" : ""}>
        <div class="light-actions">
          ${button("cancel-light", "Cancelar", state.lightDraft === null)}
          ${button("save-light", "Salvar no perfil", state.lightDraft === null)}
        </div>
      </div>
    </section>${renderEnrollment()}`,
  emulacao: () => `
    <section class="panel">
      <div class="setting-row">
        <div><label for="bridge"><strong>USB virtual</strong></label><p>Estado simulado <strong>${usb()}</strong>.</p></div>
        <input type="checkbox" id="bridge" ${state.bridge ? "checked" : ""}>
      </div>
      <div class="setting-row">Dispositivo composto <strong>HID + USB Audio</strong></div>
    </section>`,
  feedback: () => `
    <div class="settings-grid">
      <section class="panel"><h2>Háptica nativa</h2><p>Simula o encaminhamento dos canais 3 e 4 de USB Audio em relatórios Bluetooth 0x32.</p>
        ${range("intensity", "Intensidade")}
        <div class="setting-row">${button("haptic", "Simular háptica", !active())}<strong>${count(state.reports, "relatório")}</strong></div>
      </section>
      <section class="panel"><h2>Vibração convencional</h2><p>Simula comandos HID de rumble.</p>
        <div class="setting-row">${button("rumble", "Simular rumble", !active())}<strong>${count(state.rumble, "comando")}</strong></div>
      </section>
    </div><div class="feedback-charts">${nativeChart()}${charts.panel("rumble", "Vibração convencional", "comandos HID/s")}</div>`,
  gatilhos: () => `
    <section class="panel"><h2>Resistência simulada</h2><p>Ajuste a força dos gatilhos esquerdo e direito nesta prévia.</p>
      ${range("left", "L2 · Esquerdo")}${range("right", "R2 · Direito")}
      <div class="setting-row">${button("test-triggers", "Testar gatilhos", !active())}</div>
    </section>`,
  perfis: () => `
    <section class="panel"><div class="setting-row">
      <div><h2><label for="profile">Perfil da sessão</label></h2><p>Aplicar um perfil atualiza os ajustes de háptica e gatilhos na prévia.</p></div>
      <select id="profile">
        ${Object.entries(profiles).map(([id, profile]) =>
          `<option value="${id}" ${id === state.profile ? "selected" : ""}>${profile.name}</option>`).join("")}
      </select>
    </div></section>`,
  diagnosticos: () => `
    <section class="panel">
      <h2>Diagnóstico de bancada</h2><p>Este é o comando que consulta a bancada no Windows. Os eventos abaixo são da demonstração.</p>
      <code class="command">python -m dsnative diagnose --trace-log dsnative-audio.log</code>
    </section>
    <section class="panel panel-stack">
      <div class="panel-head"><h2>Eventos simulados</h2>${button("reset-events", "Limpar eventos")}</div>
      ${state.events.length ? `<ol class="event-list">${state.events.map(event => `<li>${event}</li>`).join("")}</ol>` :
        "<p>Sem eventos nesta sessão.</p>"}
    </section>`,
  configuracoes: () => `
    <section class="panel">
      <div class="setting-row"><div><h2>Aparência</h2><p>O tema é aplicado a toda a interface de demonstração.</p></div>
        ${button("theme", state.theme === "dark" ? "Usar tema claro" : "Usar tema escuro")}
      </div>
      <div class="setting-row">Idioma da prévia <strong>Português (Brasil)</strong></div>
    </section>`,
  sobre: () => `
    <section class="panel">
      <h2>DSNative</h2><p>Wireless connection. Native experience.</p>
      <p>Esta interface demonstra a experiência planejada. A ponte de bancada é executada pelo terminal.</p>
      <p><a href="../../README.md">README do projeto</a> · <a href="../../VALIDATION.md">Roteiro de validação</a></p>
    </section>`,
};

function currentPage() {
  const hash = location.hash.slice(1);
  return pageLabels.has(hash) ? hash : "visao-geral";
}

function selectLight(page) {
  if (page === "controles" && state.enrollment) {
    if (state.enrollment.phase === "blinking") return ["#f5faff", "LED de jogador", "A luz branca identifica um controle por vez."];
    return [null, state.enrollment.phase === "confirmed" ? "Identificação concluída" : "Buscando controles",
      state.enrollment.phase === "confirmed" ? "O LED de identificação foi apagado." : "O LED acende quando o controle é encontrado."];
  }
  if (state.scenario === "waiting") return lighting.off;
  if (cue) return cue.definition;
  if (state.lightDraft && page === "controles") {
    return [state.lightDraft, "Prévia de cor", "A cor volta ao estado anterior se você cancelar."];
  }
  if (state.scenario === "error" && state.bridge) return lighting.error;
  if (page !== "visao-geral" && page !== "sobre") return lighting.app;
  return [profiles[state.profile].light, "Cor do perfil", "Cor da barra de luz deste perfil na demonstração."];
}

function renderLight(force = false) {
  const page = currentPage();
  const light = selectLight(page);
  const [color, label, detail] = light;
  document.querySelector("#light-label").textContent = label;
  document.querySelector("#light-title").textContent = label;
  document.querySelector("#light-detail").textContent = detail;
  lightChip.style.setProperty("--led", color || "var(--edge)");
  lightStage.hidden = page !== "controles" && !cue && light !== lighting.error;
  const enrolling = page === "controles" && state.enrollment?.phase === "blinking";
  const key = lightStage.hidden ? null : `${color}|${label}|${cue?.pulses ?? 0}|${enrolling ? state.enrollment.cycle : ""}`;
  if (key !== null && (force || key !== shownLight)) {
    if (enrolling) model.show(color, 12, true);
    else model.show(color, cue?.pulses ?? 0);
  }
  shownLight = key;
}

function clearSignal() {
  clearTimeout(cueTimer);
  cue = null;
}

function signal(name, pulses) {
  clearSignal();
  cue = { definition: lighting[name], pulses };
  renderLight(true);
  cueTimer = setTimeout(() => {
    cue = null;
    renderLight();
  }, 1600);
}

function render(focusSelector) {
  const page = currentPage();
  const label = pageLabels.get(page);
  content.innerHTML = `<h1>${label}</h1>${renderPages[page]()}`;
  for (const link of navigation.querySelectorAll("[data-page]")) {
    if (link.dataset.page === page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  renderLight();
  charts.paint(content, exampleMonitor, true, true);
  if (focusSelector) content.querySelector(focusSelector)?.focus();
}

function log(message) {
  state.events.unshift(message);
  state.events.length = Math.min(state.events.length, 20);
  announcement.textContent = message;
}

function toggleTheme() {
  state.theme = state.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = state.theme;
  theme.textContent = state.theme === "dark" ? "Tema claro" : "Tema escuro";
  charts.paint(content, exampleMonitor, true, true);
}

window.addEventListener("hashchange", () => {
  if (currentPage() !== "controles") {
    state.lightDraft = null;
    if (state.enrollment) cancelEnrollment();
  }
  clearSignal();
  render();
});
document.querySelector(".skip-link").addEventListener("click", event => {
  event.preventDefault();
  document.querySelector("#conteudo").focus();
});
theme.addEventListener("click", toggleTheme);
window.addEventListener("resize", () => charts.paint(content, exampleMonitor, true, true));
content.addEventListener("click", event => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (action === "add-controller" && !state.enrollment) {
    const available = simulatedControllers.filter(id => !state.savedControllers.has(id));
    if (!available.length) return;
    clearSignal();
    state.enrollment = { phase: "searching", index: 0, available };
    render('[data-action="cancel-controller"]');
    enrollmentTimer = setTimeout(() => blinkCandidate(true), 620);
    return;
  } else if (action === "confirm-controller" && state.enrollment?.phase === "blinking") {
    clearTimeout(enrollmentTimer);
    state.enrollment.phase = "confirmed";
    render("#controller-name");
    return;
  } else if (action === "cancel-controller" && state.enrollment) {
    cancelEnrollment();
    render('[data-action="add-controller"]');
    return;
  } else if (action === "save-controller" && state.enrollment?.phase === "confirmed") {
    const name = content.querySelector("#controller-name").value.trim().replace(/\s+/g, " ");
    if (!name || name.length > 32 || [...state.savedControllers.values()].some(item => item.toLowerCase() === name.toLowerCase())) {
      content.querySelector("#enrollment-error").textContent = "Escolha um nome diferente de 1 a 32 caracteres.";
      content.querySelector("#controller-name").focus();
      return;
    }
    const { available, index } = state.enrollment;
    state.savedControllers.set(available[index], name);
    cancelEnrollment();
    announcement.textContent = "Perfil do controle salvo na demonstração.";
    render('[data-action="add-controller"]');
    return;
  } else if (action === "haptic" && active()) {
    state.reports += 1;
    log("USB Audio simulado nos canais 3/4. Um relatório Bluetooth 0x32 foi contabilizado.");
    signal("test", 1);
  } else if (action === "rumble" && active()) {
    state.rumble += 1;
    log("Um comando HID de vibração convencional foi contabilizado.");
    signal("test", 1);
  } else if (action === "test-triggers" && active()) {
    log("Gatilhos adaptáveis testados na simulação.");
    signal("test", 1);
  } else if (action === "identify" && state.scenario !== "waiting") {
    log("Dois pulsos em ciano identificam o controle selecionado.");
    signal("identify", 2);
  } else if (action === "cancel-light" && state.lightDraft !== null) {
    state.lightDraft = null;
    clearSignal();
    log("Prévia de cor cancelada.");
  } else if (action === "save-light" && state.lightDraft !== null) {
    profiles[state.profile].light = state.lightDraft;
    state.lightDraft = null;
    log("Cor da barra de luz salva no perfil da sessão.");
    signal("saved", 1);
  } else if (action === "reset-events") {
    state.events.length = 0;
    announcement.textContent = "Eventos limpos.";
  } else if (action === "theme") {
    toggleTheme();
  } else {
    return;
  }
  render(action === "save-light" || action === "cancel-light" ? "#light-color" : `[data-action="${action}"]`);
});
content.addEventListener("input", event => {
  if (event.target.id === "light-color" && /^#[\da-f]{6}$/i.test(event.target.value)) {
    state.lightDraft = event.target.value;
    clearSignal();
    content.querySelector('[data-action="cancel-light"]').disabled = false;
    content.querySelector('[data-action="save-light"]').disabled = false;
    renderLight();
    return;
  }
  const setting = event.target.dataset.setting;
  if (setting) {
    state[setting] = Number(event.target.value);
    content.querySelector(`[data-value="${setting}"]`).value = `${state[setting]}%`;
  }
});
content.addEventListener("change", event => {
  const { id, value, checked } = event.target;
  if (id === "scenario" && Object.hasOwn(scenarios, value)) {
    clearSignal();
    state.lightDraft = null;
    state.scenario = value;
    log(`Cenário selecionado: ${scenarios[value][0]}.`);
    if (value === "error" && state.bridge) signal("error", 2);
  } else if (id === "bridge") {
    clearSignal();
    state.bridge = checked;
    log(`USB virtual simulado: ${usb()}.`);
  } else if (id === "profile" && Object.hasOwn(profiles, value)) {
    state.profile = value;
    const { name, intensity, left, right } = profiles[value];
    Object.assign(state, { intensity, left, right });
    log(`Perfil aplicado: ${name}.`);
  } else {
    return;
  }
  render(`#${id}`);
});
render();
