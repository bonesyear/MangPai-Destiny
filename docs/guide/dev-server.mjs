import http from "node:http";
import { createReadStream } from "node:fs";
import { stat } from "node:fs/promises";
import { extname, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(fileURLToPath(new URL(".", import.meta.url)));
const args = process.argv.slice(2);
function option(name, fallback) {
  const exact = args.indexOf(`--${name}`);
  if (exact >= 0 && args[exact + 1]) return args[exact + 1];
  const inline = args.find((arg) => arg.startsWith(`--${name}=`));
  return inline ? inline.split("=").slice(1).join("=") : fallback;
}
const host = option("host", "127.0.0.1");
const port = Number(option("port", process.env.PORT || "7100"));
const mime = {
  ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
  ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
  ".webp": "image/webp", ".webm": "video/webm", ".mp4": "video/mp4",
};

const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url || "/", "http://localhost");
    let pathname = decodeURIComponent(url.pathname);
    let filePath = resolve(root, `.${pathname}`);
    if (filePath !== root && !filePath.startsWith(root.endsWith(sep) ? root : root + sep)) {
      res.writeHead(403); res.end("Forbidden"); return;
    }
    let info = await stat(filePath);
    if (info.isDirectory()) {
      filePath = resolve(filePath, "index.html");
      info = await stat(filePath);
    }
    res.writeHead(200, {
      "Content-Type": mime[extname(filePath).toLowerCase()] || "application/octet-stream",
      "Content-Length": info.size,
      "Cache-Control": "no-cache",
      "X-Content-Type-Options": "nosniff",
    });
    if (req.method === "HEAD") { res.end(); return; }
    createReadStream(filePath).on("error", () => res.destroy()).pipe(res);
  } catch {
    res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Not found");
  }
});
server.on("error", (error) => { console.error(error.message); process.exit(1); });
server.listen(port, host, () => console.log(`MangPai guide: http://${host}:${port}/`));
