"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../dsnative/preview/preview.js"), "utf8");
const navigation = fs.readFileSync(path.join(__dirname, "../dsnative/preview/navigation.js"), "utf8");
const charts = fs.readFileSync(path.join(__dirname, "../dsnative/preview/charts.js"), "utf8");
const renderer = fs.readFileSync(path.join(__dirname, "../dsnative/preview/controller.js"), "utf8");

function simulate() {
  const page = { hash: "" };
  const elements = new Map();
  const draws = [];
  let timerCallback;
  const createElement = () => ({
    listeners: {},
    dataset: {},
    style: { setProperty() {} },
    addEventListener(name, handler) { this.listeners[name] = handler; },
    focus() {},
    querySelector() { return createElement(); },
    querySelectorAll() { return []; },
  });
  const document = {
    documentElement: createElement(),
    querySelector(selector) {
      if (!elements.has(selector)) elements.set(selector, createElement());
      return elements.get(selector);
    },
  };
  const window = createElement();
  window.DSNativeControllerPreview = class {
    show(color, pulses) { draws.push([color, pulses]); }
  };
  vm.runInNewContext([navigation, charts, source].join("\n"), {
    document, window, location: page,
    getComputedStyle: () => ({ getPropertyValue() {} }),
    setTimeout(callback) { timerCallback = callback; return 1; },
    clearTimeout() { timerCallback = null; },
  });
  const content = document.querySelector("#content");
  content.querySelector = selector => document.querySelector(selector);
  return {
    html: () => content.innerHTML,
    nav: () => document.querySelector("#navigation").innerHTML,
    open(id) {
      page.hash = `#${id}`;
      window.listeners.hashchange();
    },
    change: (id, value, checked) => content.listeners.change({ target: { id, value, checked } }),
    use: action => content.listeners.click({ target: { closest: () => ({ dataset: { action } }) } }),
    color: value => content.listeners.input({ target: { id: "light-color", value } }),
    controllerName: value => { document.querySelector("#controller-name").value = value; },
    light: () => document.querySelector("#light-title").textContent,
    drawn: () => draws.at(-1),
    visible: () => !document.querySelector("#light-stage").hidden,
    expire: () => timerCallback?.(),
    theme: () => document.documentElement.dataset.theme,
  };
}

test("controller enrollment flashes one candidate at a time and saves the confirmed name safely", () => {
  const app = simulate();
  app.open("controles");
  app.use("add-controller");
  assert.match(app.html(), /Procurando DualSense Bluetooth/);
  app.expire();
  assert.match(app.html(), /Controle 1 de 2/);
  app.expire();
  assert.match(app.html(), /Controle 2 de 2/);
  app.use("confirm-controller");
  assert.match(app.html(), /Controle confirmado/);
  app.controllerName("<Sala>");
  app.use("save-controller");
  assert.match(app.html(), /<li>&lt;Sala&gt;<\/li>/);
  app.use("add-controller");
  app.expire();
  assert.match(app.html(), /Controle 1 de 1/);
  app.use("cancel-controller");
  assert.match(app.html(), /<li>&lt;Sala&gt;<\/li>/);
});

test("charts calculate separate rates and reset when a new connection starts", () => {
  const window = {};
  vm.runInNewContext(charts, { window });
  const monitor = { previous: null, points: [] };
  const ready = (haptics, rumble, usb_audio) => ({ phase: "ready", haptics, rumble, usb_audio });
  const sample = window.DSNativeCharts.sample;
  sample(monitor, ready(10, 2, 400), 0);
  sample(monitor, ready(15, 3, 700), 500);
  assert.equal(monitor.points.length, 0);
  sample(monitor, ready(22, 6, 1300), 1500);
  const [measured] = monitor.points;
  assert.equal(measured.haptics, 8);
  assert.equal(measured.rumble, 4 / 1.5);
  assert.equal(measured.usb_audio, 600);
  sample(monitor, { phase: "stopped" }, 2000);
  sample(monitor, ready(0, 0, 0), 3000);
  assert.equal(monitor.points.length, 0);
});

test("the mockup places native activity below the overview cards and separates rumble in feedback", () => {
  const app = simulate();
  assert.match(app.html(), /class="cards"[\s\S]*data-chart="haptics"/);
  app.open("feedback");
  assert.match(app.html(), /data-chart="haptics"[\s\S]*data-chart="rumble"/);
});

