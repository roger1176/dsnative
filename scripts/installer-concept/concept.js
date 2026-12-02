"use strict";

const frame = document.querySelector("#window");
const showcase = document.querySelector(".showcase");
const selection = [...document.querySelectorAll(".dots button[aria-controls]")];
const slides = selection.map(button => document.getElementById(button.getAttribute("aria-controls")));
const pause = document.querySelector("#pause");
const action = document.querySelector("#action");
const progress = document.querySelector("#progress");
const percentage = document.querySelector("#percent");
const status = document.querySelector("#status");
const title = document.querySelector("#install-title");
const detail = document.querySelector("#install-detail");
const reopen = document.querySelector("#reopen");
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

const duration = 9000;
const phases = [
  [0, "Verificando requisitos…"],
  [22, "Preparando drivers do controle…"],
  [48, "Copiando arquivos do DSNative…"],
  [77, "Criando atalho no menu Iniciar…"],
  [92, "Finalizando a instalação…"],
];
let activeSlide = 0;
let installTimer = null;
let carouselTimer = null;
let paused = reduceMotion.matches;
let mode = "ready";

const levels = [12, 21, 15, 38, 26, 52, 36, 68, 57, 81, 40, 61, 75, 33, 51, 70, 42, 25, 59, 36, 22, 14];
document.querySelector("#waveform").replaceChildren(...levels.map(level => {
  const element = document.createElement("span");
  element.style.setProperty("--level", `${level}%`);
  return element;
}));

function showSlide(index) {
  showcase.dataset.used = "";
  activeSlide = (index + slides.length) % slides.length;
  slides.forEach((slide, position) => {
    slide.hidden = position !== activeSlide;
    if (slide.hidden) selection[position].removeAttribute("aria-current");
    else selection[position].setAttribute("aria-current", "true");
  });
}

function updateCarousel() {
  clearInterval(carouselTimer);
  pause.hidden = reduceMotion.matches || mode !== "installing";
  pause.textContent = paused ? "▶" : "Ⅱ";
  pause.setAttribute("aria-label", paused ? "Retomar carrossel" : "Pausar carrossel");
  if (mode === "installing" && !paused && !frame.hidden && !showcase.matches(":hover, :focus-within")) {
    carouselTimer = setInterval(() => showSlide(activeSlide + 1), 2700);
  }
}

selection.forEach((button, index) => button.addEventListener("click", () => {
  showSlide(index);
  updateCarousel();
}));
showcase.addEventListener("keydown", event => {
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  showSlide(activeSlide + (event.key === "ArrowRight" ? 1 : -1));
  selection[activeSlide].focus();
});
for (const event of ["mouseenter", "mouseleave", "focusin", "focusout"]) {
  showcase.addEventListener(event, () => setTimeout(updateCarousel, 0));
}
pause.addEventListener("click", () => { paused = !paused; updateCarousel(); });
reduceMotion.addEventListener("change", () => { paused = reduceMotion.matches; updateCarousel(); });

function setProgress(value, message) {
  progress.value = value;
  percentage.textContent = `${value}%`;
  if (status.textContent !== message) status.textContent = message;
}

function reset() {
  clearInterval(installTimer);
  mode = "ready";
  title.textContent = "Instalar DSNative";
  detail.textContent = "Para Windows 11 x64.";
  action.textContent = "Instalar";
  setProgress(0, "Pronto para iniciar");
  updateCarousel();
}

function finish() {
  clearInterval(installTimer);
  mode = "done";
  title.textContent = "Instalação concluída";
  detail.textContent = "A prévia terminou. Em uma instalação real, o DSNative estaria disponível no menu Iniciar.";
  action.textContent = "Concluir";
  setProgress(100, "DSNative pronto");
  updateCarousel();
}

function install() {
  mode = "installing";
  title.textContent = "Instalando DSNative";
  detail.textContent = "Veja os recursos do app enquanto a instalação de demonstração avança.";
  action.textContent = "Cancelar";
  updateCarousel();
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
