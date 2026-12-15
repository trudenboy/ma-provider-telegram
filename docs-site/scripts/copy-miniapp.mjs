import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(scriptDir, "..", "..");
const srcDir = resolve(repoRoot, "provider", "miniapp");
const outDir = resolve(repoRoot, "docs-site", "dist", "app");

const manifest = JSON.parse(readFileSync(resolve(srcDir, "assets.json"), "utf8"));
const assets = manifest.assets || [];

rmSync(outDir, { recursive: true, force: true });
mkdirSync(outDir, { recursive: true });

let html = readFileSync(resolve(srcDir, "index.html"), "utf8");
if (!html.includes("./telegram-web-app.js")) {
  throw new Error("Expected ./telegram-web-app.js reference in index.html");
}
html = html.replace("./telegram-web-app.js", "https://telegram.org/js/telegram-web-app.js");

const rawContents = new Map();
const hashes = new Map();
for (const entry of assets) {
  const raw = readFileSync(resolve(srcDir, entry.file), "utf8");
  rawContents.set(entry.file, raw);
  hashes.set(entry.file, createHash("sha256").update(raw).digest("hex").slice(0, 10));
}

// Rewrite internal ./file references inside JS modules first, then hash final contents.
const finalContents = new Map();
for (const entry of assets) {
  let content = rawContents.get(entry.file);
  if (entry.file.endsWith(".js")) {
    for (const dep of assets) {
      if (dep.file.endsWith(".js") && dep.file !== entry.file) {
        content = content.replaceAll(`./${dep.file}`, `./${dep.file}?v=${hashes.get(dep.file)}`);
      }
    }
    hashes.set(entry.file, createHash("sha256").update(content).digest("hex").slice(0, 10));
  }
  finalContents.set(entry.file, content);
}

for (const entry of assets) {
  const filename = entry.file;
  const content = finalContents.get(filename);
  writeFileSync(resolve(outDir, filename), content, "utf8");
  html = html.replaceAll(`./${filename}`, `./${filename}?v=${hashes.get(filename)}`);
}

writeFileSync(resolve(outDir, "index.html"), html, "utf8");
console.log(`Copied static Mini App assets to ${outDir}`);
