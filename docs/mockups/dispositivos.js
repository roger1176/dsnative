"use strict";

function makeProfile(haptics = 100) {
  return {
    haptics, remaps: {}, sticks: { left: 10, right: 10 },
    triggers: { left: { point: 0, mode: "game" }, right: { point: 0, mode: "game" } },
    color: "#7eb6ff", brightness: 75, game: "",
  };
}

const devices = [
  { name: "DualSense da sala", present: true, connected: true, battery: 78, active: "Noite",
    profiles: new Map([["Padrão", makeProfile()], ["Noite", makeProfile(35)]]) },
  { name: "DualSense do quarto", present: false, connected: false, battery: 54, active: "Padrão",
    profiles: new Map([["Padrão", makeProfile()], ["Ação", makeProfile(80)]]) },
];
const find = id => document.getElementById(id);
const dashboard = find("dashboard");
const deviceScreen = find("device");
const grid = find("device-grid");
const profileSelect = find("active-profile");
const slider = find("level");
const save = find("save");
const editor = find("editor");
const editorName = find("editor-name");
const map = find("controller-map");
const faceButtons = ["Triângulo", "Círculo", "X", "Quadrado"];
const parts = [
  { id: "l2", label: "Gatilho L2", tab: "triggers", side: "left", x: 24.5, y: 11.2, width: 42, height: 14 },
  { id: "r2", label: "Gatilho R2", tab: "triggers", side: "right", x: 75.5, y: 11.2, width: 42, height: 14 },
  { id: "left-stick", label: "Analógico esquerdo", tab: "sticks", side: "left", x: 36.7, y: 52.4, width: 45 },
  { id: "right-stick", label: "Analógico direito", tab: "sticks", side: "right", x: 63.3, y: 52.4, width: 45 },
  { id: "light", label: "Barra de luz", tab: "lighting", x: 50, y: 39.2, width: 75, height: 12 },
  ...faceButtons.map((label, index) => ({
    id: `face-${index}`, label, tab: "buttons",
    x: [76.4, 82.4, 76.4, 70.2][index], y: [24.4, 33.4, 42.7, 33.4][index], width: 25,
  })),
];
const art = "../../dsnative/preview/dualsense.png";
let current;
let editorMode;
let backTarget;
const partsByTab = { buttons: "face-2", sticks: "left-stick", triggers: "l2", lighting: "light" };

function activeProfile() {
  return current.profiles.get(current.active);
}

function activeSide(tab) {
  return parts.find(part => part.id === partsByTab[tab]).side;
}

function paintSettings() {
  const profile = activeProfile();
  const button = parts.find(part => part.id === partsByTab.buttons);
  const stick = activeSide("sticks");
  const trigger = activeSide("triggers");
  find("button-source").value = button.id;
  find("button-destination").value = profile.remaps[button.id] ?? button.label;
  find("stick-side").value = stick;
  find("deadzone").value = profile.sticks[stick];
  find("deadzone-reading").value = `${profile.sticks[stick]}%`;
  find("trigger-side").value = trigger;
  find("trigger-point").value = profile.triggers[trigger].point;
  find("trigger-reading").value = `${profile.triggers[trigger].point}%`;
  find("trigger-mode").value = profile.triggers[trigger].mode;
  find("light-color").value = profile.color;
  find("brightness").value = profile.brightness;
  find("brightness-reading").value = `${profile.brightness}%`;
  map.style.setProperty("--light-color", profile.color);
  map.style.setProperty("--brightness", profile.brightness / 100);
  find("linked-game").value = profile.game;
  find("battery-alert").checked = Boolean(current.batteryAlert);
  const stages = [
    ["Bluetooth", current.present ? "Conectado" : "Desconectado"],
    ["DSNative", current.connected ? "Ponte ativa" : "Ponte inativa"],
    ["USB virtual", current.connected ? "Ativo" : "Inativo"],
  ];
  find("connection-path").replaceChildren(...stages.map(([name, status]) => {
    const item = document.createElement("li");
    const label = document.createElement("strong");
    label.textContent = name;
    item.append(label, status);
    return item;
  }));
  find("input-reading").textContent = "Teste de entrada simulado.";
  find("stick-reading").textContent = "Sinal bruto e saída para o jogo.";
}

