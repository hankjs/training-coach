import vue from "@vitejs/plugin-vue";
import { pagesRoot } from "./src/publicAsset.js";

export default ({ mode, command }) => {
  const pages = mode === "pages" && command === "build";
  return {
    plugins: [vue()],
    base: pages ? "./" : "/",
    // The GIF decoder is only imported by a worker, outside Vite's entry scan.
    optimizeDeps: { include: ["omggif"] },
    server: { watch: { ignored: ["**/src-tauri/**"] } },
    build: {
      target: "chrome90",
      outDir: pages ? "pages-dist" : "dist",
      copyPublicDir: !pages,
    },
    // Vite resolves static public URLs in HTML, CSS and Vue templates.
    experimental: pages
      ? {
          renderBuiltUrl(filename, { type }) {
            if (type === "public") return pagesRoot + filename;
          },
        }
      : {},
  };
};
