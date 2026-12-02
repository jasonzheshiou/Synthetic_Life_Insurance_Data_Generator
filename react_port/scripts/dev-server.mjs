// dev-server.mjs — static file server for react_port/dist, bound to 0.0.0.0 so the
// app is reachable over the tailnet (http://<tailnet-host>:8512/).
import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..", "dist");
const port = Number(process.env.PORT || 8512);
const host = process.env.HOST || "0.0.0.0";

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".csv": "text/csv; charset=utf-8",
  ".png": "image/png",
  ".mp4": "video/mp4",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon",
};

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, "http://localhost");
    let rel = decodeURIComponent(url.pathname);
    if (rel === "/" || rel === "") rel = "/index.html";
    const file = path.join(root, path.normalize(rel).replace(/^([.][.][/\\])+/, ""));
    const info = await stat(file);
    if (info.isDirectory()) throw Object.assign(new Error("is directory"), { code: "EISDIR" });
    const body = await readFile(file);
    res.writeHead(200, {
      "content-type": TYPES[path.extname(file)] || "application/octet-stream",
      "content-length": body.length,
      "cache-control": "no-cache",
      "access-control-allow-origin": "*",
    });
    res.end(body);
  } catch (err) {
    res.writeHead(err.code === "ENOENT" ? 404 : 500, { "content-type": "text/plain" });
    res.end(String(err.message || err));
  }
});

server.listen(port, host, () => {
  console.log(`serving ${root}`);
  console.log(`  local:     http://127.0.0.1:${port}/`);
  console.log(`  network:   http://${host}:${port}/  (tailnet reachable)`);
});
