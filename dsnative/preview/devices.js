"use strict";

function makeProfile(haptics = 100) {
  return {
    haptics, remaps: {}, sticks: { left: 10, right: 10 },
    triggers: { left: { point: 0, mode: "game" }, right: { point: 0, mode: "game" } },
    color: "#7eb6ff", brightness: 75, game: "",
  };
}

let devices = [];
let state = { present: [], device_settings: {}, phase: "loading" };
let api;
let requests = Promise.resolve();
let dashboardKey;
let devicePage = 0;
let deviceKey;
let stopped = false;
const chartHistory = { previous: null, points: [] };
const charts = window.DSNativeCharts;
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
const art = "dualsense.png";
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
  find("button-destination").value = profile.remaps[button.label] ?? button.label;
  find("stick-side").value = stick;
  find("deadzone").value = profile.sticks[stick];
  find("deadzone-reading").value = `${profile.sticks[stick]}%`;
  find("trigger-side").value = trigger;
  find("trigger-point").value = profile.triggers[trigger].point;
  find("trigger-reading").value = `${profile.triggers[trigger].point}%`;
  find("trigger-mode").value = profile.triggers[trigger].mode;
  find("light-color").value = profile.color ?? "#7eb6ff";
  find("brightness").value = profile.brightness;
  find("brightness-reading").value = `${profile.brightness}%`;
  map.style.setProperty("--light-color", profile.color ?? "#7eb6ff");
  map.style.setProperty("--brightness", profile.brightness / 100);
  if (document.activeElement !== find("linked-game")) find("linked-game").value = profile.game;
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
  find("input-reading").textContent = "Aperte um botão para acompanhar a entrada.";
  find("stick-reading").textContent = "Sinal bruto e saída para o jogo.";
}

function showPart(part) {
  partsByTab[part.tab] = part.id;
  showTab(part.tab);
  paintSettings();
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
  const scale = Math.min(window.innerWidth / 1100, window.innerHeight / 780);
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
  dashboardKey = undefined;
  deviceKey = undefined;
  deviceScreen.hidden = true;
  dashboard.hidden = false;
  renderDashboard();
  if (previous) (backTarget ?? find("dashboard-title")).focus();
}

function renderDashboard() {
  const enrollment = state.adding || state.phase === "confirmed" || state.phase === "already_saved";
  const visible = devices.filter(device => device.present);
  const pageCount = Math.max(1, Math.ceil(visible.length / 3));
  devicePage = Math.min(devicePage, pageCount - 1);
  const signature = JSON.stringify([visible, devicePage, state.busy, enrollment, state.phase, state.position, state.total, state.discovery_notice]);
  if (dashboardKey === signature) return;
  dashboardKey = signature;
  const previousCard = document.activeElement?.dataset.device;
  grid.replaceChildren();
  find("enrollment").hidden = !enrollment;
  find("enrollment").dataset.phase = state.phase;
  find("enrollment-title").textContent = state.title ?? "";
  const progress = state.phase === "blinking" && state.total ? `Controle ${state.position} de ${state.total}. ` : "";
  find("enrollment-detail").textContent = progress + (state.detail ?? "");
  find("name-device").hidden = state.phase !== "confirmed";
  find("cancel-enrollment").hidden = !state.busy;
  find("no-devices").hidden = visible.length > 0 || enrollment || state.phase === "loading";
  find("add").disabled = !api || state.busy;
  find("device-pages").hidden = pageCount <= 1 || (enrollment && state.busy);
  find("device-page").textContent = `${devicePage + 1} de ${pageCount}`;
  find("previous-page").disabled = devicePage === 0;
  find("next-page").disabled = devicePage + 1 === pageCount;
  find("bridge-status").hidden = !state.busy || state.adding;
  find("bridge-detail").textContent = state.title ?? "";
  if (enrollment && state.busy) return;
  for (const device of visible.slice(devicePage * 3, devicePage * 3 + 3)) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "device-card";
    button.dataset.device = device.id;
    button.innerHTML = `<span class="card-preview"><span class="card-battery"></span><img src="${art}" alt=""></span>
      <span class="card-info"><strong class="card-title"></strong><span class="status"></span>
      <span class="card-profile"><strong></strong></span></span>`;
    const title = button.querySelector(".card-title");
    const arrow = document.createElement("span");
    arrow.setAttribute("aria-hidden", "true");
    arrow.textContent = "↗";
    title.append(device.name, arrow);
    button.querySelector(".card-battery").textContent = device.battery != null ? `${device.battery}%` : "—";
    setStatus(button.querySelector(".status"), device.connected);
    button.querySelector(".card-profile strong").textContent = device.saved ? `Perfil ativo · ${device.active}` : "Cadastrar controle";
    button.addEventListener("click", () => device.saved ? openDevice(device) : invoke("add_controller", device.id));
    grid.append(button);
    if (device.id === previousCard) button.focus({preventScroll: true});
    if (device.id === state.selected) backTarget = button;
  }
}

