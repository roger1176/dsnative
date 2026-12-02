"use strict";

window.DSNativeCharts = (() => {
  const counters = ["haptics", "rumble", "usb_audio"];
  const seconds = 60;

  function sample(history, snapshot, time) {
    if (snapshot.phase !== "ready") {
      history.previous = null;
      return;
    }
    const previous = history.previous;
    if (previous && time - previous.time < 1000) return;
    const current = { time, values: counters.map(key => snapshot[key] ?? 0) };
    history.previous = current;
    if (!previous || current.values.some((value, index) => value < previous.values[index])) {
      history.points.length = 0;
      return;
    }
    const elapsed = (time - previous.time) / 1000;
    history.points.push({
      time,
      ...Object.fromEntries(counters.map((key, index) => [key, (current.values[index] - previous.values[index]) / elapsed])),
    });
    while (history.points[0]?.time < time - seconds * 1000) history.points.shift();
  }

  function panel(key, title, unit) {
    return `<section class="panel chart-panel" aria-labelledby="chart-${key}-title">
      <div class="panel-head"><h2 id="chart-${key}-title">${title}</h2><span class="chart-unit">${unit}</span></div>
      <canvas data-chart="${key}" aria-hidden="true"></canvas>
      <p class="chart-summary" data-chart-summary="${key}"></p>
    </section>`;
  }

  function draw(canvas, points, color, edge, muted) {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const context = canvas.getContext("2d");
    if (!context || width < 60 || height < 50) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.scale(ratio, ratio);
    const left = 33;
    const right = width - 12;
    const top = 13;
    const bottom = height - 26;
    const max = Math.max(1, Math.ceil(Math.max(0, ...points.map(value => value.y))));
    context.font = "11px system-ui";
    context.strokeStyle = edge;
    context.fillStyle = muted;
    context.lineWidth = 1;
    for (const fraction of [0, .5, 1]) {
      const y = bottom - (bottom - top) * fraction;
      context.beginPath();
      context.moveTo(left, y);
      context.lineTo(right, y);
      context.stroke();
      context.fillText(String(Math.round(max * fraction * 10) / 10), 0, y + 4);
    }
    context.fillText("60 s atrás", left, height - 5);
    const caption = "Agora";
    context.fillText(caption, right - context.measureText(caption).width, height - 5);
    if (!points.length) return;

    const latest = points.at(-1).time;
    const coordinate = point => [
      right - Math.max(0, latest - point.time) * (right - left) / (seconds * 1000),
      bottom - point.y * (bottom - top) / max,
    ];
    const geometry = points.filter(point => latest - point.time <= seconds * 1000).map(coordinate);
    const [firstX] = geometry[0];
    const [lastX, lastY] = geometry.at(-1);
    context.beginPath();
    context.moveTo(firstX, bottom);
    geometry.forEach(([x, y]) => context.lineTo(x, y));
    context.lineTo(lastX, bottom);
    context.closePath();
    context.fillStyle = color;
    context.globalAlpha = .13;
    context.fill();
    context.globalAlpha = 1;
    context.beginPath();
    geometry.forEach(([x, y], index) => index ? context.lineTo(x, y) : context.moveTo(x, y));
    context.strokeStyle = color;
    context.lineWidth = 2;
    context.lineJoin = "round";
    context.stroke();
    context.beginPath();
    context.arc(lastX, lastY, 3, 0, 2 * Math.PI);
    context.fill();
  }

  function paint(root, history, active, demo = false) {
    const colors = getComputedStyle(document.documentElement);
    for (const canvas of root.querySelectorAll("[data-chart]")) {
      const key = canvas.dataset.chart;
      const points = history.points.map(point => ({ time: point.time, y: point[key] }));
      draw(canvas, points, colors.getPropertyValue(key === "rumble" ? "--warning" : "--accent"),
        colors.getPropertyValue("--edge"), colors.getPropertyValue("--muted"));
      const label = root.querySelector(`[data-chart-summary="${key}"]`);
      const current = points.at(-1)?.y;
      label.textContent = demo ? "Exemplo simulado · últimos 60 segundos"
        : !active ? "Conecte um DualSense para iniciar a medição."
          : current === undefined ? "Aguardando a primeira amostra."
            : `Agora: ${current.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} por segundo · últimos 60 segundos`;
    }
  }

  return { panel, paint, sample };
})();
