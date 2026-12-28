import { build } from "vite";
import { cpSync } from "node:fs";

const outDir = "desktop-dist";
// Tauri copies the two large movie collections as bundle resources. Keep
// them out of the executable and omit the retired replay archives.
await build({ build: { outDir, copyPublicDir: false, target: "safari16" } });
for (const path of [
  "ingrid.png",
  "cards",
  "native",
  "lab/spar.json",
  "lab/actors.json",
]) {
  cpSync("public/" + path, outDir + "/" + path, { recursive: true });
}