function renderDevice() {
  const signature = JSON.stringify([current, state.busy, state.bridge_device, state.device_settings, state.suggested_profile]);
  if (signature === deviceKey) return;
  deviceKey = signature;
  find("device-title").textContent = current.name;
  setStatus(find("device-status"), current.connected);
  find("device-battery").textContent = current.battery != null ? `${current.battery}%` : "—";
  const suggested = find("apply-suggested");
  suggested.hidden = !state.suggested_profile;
  suggested.textContent = state.suggested_profile ? `Usar ${state.suggested_profile}` : "";
  const ownsBridge = state.busy && state.bridge_device === current.id;
  const connect = find("connection");
  connect.textContent = ownsBridge ? (current.connected ? "Desativar USB virtual" : "Cancelar conexão") : "Ativar USB virtual";
  connect.disabled = state.stopping || (state.busy && !ownsBridge) || !current.present;
  for (const id of ["test-haptics", "test-rumble", "test-trigger", "identify"]) {
    find(id).disabled = !current.connected;
  }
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
    button.addEventListener("click", () => chooseProfile(name));
    button.dataset.profile = name;
    list.append(button);
  }
  find("new-profile").disabled = current.profiles.size >= 4;
  find("duplicate-profile").disabled = find("new-profile").disabled;
}

function accept(snapshot) {
  state = snapshot;
  charts.sample(chartHistory, snapshot, performance.now());
  const known = new Map(snapshot.devices.map(device => [device.id, device]));
  devices = [...new Set([...known.keys(), ...snapshot.present])].map((id, index) => {
    const device = known.get(id);
    const connected = snapshot.phase === "ready" && id === snapshot.controller_id;
    return {
      id, name: device?.name ?? `DualSense ${index + 1}`, saved: Boolean(device),
      present: snapshot.present.includes(id), connected,
      battery: id === snapshot.controller_id ? snapshot.battery : null,
      active: device?.active, batteryAlert: snapshot.battery_alert,
    };
  });
  find("app-version").textContent = `DSNative v${snapshot.installed_version}`;
  const update = find("update");
  update.hidden = !snapshot.update_url;
  if (snapshot.update_url) {
    update.textContent = `Baixar v${snapshot.update_available}`;
    update.href = snapshot.update_url;
  }
  announce(snapshot.notice || snapshot.discovery_notice || (snapshot.busy || snapshot.phase === "error" ? snapshot.detail : ""));
  if (!current) {
    renderDashboard();
    return;
  }
  const device = devices.find(device => device.id === current.id);
  if (!device?.present) {
    showDashboard();
    return;
  }
  current = {...device, active: snapshot.active_configuration,
    profiles: new Map(Object.entries(snapshot.device_settings))};
  if (current.profiles.size) {
    renderDevice();
    paintLive(snapshot);
  }
}

