// A minimal client for headless Chrome, so that the tools here need nothing but Node.

import { spawn } from "node:child_process";
import { createReadStream } from "node:fs";
import { mkdtemp, rm } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const SITE = fileURLToPath(new URL("..", import.meta.url));
const TYPES = {
  ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
  ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2",
};
export const wait = (ms) => new Promise((done) => setTimeout(done, ms));

export async function serve() {
  const server = createServer((request, response) => {
    const path = new URL(request.url, "http://site").pathname.replace(/\/$/, "/index.html");
    createReadStream(join(SITE, path))
      .on("open", () => response.setHeader("Content-Type", TYPES[extname(path)] ?? "application/octet-stream"))
      .on("error", () => response.writeHead(404).end())
      .pipe(response);
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  return { url: `http://127.0.0.1:${server.address().port}/`, close: () => server.close() };
}

export async function launch() {
  const profile = await mkdtemp(join(process.env.SITE_TMP ?? tmpdir(), "chrome-"));
  const chrome = spawn(process.env.CHROME ?? "google-chrome", [
    "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--hide-scrollbars",
    "--no-first-run", "--disable-background-networking", "about:blank",
  ]);
  const address = await new Promise((done) => {
    let output = "";
    chrome.stderr.on("data", (data) => {
      output += data;
      const found = output.match(/ws:\/\/\S+/);
      if (found) done(found[0]);
    });
  });
  const socket = new WebSocket(address);
  await new Promise((done) => socket.addEventListener("open", done, { once: true }));
  const waiting = new Map();
  const listeners = [];
  let id = 0;
  socket.addEventListener("message", ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      const { resolve, reject } = waiting.get(message.id);
      if (message.error) reject(new Error(message.error.message));
      else resolve(message.result);
    } else for (const listener of listeners) listener(message);
  });
  const send = (method, params = {}, sessionId = undefined) =>
    new Promise((resolve, reject) => {
      waiting.set(++id, { resolve, reject });
      socket.send(JSON.stringify({ id, method, params, sessionId }));
    });

  async function open(url, { width = 1440, height = 900, scale = 1, touch = false, media = [], script = true } = {}) {
    const { targetId } = await send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
    const call = (method, params) => send(method, params, sessionId);
    const problems = [];
    listeners.push((message) => {
      if (message.sessionId !== sessionId) return;
      const { method, params } = message;
      if (method === "Runtime.exceptionThrown")
        problems.push(params.exceptionDetails.exception?.description ?? params.exceptionDetails.text);
      if (method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(params.type))
        problems.push(params.args.map(({ value }) => value).join(" "));
      if (method === "Log.entryAdded") problems.push(`${params.entry.text} ${params.entry.url ?? ""}`);
    });
    for (const domain of ["Page", "Runtime", "Log"]) await call(`${domain}.enable`);
    await call("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: scale, mobile: touch });
    await call("Emulation.setTouchEmulationEnabled", { enabled: touch });
    await call("Emulation.setEmulatedMedia", { features: media });
    await call("Emulation.setScriptExecutionDisabled", { value: !script });
    await call("Page.navigate", { url });
    await wait(700);
    const run = async (expression) => {
      const { result, exceptionDetails } = await call("Runtime.evaluate", {
        expression, awaitPromise: true, returnByValue: true,
      });
      if (exceptionDetails) throw new Error(exceptionDetails.exception?.description);
      return result.value;
    };
    const shoot = async (full = false) => {
      const { cssContentSize } = await call("Page.getLayoutMetrics");
      const clip = { x: 0, y: 0, width, height: full ? cssContentSize.height : height, scale: 1 };
      const { data } = await call("Page.captureScreenshot", full ? { clip, captureBeyondViewport: true } : {});
      return Buffer.from(data, "base64");
    };
    return { call, run, shoot, problems };
  }

  async function close() {
    chrome.kill();
    await new Promise((done) => chrome.once("exit", done));
    await rm(profile, { recursive: true, force: true, maxRetries: 5 });
  }
  return { open, close };
}
