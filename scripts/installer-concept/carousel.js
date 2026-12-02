"use strict";

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
let activeSlide = 0;
let carouselTimer;
let paused = reduceMotion.matches;
let running = false;

const showcase = document.querySelector(".showcase");
const selection = [...document.querySelectorAll(".dots button[aria-controls]")];
const slides = selection.map(button => document.getElementById(button.getAttribute("aria-controls")));
const pause = document.querySelector("#pause");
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
  pause.hidden = reduceMotion.matches || !running;
  pause.textContent = paused ? "▶" : "Ⅱ";
  pause.setAttribute("aria-label", paused ? "Retomar carrossel" : "Pausar carrossel");
  if (running && !paused && !showcase.matches(":hover, :focus-within")) {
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

function setCarouselRunning(value) {
  running = value;
  updateCarousel();
}