function invoke(method, ...args) {
  if (!api) return Promise.resolve();
  const request = requests.then(() => api[method](...args)).then(accept);
  requests = request.catch(() => announce("Não foi possível comunicar com o DSNative."));
  return requests;
}

function paintLive(snapshot) {
  const online = current.connected;
  if (find("chart-dialog").open) charts.paint(find("live-charts"), chartHistory, online);
  find("live-counts").textContent = online
    ? `USB Audio: ${snapshot.usb_audio} pacotes · Háptica: ${snapshot.haptics} · Vibração: ${snapshot.rumble}`
    : "Ative o USB virtual para acompanhar o sinal.";
  const raw = online ? (snapshot.input_state.match(/../g) ?? []).map(value => parseInt(value, 16)) : [];
  const face = { "Quadrado": 16, "X": 32, "Círculo": 64, "Triângulo": 128 };
  for (const part of parts.filter(part => part.tab === "buttons")) {
    const pressed = Boolean(raw[7] & face[part.label]);
    map.querySelector(`[data-part="${part.id}"]`).classList.toggle("is-pressed", pressed);
  }
  if (raw.length) {
    const source = parts.find(part => part.id === partsByTab.buttons);
    const output = activeProfile().remaps[source.label] ?? source.label;
    find("input-reading").textContent = `${source.label}: ${raw[7] & face[source.label] ? "pressionado" : "solto"} · Mapeamento do perfil: ${output}`;
    const side = activeSide("sticks");
    const index = side === "left" ? 0 : 2;
    const distance = Math.hypot((raw[index] - 128) / 128, (raw[index + 1] - 128) / 128);
    find("stick-reading").textContent = `Sinal bruto: X ${raw[index]} · Y ${raw[index + 1]} · ${distance <= activeProfile().sticks[side] / 100 ? "Dentro da" : "Fora da"} zona morta`;
  } else {
    find("input-reading").textContent = "Ative o USB virtual para acompanhar as entradas.";
    find("stick-reading").textContent = "Ative o USB virtual para acompanhar os analógicos.";
  }
}

async function openDevice(device) {
  await invoke("select_device", device.id);
  if (state.selected !== device.id || !state.device_settings) return;
  current = {...device, active: state.active_configuration, profiles: new Map(Object.entries(state.device_settings))};
  deviceKey = undefined;
  dashboard.hidden = true;
  deviceScreen.hidden = false;
  showTab("haptics");
  renderDevice();
  paintLive(state);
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
  return invoke("configure", current.id, name, null, false, null);
}

function storeProfile() {
  return invoke("configure", current.id, current.active, structuredClone(activeProfile()), false, null);
}

function openEditor(mode) {
  editorMode = mode;
  const adding = mode === "device";
  find("editor-title").textContent = adding ? "Nome do controle" : mode === "rename" ? "Renomear perfil" : mode === "duplicate" ? "Duplicar perfil" : "Criar perfil";
  find("editor-detail").textContent = adding ? "Este nome identifica o DualSense na tela de dispositivos." : current.name;
  find("editor-label").textContent = adding ? "Nome do controle" : "Nome do perfil";
  editorName.value = mode === "rename" ? current.active : "";
  editorName.setCustomValidity("");
  editor.showModal();
  editorName.focus();
}

find("home").addEventListener("click", showDashboard);
find("back").addEventListener("click", showDashboard);
find("add").addEventListener("click", () => invoke("add_controller", null));
find("stop-bridge").addEventListener("click", () => invoke("disconnect"));
for (const [id, step] of [["previous-page", -1], ["next-page", 1]]) {
  find(id).addEventListener("click", () => { devicePage += step; renderDashboard(); });
}
find("apply-suggested").addEventListener("click", () => chooseProfile(state.suggested_profile));
find("cancel-enrollment").addEventListener("click", () => invoke("disconnect"));
find("name-device").addEventListener("click", () => openEditor("device"));
find("window-minimize").addEventListener("click", () => api?.minimize());
find("window-close").addEventListener("click", () => api?.close());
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
  storeProfile();
});
find("connection").addEventListener("click", () => invoke(state.busy && state.bridge_device === current.id ? "disconnect" : "connect"));

