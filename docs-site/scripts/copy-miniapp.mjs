import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(scriptDir, "..", "..");
const srcDir = resolve(repoRoot, "provider", "miniapp");
const outDir = resolve(repoRoot, "docs-site", "dist", "app");

mkdirSync(outDir, { recursive: true });

let html = readFileSync(resolve(srcDir, "index.html"), "utf8");
html = html.replace("./telegram-web-app.js", "https://telegram.org/js/telegram-web-app.js");

for (const filename of ["app.css", "webrtc.js", "sendspin.js", "app.js"]) {
  const content = readFileSync(resolve(srcDir, filename), "utf8");
  const hash = createHash("sha256").update(content).digest("hex").slice(0, 10);
  writeFileSync(resolve(outDir, filename), content, "utf8");
  html = html.replaceAll(`./${filename}`, `./${filename}?v=${hash}`);
}

writeFileSync(resolve(outDir, "index.html"), html, "utf8");
console.log(`Copied static Mini App assets to ${outDir}`);