test("desktop exposes release links and previously saved controllers", () => {
  const appSource = fs.readFileSync(path.join(__dirname, "../dsnative/preview/app.js"), "utf8");
  const elements = new Map();
  const document = {
    querySelector(selector) {
      if (!elements.has(selector)) elements.set(selector, {
        textContent: "", hidden: true, style: { setProperty() {} },
        addEventListener() {}, querySelectorAll() { return []; },
        setAttribute(name, value) { this[name] = value; },
        removeAttribute(name) { delete this[name]; },
      });
      return elements.get(selector);
    },
  };
  const window = {
    addEventListener() {}, DSNativeControllerPreview: class { show() {} },
    DSNativeCharts: { panel() { return ""; }, paint() {} },
  };
  const context = vm.createContext({ document, window, location: { hash: "" } });
  vm.runInContext(navigation + appSource, context);
  assert.equal(document.querySelector("#update-notice").hidden, true);
  vm.runInContext(`Object.assign(state, {
    update_available: "0.2.0", update_url: "https://github.com/roger1176/dsnative/releases/tag/v0.2.0"
  }); render();`, context);
  assert.equal(document.querySelector("#update-notice").hidden, false);
  assert.equal(document.querySelector("#update-link").href, "https://github.com/roger1176/dsnative/releases/tag/v0.2.0");
  vm.runInContext("state.update_available = null; render();", context);
  assert.equal(document.querySelector("#update-notice").hidden, true);
  assert.equal(document.querySelector("#update-link").href, undefined);

  vm.runInContext(`location.hash = "#controles"; Object.assign(state, {
    phase: "already_saved", title: "Controle já cadastrado", active_name: "Controle da sala",
    devices: [{id: "saved", name: "Controle da sala"}], selected: "saved",
    configurations: {"Padrão": 100, "Noite": 35}, active_configuration: "Noite"
  }); render();`, context);
  const controls = document.querySelector("#content").innerHTML;
  assert.match(controls, /Controle já cadastrado/);
  assert.match(controls, /data-action="connect"/);
  assert.match(controls, /value="saved" selected/);
  vm.runInContext('location.hash = "#perfis"; render();', context);
  const profiles = document.querySelector("#content").innerHTML;
  assert.match(profiles, /<option selected>Noite<\/option>/);
  assert.match(profiles, /id="haptics-intensity"[^>]+value="35"/);

});

test("all nine navigation entries render their own view", () => {
  const app = simulate();
  const headings = [
    ["visao-geral", "Visão geral"], ["controles", "Controles"], ["emulacao", "Emulação"],
    ["feedback", "Feedback háptico"], ["gatilhos", "Gatilhos adaptáveis"], ["perfis", "Perfis"],
    ["diagnosticos", "Diagnósticos"], ["configuracoes", "Configurações"], ["sobre", "Sobre"],
  ];
  for (const [route, label] of headings) {
    assert.ok(app.nav().includes(`href="#${route}"`));
    app.open(route);
    assert.ok(app.html().includes(`<h1>${label}</h1>`));
  }
});

test("lighting signals show their meaning, animate briefly and restore the previous state", () => {
  const app = simulate();
  assert.equal(app.visible(), false);
  app.open("controles");
  assert.equal(app.light(), "Configuração ativa");
  app.use("identify");
  assert.equal(app.light(), "Identificar controle");
  assert.deepEqual(app.drawn(), ["#51dfff", 2]);
  app.expire();
  assert.equal(app.light(), "Configuração ativa");

  app.open("gatilhos");
  app.use("test-triggers");
  assert.equal(app.visible(), true);
  assert.deepEqual(app.drawn(), ["#ffa248", 1]);
  app.expire();
  assert.equal(app.visible(), false);

  app.open("visao-geral");
  app.change("scenario", "error");
  assert.deepEqual(app.drawn(), ["#ff506f", 2]);
  app.expire();
  assert.deepEqual(app.drawn(), ["#ff506f", 0]);
  app.change("scenario", "waiting");
  assert.equal(app.light(), "LED apagado");
});

test("color drafts are discarded on cancellation and committed only to their own profile", () => {
  const app = simulate();
  app.open("controles");
  app.color("#123456");
  assert.deepEqual(app.drawn(), ["#123456", 0]);
  app.use("cancel-light");
  assert.match(app.html(), /type="color" id="light-color" value="#328cff"/);
  app.color("#8011ff");
  app.use("save-light");
  assert.deepEqual(app.drawn(), ["#53e88f", 1]);
  app.expire();
  assert.match(app.html(), /type="color" id="light-color" value="#8011ff"/);
  app.open("perfis");
  app.change("profile", "alan");
  app.open("controles");
  assert.match(app.html(), /type="color" id="light-color" value="#9a79ff"/);
});