find("editor-form").addEventListener("submit", event => {
  event.preventDefault();
  const name = editorName.value.trim().replace(/\s+/g, " ");
  if (!name) {
    editorName.setCustomValidity("Informe um nome.");
    editorName.reportValidity();
    return;
  }
  editor.close();
  if (editorMode === "device") {
    invoke("save_device", name).then(() => {
      const device = devices.find(device => device.id === state.selected && device.present);
      if (device && state.phase !== "confirmed") openDevice(device);
    });
  } else if (editorMode === "rename") {
    invoke("configure", current.id, name, null, false, current.active);
  } else {
    const profile = editorMode === "duplicate" ? structuredClone(activeProfile()) : makeProfile();
    if (editorMode !== "duplicate") profile.color = null;
    invoke("configure", current.id, name, profile, true, null);
  }
});

find("button-source").addEventListener("change", event => showPart(parts.find(part => part.id === event.target.value)));
find("button-destination").addEventListener("change", event => {
  activeProfile().remaps[parts.find(part => part.id === partsByTab.buttons).label] = event.target.value;
  storeProfile();
});
find("restore-button").addEventListener("click", () => {
  delete activeProfile().remaps[parts.find(part => part.id === partsByTab.buttons).label];
  paintSettings();
  storeProfile();
});
for (const [tab, id] of [["sticks", "stick-side"], ["triggers", "trigger-side"]]) {
  find(id).addEventListener("change", event => showPart(parts.find(part => part.tab === tab && part.side === event.target.value)));
}
for (const [id, reading, update] of [
  ["deadzone", "deadzone-reading", value => { activeProfile().sticks[activeSide("sticks")] = value; }],
  ["trigger-point", "trigger-reading", value => { activeProfile().triggers[activeSide("triggers")].point = value; }],
  ["brightness", "brightness-reading", value => {
    activeProfile().brightness = value;
    map.style.setProperty("--brightness", value / 100);
  }],
]) {
  find(id).addEventListener("input", event => {
    update(event.target.valueAsNumber);
    find(reading).value = `${event.target.value}%`;
  });
  find(id).addEventListener("change", event => { update(event.target.valueAsNumber); storeProfile(); });
}
find("trigger-mode").addEventListener("change", event => {
  activeProfile().triggers[activeSide("triggers")].mode = event.target.value;
  storeProfile();
});
find("light-color").addEventListener("change", event => {
  activeProfile().color = event.target.value;
  map.style.setProperty("--light-color", event.target.value);
  storeProfile();
});
find("linked-game").addEventListener("change", event => {
  activeProfile().game = event.target.value.trim();
  storeProfile();
});
find("battery-alert").addEventListener("change", event => invoke("set_battery_alert", current.id, event.target.checked));
for (const [id, effect] of [["test-haptics", "haptics"], ["test-rumble", "rumble"], ["identify", "identify"], ["test-trigger", null]]) {
  find(id).addEventListener("click", () => invoke("test_effect", current.id, effect ?? activeSide("triggers")));
}

find("live-charts").innerHTML = charts.panel("haptics", "Háptica nativa", "pacotes Bluetooth/s") +
  charts.panel("rumble", "Vibração convencional", "comandos HID/s");
find("open-charts").addEventListener("click", () => {
  find("chart-dialog").showModal();
  charts.paint(find("live-charts"), chartHistory, current.connected);
});
find("close-charts").addEventListener("click", () => find("chart-dialog").close());

function poll() {
  invoke("snapshot").finally(() => {
    if (!stopped) window.setTimeout(poll, 300);
  });
}
window.addEventListener("pywebviewready", () => {
  api = window.pywebview.api;
  poll();
});
window.addEventListener("pagehide", () => { stopped = true; });
window.addEventListener("resize", scaleWindow);
scaleWindow();
showDashboard();
