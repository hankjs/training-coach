// Only the Pages build sets a remote root. Node tests and native builds use /.
export const pagesRoot =
  "https://raw.githubusercontent.com/hankjs/training-coach/main/footwork-mobile/public/";

export function publicAsset(path) {
  return (import.meta.env?.MODE === "pages" ? pagesRoot : "/") + path;
}
