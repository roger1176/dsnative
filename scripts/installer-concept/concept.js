"use strict";

const frame = document.querySelector("#window");
const action = document.querySelector("#action");
const progress = document.querySelector("#progress");
const percentage = document.querySelector("#percent");
const status = document.querySelector("#status");
const title = document.querySelector("#install-title");
const detail = document.querySelector("#install-detail");
const reopen = document.querySelector("#reopen");
const duration = 9000;
const phases = [
  [0, "Verificando requisitos…"],
  [22, "Preparando drivers do controle…"],
  [48, "Copiando arquivos do DSNative…"],
  [77, "Criando atalho no menu Iniciar…"],
  [92, "Finalizando a instalação…"],
];
let installTimer = null;
let mode = "ready";

function setProgress(value, message) {
  progress.value = value;
  percentage.textContent = `${value}%`;
  if (status.textContent !== message) status.textContent = message;
}

function reset() {
  clearInterval(installTimer);
  frame.dataset.mode = mode = "ready";
  title.textContent = "Instalar DSNative";
  detail.textContent = "Para Windows 11 x64.";
  action.textContent = "Instalar";
  setProgress(0, "Pronto para iniciar");
  setCarouselRunning(mode === "installing");
}

function finish() {
  clearInterval(installTimer);
  frame.dataset.mode = mode = "done";
  title.textContent = "Instalação concluída";
  detail.textContent = "A prévia terminou. Em uma instalação real, o DSNative estaria disponível no menu Iniciar.";
  action.textContent = "Concluir";
  setProgress(100, "DSNative pronto");
  setCarouselRunning(mode === "installing");
}

function install() {
  frame.dataset.mode = mode = "installing";
  title.textContent = "Instalando DSNative";
  detail.textContent = "Veja os recursos do app enquanto a instalação de demonstração avança.";
  action.textContent = "Cancelar";
  setCarouselRunning(mode === "installing");
  setProgress(0, phases[0][1]);
  const started = performance.now();
  installTimer = setInterval(() => {
    const value = Math.min(100, Math.floor((performance.now() - started) / duration * 100));
    if (value === 100) finish();
    else setProgress(value, phases.findLast(([point]) => value >= point)[1]);
  }, 100);
}

function closePreview() {
  frame.hidden = true;
  reset();
  reopen.hidden = false;
  reopen.focus();
}

action.addEventListener("click", () => {
  if (mode === "installing") reset();
  else if (mode === "done") closePreview();
  else install();
});
document.querySelector("#close").addEventListener("click", closePreview);
reopen.addEventListener("click", () => {
  frame.hidden = false;
  reopen.hidden = true;
  showSlide(0);
  action.focus();
});
