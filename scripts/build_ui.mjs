#!/usr/bin/env node
/**
 * Zero-dependency atomic builder that syncs ui/ assets & page/icon.svg into static/
 * so `magpie plugin add` works immediately without requiring `npm install`.
 */
import { randomBytes } from "node:crypto";
import { mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const UI_DIR = path.join(ROOT, "ui");
const STATIC_DIR = path.join(ROOT, "static");
const ICON_SRC = path.join(ROOT, "page", "icon.svg");

function atomicWriteBuffer(dst, buf) {
  const dir = path.dirname(dst);
  mkdirSync(dir, { recursive: true });
  const tmp = path.join(dir, `.build-${process.pid}-${randomBytes(6).toString("hex")}.tmp`);
  try {
    writeFileSync(tmp, buf, { flag: "wx" });
    renameSync(tmp, dst);
  } catch (err) {
    try { unlinkSync(tmp); } catch {}
    throw err;
  }
}

const cssBuf = readFileSync(path.join(UI_DIR, "style.css"));
const jsBuf = readFileSync(path.join(UI_DIR, "app.js"));
const iconBuf = readFileSync(ICON_SRC);

atomicWriteBuffer(path.join(STATIC_DIR, "style.css"), cssBuf);
atomicWriteBuffer(path.join(STATIC_DIR, "app.js"), jsBuf);
atomicWriteBuffer(path.join(STATIC_DIR, "icon.svg"), iconBuf);
atomicWriteBuffer(
  path.join(STATIC_DIR, "index.html"),
  Buffer.from(
    `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Codex GPT Telemetry</title>
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="style.css">
</head>
<body>
<div id="app"></div>
<script src="app.js"></script>
</body>
</html>
`,
    "utf8"
  )
);

console.log(
  `Built static/app.js (${(jsBuf.length / 1024).toFixed(1)} KB), static/style.css (${(cssBuf.length / 1024).toFixed(1)} KB), and static/icon.svg`
);
