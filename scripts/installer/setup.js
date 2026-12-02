"use strict";

const title = document.querySelector("#setup-title");
const detail = document.querySelector("#setup-detail");
const destination = document.querySelector("#destination");
const primary = document.querySelector("#primary");
const minimize = document.querySelector("#minimize");
const close = document.querySelector("#close");
const progress = document.querySelector("#progress");
const preview = document.querySelector("#install-preview");
const statusText = document.querySelector("#setup-status");
const log = document.querySelector("#setup-log");
const version = document.querySelector("#version");
const screen = {
  ready: ["Instalar DSNative", "O Windows pode pedir autorização para instalar os drivers usbip-win2 e HidHide.", "Instalar"],
  installing: ["Instalando o DSNative", "A instalação pode levar alguns minutos. Autorize os drivers se o Windows solicitar.", "Instalando…"],
  installed: ["DSNative instalado", "Abra o app, conecte seu DualSense por Bluetooth e comece a jogar.", "Abrir DSNative"],
  restart: ["Instalação concluída", "Reinicie o Windows para finalizar a instalação dos drivers antes de abrir o DSNative.", "Concluir"],
  driver_timeout: ["Instalação do driver pendente", "Feche o DSNative e aguarde o instalador oficial terminar. Reinicie o Windows se necessário antes de tentar novamente.", "Fechar"],
  error: ["Não foi possível instalar", "Confira a conexão e a autorização dos drivers. Você pode tentar novamente.", "Tentar novamente"],
};
let api;
let currentPhase;
let poll;

function show(state) {
  const [heading, description, action] = screen[state.phase];
  title.textContent = heading;
  detail.textContent = description;
  primary.textContent = action;
  destination.textContent = state.destination;
  version.textContent = `v${state.version}`;
  preview.hidden = state.phase !== "ready";
  const done = state.phase === "installed" || state.phase === "restart";
  document.body.dataset.mode = done ? "done" : state.phase;
  if (state.phase === "installing") progress.removeAttribute("value");
  else progress.value = done ? 1 : 0;
  log.hidden = !state.error;
  log.textContent = state.error;
  primary.disabled = state.phase === "installing";
  close.disabled = primary.disabled;
  if (currentPhase !== state.phase) {
    setCarouselRunning(state.phase === "installing");
    statusText.textContent = {ready: "Pronto para iniciar", installing: "Instalação em andamento…",
      installed: "Concluído", restart: "Reinicialização necessária", driver_timeout: "Driver pendente", error: "Instalação interrompida"}[state.phase];
    currentPhase = state.phase;
  }
}

async function refresh() {
  try {
    show(await api.snapshot());
  } catch {
    clearInterval(poll);
    detail.textContent = "A janela perdeu a comunicação com o instalador.";
  }
}

primary.addEventListener("click", async () => {
  if (!api || primary.disabled) return;
  if (currentPhase === "restart" || currentPhase === "driver_timeout") {
    api.close();
  } else if (currentPhase === "installed") {
    show(await api.launch());
  } else {
    primary.disabled = true;
    show(await api.install());
  }
});
close.addEventListener("click", () => api?.close());
minimize.addEventListener("click", () => api?.minimize());
window.addEventListener("pywebviewready", () => {
  api = window.pywebview.api;
  minimize.disabled = false;
  refresh();
  poll = setInterval(refresh, 400);
});
