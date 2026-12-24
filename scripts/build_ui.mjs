#!/usr/bin/env node
/**
 * Zero-dependency atomic builder that syncs ui/ assets & page/icon.svg into static/
 * so `magpie plugin add` works immediately without requiring `npm install`.
 */
import { copyFileSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const UI_DIR = path.join(ROOT, "ui");
const STATIC_DIR = path.join(ROOT, "static");
const ICON_SRC = path.join(ROOT, "page", "icon.svg");

function atomicWriteFile(dst, content) {
  const dir = path.dirname(dst);
  mkdirSync(dir, { recursive: true });
  const tmp = path.join(dir, `.build-${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}.tmp`);
  try {
    writeFileSync(tmp, content, "utf8");
    renameSync(tmp, dst);
  } catch (err) {
    try { unlinkSync(tmp); } catch {}
    throw err;
  }
}

function atomicCopyFile(src, dst) {
  const dir = path.dirname(dst);
  mkdirSync(dir, { recursive: true });
  const tmp = path.join(dir, `.build-${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}.tmp`);
  try {
    copyFileSync(src, tmp);
    renameSync(tmp, dst);
  } catch (err) {
    try { unlinkSync(tmp); } catch {}
    throw err;
  }
}

const css = readFileSync(path.join(UI_DIR, "style.css"), "utf8");
const js = readFileSync(path.join(UI_DIR, "app.js"), "utf8");

atomicWriteFile(path.join(STATIC_DIR, "style.css"), css);
atomicWriteFile(path.join(STATIC_DIR, "app.js"), js);
atomicCopyFile(ICON_SRC, path.join(STATIC_DIR, "icon.svg"));
atomicWriteFile(
  path.join(STATIC_DIR, "index.html"),
  `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Codex GPT 观测</title>
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="style.css">
</head>
<body>
<div id="app"></div>
<script src="app.js"></script>
</body>
</html>
`
);

console.log(
  `Built static/app.js (${(Buffer.byteLength(js) / 1024).toFixed(1)} KB) and static/style.css (${(Buffer.byteLength(css) / 1024).toFixed(1)} KB)`
);