function showPart(part) {
  partsByTab[part.tab] = part.id;
  showTab(part.tab);
  paintSettings();
}

function flash(part) {
  const target = map.querySelector(`[data-part="${part}"]`);
  target.classList.add("is-testing");
  window.setTimeout(() => target.classList.remove("is-testing"), 500);
}

for (const part of parts) {
  const button = document.createElement("button");
  button.className = "hotspot";
  button.type = "button";
  button.dataset.part = part.id;
  button.title = part.label;
  button.setAttribute("aria-label", part.label);
  button.setAttribute("aria-controls", part.tab);
  button.style.setProperty("--x", `${part.x}%`);
  button.style.setProperty("--y", `${part.y}%`);
  button.style.setProperty("--size", `${part.width}px`);
  if (part.height) {
    button.style.setProperty("--height", `${part.height}px`);
    button.style.setProperty("--round", "5px");
  }
  button.addEventListener("click", () => showPart(part));
  map.append(button);
}

find("button-source").replaceChildren(...parts.filter(part => part.tab === "buttons").map(part => new Option(part.label, part.id)));
find("button-destination").replaceChildren(...faceButtons.map(name => new Option(name, name)));


function scaleWindow() {
  const scale = Math.min(1, (window.innerWidth - 24) / 1100, (window.innerHeight - 24) / 780);
  const viewport = document.querySelector(".viewport");
  viewport.style.width = `${1100 * scale}px`;
  viewport.style.height = `${780 * scale}px`;
  document.querySelector(".window").style.transform = `scale(${scale})`;
}

function setStatus(element, connected) {
  element.textContent = connected ? "USB virtual ativo" : "Bluetooth conectado";
  element.className = connected ? "status online" : "status";
}

function showDashboard() {
  const previous = current;
  current = undefined;
  deviceScreen.hidden = true;
  dashboard.hidden = false;
  grid.replaceChildren();
  const visibleDevices = devices.filter(device => device.present);
  find("no-devices").hidden = visibleDevices.length > 0;
  for (const device of visibleDevices) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "device-card";
    button.innerHTML = `<span class="card-preview"><span class="card-battery"></span><img src="${art}" alt=""></span>
      <span class="card-info"><strong class="card-title"></strong><span class="status"></span>
      <span class="card-profile">Perfil ativo · <strong></strong></span></span>`;
    const title = button.querySelector(".card-title");
    const arrow = document.createElement("span");
    arrow.setAttribute("aria-hidden", "true");
    arrow.textContent = "↗";
    title.append(device.name, arrow);
    button.querySelector(".card-battery").textContent = device.battery != null ? `${device.battery}%` : "—";
    setStatus(button.querySelector(".status"), device.connected);
    button.querySelector(".card-profile strong").textContent = device.active;
    button.addEventListener("click", () => openDevice(device));
    grid.append(button);
    if (device === previous) backTarget = button;
  }
  find("add").disabled = devices.length >= 3;
  if (previous) (backTarget ?? find("dashboard-title")).focus();
}

function renderDevice() {
  find("device-title").textContent = current.name;
  setStatus(find("device-status"), current.connected);
  find("device-battery").textContent = current.battery != null ? `${current.battery}%` : "—";
  find("connection").textContent = current.connected ? "Desativar USB virtual" : "Ativar USB virtual";
  profileSelect.replaceChildren(...Array.from(current.profiles, ([name]) => new Option(name, name)));
  profileSelect.value = current.active;
  slider.value = activeProfile().haptics;
  paintSettings();
  updateReading();

  const list = find("profile-list");
  list.replaceChildren();
  for (const [name, profile] of current.profiles) {
    const button = document.createElement("button");
    const label = document.createElement("strong");
    const value = document.createElement("span");
    button.type = "button";
    button.className = "profile-row";
    button.setAttribute("aria-pressed", String(name === current.active));
    label.textContent = name;
    value.textContent = `${profile.haptics}%${name === current.active ? " · Ativo" : ""}`;
    button.append(label, value);
    button.addEventListener("click", () => { chooseProfile(name); buttonFor(name)?.focus(); });
    button.dataset.profile = name;
    list.append(button);
  }
  find("new-profile").disabled = current.profiles.size >= 4;
  find("duplicate-profile").disabled = find("new-profile").disabled;
}

