// CAPCOM / Street Fighter 6 — Steam announcement 520870654839357869.
// https://clan.fastly.steamstatic.com/images/42954094/8f286b95d37b7eab0f8392e35864a73233980ec9.jpg
import {
  readFileSync,
  writeFileSync,
  mkdtempSync,
  copyFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { execFileSync } from "node:child_process";
const dir = mkdtempSync(tmpdir() + "/fenjue-");
const art = readFileSync("ingrid-official.jpg").toString("base64");
writeFileSync(
  dir + "/icon.svg",
  `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1080" height="1080" viewBox="1710 126 1080 1080"><image width="3840" height="2160" xlink:href="data:image/jpeg;base64,${art}"/></svg>`,
);
writeFileSync(
  dir + "/icons.json",
  JSON.stringify({
    default: "icon.svg",
    android_fg_scale: 72,
    bg_color: "#765ae3",
  }),
);
execFileSync("cargo", ["tauri", "icon", dir + "/icons.json"], {
  stdio: "inherit",
});
copyFileSync("src-tauri/icons/128x128@2x.png", "public/ingrid.png");