test("the 3D view rotates the mesh, pulses its emissive light and honors reduced motion", () => {
  let frame;
  let queued = 0;
  let angle;
  const lightLevels = [];
  const preference = { matches: false };
  const window = { matchMedia: () => preference };
  vm.runInNewContext(renderer, {
    window, performance: { now: () => 0 },
    requestAnimationFrame(callback) { frame = callback; return ++queued; },
    cancelAnimationFrame() {},
  });
  const button = { textContent: "", addEventListener() {} };
  const model = new window.DSNativeControllerPreview({ querySelector() {} }, button, {});
  const material = { color: { set: () => ({ multiplyScalar() {} }) }, emissive: { set() {} } };
  model.lights = [material];
  model.group = { rotation: { set(_pitch, yaw) { angle = yaw; } } };
  model.renderer = { render() { lightLevels.push(material.emissiveIntensity); } };
  model.show("#51dfff", 2);
  frame(0);
  const first = angle;
  frame(300);
  assert.notEqual(angle, first);
  frame(600);
  frame(900);
  assert.ok(lightLevels[1] > lightLevels[2]);
  assert.ok(lightLevels[3] > lightLevels[2]);
  frame(1200);
  assert.equal(model.frame, null);

  model.turn();
  frame(700);
  assert.ok(angle > Math.PI);
  assert.equal(button.textContent, "Ver frente");

  preference.matches = true;
  const last = queued;
  model.show("#ff506f", 2);
  assert.equal(queued, last);
  assert.equal(lightLevels.at(-1), 1.65);
  assert.equal(angle, 0);
  assert.equal(button.textContent, "Ver verso");
});

test("the bundled renderer loads a volumetric glTF with a dedicated lightbar mesh", async () => {
  const globals = {
    AbortController, AbortSignal, atob, Blob, console, fetch, Headers, navigator, Request, TextDecoder, URL,
    createImageBitmap: async () => ({ width: 32, height: 32, close() {} }),
  };
  globals.window = globals.self = globals;
  const context = vm.createContext(globals);
  for (const name of ["three-3d.js", "dualsense-glb.js"]) {
    const asset = fs.readFileSync(path.join(__dirname, "../dsnative/preview/vendor", name), "utf8");
    vm.runInContext(asset, context, { filename: name, displayErrors: false });
  }
  const result = await vm.runInContext(`
    (async () => {
      const glb = Uint8Array.from(atob(DSNativeDualSenseGLB), character => character.charCodeAt(0));
      const { scene } = await new DSNative3D.GLTFLoader().parseAsync(glb.buffer, "");
      const size = new DSNative3D.Box3().setFromObject(scene).getSize(new DSNative3D.Vector3());
      let meshCount = 0;
      let texturedMeshes = 0;
      let hasLightbar = false;
      scene.traverse(object => {
        if (!object.isMesh) return;
        meshCount += 1;
        if (object.material.map) texturedMeshes += 1;
        hasLightbar ||= object.name.startsWith("lights__touchpad-surround");
      });
      return { meshCount, texturedMeshes, hasLightbar, depthRatio: size.z / size.x };
    })()
  `, context);
  assert.ok(result.meshCount > 10);
  assert.ok(result.texturedMeshes > 0);
  assert.equal(result.hasLightbar, true);
  assert.ok(result.depthRatio > .3);
});

test("simulated waiting and failure affect status and disable effects", () => {
  const app = simulate();
  app.change("scenario", "waiting");
  assert.match(app.html(), /Aguardando controle/);
  assert.match(app.html(), /USB virtual[\s\S]*?Inativo/);
  app.open("feedback");
  assert.match(app.html(), /data-action="haptic" disabled/);
  app.use("haptic");
  assert.match(app.html(), /0 relatórios/);

  app.open("visao-geral");
  app.change("scenario", "error");
  assert.match(app.html(), /USB virtual[\s\S]*?Falha/);
  app.open("emulacao");
  app.change("bridge", "", false);
  assert.match(app.html(), /Estado simulado <strong>Inativo/);
});

test("profiles, themes and independent haptic and rumble counters update the UI", () => {
  const app = simulate();
  app.open("feedback");
  app.use("haptic");
  assert.match(app.html(), /1 relatório</);
  assert.match(app.html(), /0 comandos/);
  app.use("rumble");
  assert.match(app.html(), /1 comando</);
  app.open("diagnosticos");
  assert.match(app.html(), /relatório Bluetooth 0x32/);
  assert.match(app.html(), /vibração convencional/);
  app.use("reset-events");
  assert.match(app.html(), /Sem eventos nesta sessão/);
  app.open("perfis");
  app.change("profile", "alan");
  app.open("gatilhos");
  assert.match(app.html(), /data-setting="left" min="0" max="100" value="65"/);
  app.open("feedback");
  assert.match(app.html(), /data-setting="intensity" min="0" max="100" value="85"/);
  app.open("configuracoes");
  app.use("theme");
  assert.equal(app.theme(), "light");
  assert.match(app.html(), /Usar tema escuro/);
});