function buttonFor(name) {
  return [...find("profile-list").children].find(button => button.dataset.profile === name);
}

function openDevice(device) {
  current = device;
  dashboard.hidden = true;
  deviceScreen.hidden = false;
  showTab("haptics");
  renderDevice();
  find("device-title").focus();
}

function showTab(tab) {
  map.dataset.tab = tab;
  for (const hotspot of map.querySelectorAll("[data-part]")) {
    hotspot.setAttribute("aria-pressed", String(hotspot.dataset.part === partsByTab[tab]));
  }
  for (const button of document.querySelectorAll("[data-tab]")) {
    const selected = button.dataset.tab === tab;
    button.setAttribute("aria-pressed", String(selected));
    find(button.dataset.tab).hidden = !selected;
  }
}

function announce(message) {
  find("feedback").textContent = message;
}

function updateReading() {
  find("reading").value = `${slider.value}%`;
  save.disabled = slider.valueAsNumber === activeProfile().haptics;
}

function chooseProfile(name) {
  current.active = name;
  renderDevice();
  announce(`Perfil ativo de ${current.name}: ${name}.`);
}

function openEditor(mode) {
  editorMode = mode;
  const adding = mode === "device";
  const rename = mode === "rename";
  const duplicate = mode === "duplicate";
  find("editor-title").textContent = adding ? "Adicionar controle de exemplo" : `${rename ? "Renomear perfil" : duplicate ? "Duplicar perfil" : "Novo perfil"} · ${current.name}`;
  find("editor-detail").textContent = adding ? "O novo DualSense aparecerá no painel de dispositivos." : rename ? "Os ajustes são preservados ao renomear." : duplicate ? "A cópia começa com os ajustes do perfil ativo." : "O novo perfil começa com os ajustes padrão.";
  find("editor-label").textContent = adding ? "Nome do controle" : "Nome do perfil";
  editorName.value = rename ? current.active : "";
  editorName.setCustomValidity("");
  editor.showModal();
  editorName.focus();
}

find("home").addEventListener("click", showDashboard);
find("back").addEventListener("click", showDashboard);
find("add").addEventListener("click", () => openEditor("device"));
find("new-profile").addEventListener("click", () => openEditor("profile"));
find("rename-profile").addEventListener("click", () => openEditor("rename"));
find("duplicate-profile").addEventListener("click", () => openEditor("duplicate"));
find("dismiss").addEventListener("click", () => editor.close());
editorName.addEventListener("input", () => editorName.setCustomValidity(""));
for (const button of document.querySelectorAll("[data-tab]")) {
  button.addEventListener("click", () => showTab(button.dataset.tab));
}
profileSelect.addEventListener("change", () => chooseProfile(profileSelect.value));
slider.addEventListener("input", updateReading);
save.addEventListener("click", () => {
  activeProfile().haptics = slider.valueAsNumber;
  updateReading();
  announce(`Ajustes de ${current.active} salvos em ${current.name}.`);
});
find("connection").addEventListener("click", () => {
  current.connected = !current.connected;
  renderDevice();
  announce(`${current.name}: USB virtual ${current.connected ? "ativado" : "desativado"} na prévia.`);
});

