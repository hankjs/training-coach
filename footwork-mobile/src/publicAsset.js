// Only the Pages build sets a remote root. Node tests and native builds use /.
export const pagesRoot =
  "https://raw.githubusercontent.com/hankjs/training-coach/main/footwork-mobile/public/";

export function publicAsset(path) {
  if (import.meta.env?.MODE !== "pages") return "/" + path;
  return (/^(fight-data|sf6-moves)\//.test(path) ? pagesRoot : "./") + path;
}
