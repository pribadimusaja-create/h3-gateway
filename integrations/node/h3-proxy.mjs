/**
 * H3 Gateway — proxy server-side untuk Node 18+ (tanpa dependensi).
 * Bisa dipakai mandiri (`node h3-proxy.mjs`) atau sebagai handler di Express/Next.js:
 *
 *   import { h3ProxyHandler } from "./h3-proxy.mjs";
 *   app.all("/api/h3/*", (req, res) => h3ProxyHandler(req, res, req.originalUrl.replace(/^\/api\/h3/, "")));
 *
 * ENV: H3_GATEWAY_URL, H3_GATEWAY_KEY, H3_ALLOWED_ORIGIN (default *), PORT (default 8787), H3_PREFIX (default /api/h3)
 * Di browser: new H3Client({ baseUrl: "https://web-anda.com/api/h3" })  — tanpa apiKey.
 */
import http from "node:http";

const GATEWAY = (process.env.H3_GATEWAY_URL || "http://IP_VAST:PORT").replace(/\/+$/, "");
const KEY = process.env.H3_GATEWAY_KEY || "ISI_API_KEY_GATEWAY";
const ORIGIN = process.env.H3_ALLOWED_ORIGIN || "*";
const ALLOWED = /^\/(health|files\/[^/?]+|v1\/(models|video|image\/edit|image\/generate|jobs(\/[A-Za-z0-9_]+)?))(\?.*)?$/;

/** Ganti dengan pengecekan login/kuota Anda. */
async function authorizeUser(req) { return true; }

const readBody = req => new Promise((ok, err) => {
  const chunks = []; req.on("data", c => chunks.push(c)); req.on("end", () => ok(Buffer.concat(chunks))); req.on("error", err);
});

export async function h3ProxyHandler(req, res, path, publicBase) {
  res.setHeader("Access-Control-Allow-Origin", ORIGIN);
  res.setHeader("Access-Control-Allow-Headers", "Content-Type, Authorization");
  res.setHeader("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS");
  if (req.method === "OPTIONS") { res.writeHead(204).end(); return; }
  if (!ALLOWED.test(path)) { res.writeHead(404, { "Content-Type": "application/json" }).end('{"error":"path tidak diizinkan"}'); return; }
  if (!(await authorizeUser(req))) { res.writeHead(403).end('{"error":"tidak diizinkan"}'); return; }

  const headers = { "X-API-Key": KEY };
  if (req.headers["content-type"]) headers["Content-Type"] = req.headers["content-type"];
  const body = ["POST", "PUT"].includes(req.method) ? await readBody(req) : undefined;
  let r;
  try {
    r = await fetch(GATEWAY + path, { method: req.method, headers, body, signal: AbortSignal.timeout(600_000) });
  } catch (e) {
    res.writeHead(502, { "Content-Type": "application/json" }).end(JSON.stringify({ error: "gateway tidak bisa dihubungi: " + e.message }));
    return;
  }
  const ctype = r.headers.get("content-type") || "application/octet-stream";
  const out = { "Content-Type": ctype };
  for (const h of ["content-disposition", "cache-control"]) if (r.headers.get(h)) out[h] = r.headers.get(h);
  let buf = Buffer.from(await r.arrayBuffer());
  if (ctype.includes("application/json")) {
    const base = publicBase || `${req.headers["x-forwarded-proto"] || "http"}://${req.headers.host}${process.env.H3_PREFIX ?? "/api/h3"}`;
    buf = Buffer.from(buf.toString("utf8").replace(/https?:\/\/[^"\s]+?\/files\//g, `${base}/files/`));
  }
  res.writeHead(r.status, out).end(buf);
}

// --- mode mandiri ---
if (import.meta.url === `file://${process.argv[1]}`) {
  const prefix = process.env.H3_PREFIX ?? "/api/h3";
  const port = Number(process.env.PORT || 8787);
  http.createServer((req, res) => {
    if (!req.url.startsWith(prefix)) { res.writeHead(404).end(); return; }
    h3ProxyHandler(req, res, req.url.slice(prefix.length) || "/health").catch(e => res.writeHead(500).end(String(e)));
  }).listen(port, () => console.log(`H3 proxy di http://0.0.0.0:${port}${prefix} → ${GATEWAY}`));
}