find("editor-form").addEventListener("submit", event => {
  event.preventDefault();
  const name = editorName.value.trim().replace(/\s+/g, " ");
  const adding = editorMode === "device";
  const names = adding ? devices.map(device => device.name)
    : [...current.profiles.keys()].filter(key => editorMode !== "rename" || key !== current.active);
  if (!name || names.some(existing => existing.toLocaleLowerCase("pt-BR") === name.toLocaleLowerCase("pt-BR"))) {
    editorName.setCustomValidity(name ? "Esse nome já está em uso." : "Informe um nome.");
    editorName.reportValidity();
    return;
  }
  editor.close();
  if (adding) {
    devices.push({ name, present: true, connected: false, battery: null, active: "Padrão", profiles: new Map([["Padrão", makeProfile()]]) });
    showDashboard();
    grid.lastElementChild.focus();
    announce(`${name} adicionado à prévia.`);
  } else {
    const profile = editorMode === "profile" ? makeProfile() : structuredClone(activeProfile());
    if (editorMode === "rename") current.profiles.delete(current.active);
    current.profiles.set(name, profile);
    chooseProfile(name);
    buttonFor(name)?.focus();
  }
});

find("button-source").addEventListener("change", event => showPart(parts.find(part => part.id === event.target.value)));
find("button-destination").addEventListener("change", event => {
  activeProfile().remaps[partsByTab.buttons] = event.target.value;
  announce("Remapeamento salvo no perfil da prévia.");
});
find("restore-button").addEventListener("click", () => {
  delete activeProfile().remaps[partsByTab.buttons];
  paintSettings();
  announce("Mapeamento padrão restaurado.");
});
find("test-button").addEventListener("click", () => {
  const source = parts.find(part => part.id === partsByTab.buttons);
  flash(source.id);
  find("input-reading").textContent = `Entrada: ${source.label} · Enviado: ${find("button-destination").value}`;
});
for (const tab of ["sticks", "triggers"]) {
  const id = tab === "sticks" ? "stick-side" : "trigger-side";
  find(id).addEventListener("change", event => showPart(parts.find(part => part.tab === tab && part.side === event.target.value)));
}
find("deadzone").addEventListener("input", event => {
  activeProfile().sticks[activeSide("sticks")] = event.target.valueAsNumber;
  find("deadzone-reading").value = `${event.target.value}%`;
});
find("test-stick").addEventListener("click", () => {
  flash(partsByTab.sticks);
  const raw = 18;
  const zone = activeProfile().sticks[activeSide("sticks")];
  const output = Math.round(Math.max(0, (raw - zone) * 100 / (100 - zone)));
  find("stick-reading").textContent = `Sinal bruto: ${raw}% · Saída para o jogo: ${output}%`;
});
find("trigger-point").addEventListener("input", event => {
  activeProfile().triggers[activeSide("triggers")].point = event.target.valueAsNumber;
  find("trigger-reading").value = `${event.target.value}%`;
});
find("trigger-mode").addEventListener("change", event => {
  activeProfile().triggers[activeSide("triggers")].mode = event.target.value;
});
find("test-trigger").addEventListener("click", () => {
  flash(partsByTab.triggers);
  announce(`Teste simulado de ${find("trigger-side").selectedOptions[0].text}.`);
});
find("light-color").addEventListener("input", event => {
  activeProfile().color = event.target.value;
  map.style.setProperty("--light-color", event.target.value);
});
find("brightness").addEventListener("input", event => {
  activeProfile().brightness = event.target.valueAsNumber;
  map.style.setProperty("--brightness", event.target.valueAsNumber / 100);
  find("brightness-reading").value = `${event.target.value}%`;
});
find("identify").addEventListener("click", () => {
  flash("light");
  announce(`Pisca do ${current.name} simulado.`);
});
find("linked-game").addEventListener("change", event => {
  activeProfile().game = event.target.value;
  announce(event.target.value ? `Jogo associado: ${event.target.value}.` : "Associação removida.");
});
find("battery-alert").addEventListener("change", event => {
  current.batteryAlert = event.target.checked;
  announce(event.target.checked ? "Aviso de bateria baixa ativado na prévia." : "Aviso de bateria baixa desativado na prévia.");
});
find("test-haptics").addEventListener("click", () => announce(`Teste simulado de háptica nativa a ${slider.value}%.`));
find("test-rumble").addEventListener("click", () => announce("Teste simulado de vibração convencional."));

window.addEventListener("resize", scaleWindow);
scaleWindow();
showDashboard();
