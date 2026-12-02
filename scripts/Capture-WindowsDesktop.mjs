// Capture the packaged WebView2 page, including the live bridge state.
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { writeFile } from "node:fs/promises";
import { setTimeout as delay } from "node:timers/promises";

const [executable, output] = process.argv.slice(2);
const reservation = createServer();
await new Promise(resolve => reservation.listen(0, "127.0.0.1", resolve));
const port = reservation.address().port;
await new Promise(resolve => reservation.close(resolve));
const app = spawn(executable, [], { env: { ...process.env,
  WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${port}` } });
let socket;
try {
  let target;
  for (let attempt = 0; attempt < 100 && !target; attempt++) {
    await delay(300);
    if (app.exitCode !== null) throw new Error("DSNative exited during startup");
    const pages = await fetch(`http://127.0.0.1:${port}/json/list`).then(r => r.json()).catch(() => []);
    target = pages.find(page => page.type === "page" && page.url.includes("app.html"));
  }
  if (!target) throw new Error("DSNative WebView2 page unavailable");
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = reject;
  });
  let id = 0;
  function request(method, params) {
    const sequence = ++id;
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error(method + " timed out")), 8000);
      socket.onmessage = event => {
        const reply = JSON.parse(event.data);
        if (reply.id !== sequence) return;
        clearTimeout(timeout);
        if (reply.error) reject(new Error(reply.error.message));
        else resolve(reply.result);
      };
      socket.send(JSON.stringify({ id: sequence, method, params }));
    });
  }
  let ready = false;
  for (let attempt = 0; attempt < 30 && !ready; attempt++) {
    await delay(300);
    const { result } = await request("Runtime.evaluate", {
      expression: "!!window.pywebview?.api?.snapshot && document.querySelector('#light-label')?.textContent === 'Desconectado'"
    });
    ready = result.value;
  }
  if (!ready) throw new Error("The disconnected desktop view did not load");
  const { data } = await request("Page.captureScreenshot", { format: "png" });
  await writeFile(output, Buffer.from(data, "base64"));
} finally {
  socket?.close();
  app.kill();
}
