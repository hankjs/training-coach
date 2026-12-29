import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vue from "@vitejs/plugin-vue";

export default ({ mode, command }) => {
  const pages = mode === "pages" && command === "build";
  return {
    resolve: {
      alias: {
        "@app": fileURLToPath(
          new URL(
            pages ? "./src/PagesApp.vue" : "./src/App.vue",
            import.meta.url,
          ),
        ),
      },
    },
    plugins: [
      vue(),
      pages && {
        name: "pages-library",
        buildStart() {
          const root = new URL("./public/", import.meta.url);
          const cards = readdirSync(new URL("cards/", root))
            .filter((name) => name.endsWith(".png"))
            .map((name) => "cards/" + name);
          for (const fileName of ["ingrid.png", ...cards]) {
            this.emitFile({
              type: "asset",
              fileName,
              source: readFileSync(new URL(fileName, root)),
            });
          }
        },
        load(id) {
          if (
            id !== fileURLToPath(new URL("./src/library.json", import.meta.url))
          )
            return;
          const { fighters, frames, combos } = JSON.parse(
            readFileSync(id, "utf8"),
          );
          return JSON.stringify({
            fighters,
            frames: frames.map(({ note, ...frame }) => frame),
            combos: combos.map(({ c, id, tag, cmd, detail }) => ({
              c,
              id,
              tag,
              cmd,
              detail,
            })),
          });
        },
      },
    ],
    base: pages ? "./" : "/",
    // The GIF decoder is only imported by a worker, outside Vite's entry scan.
    optimizeDeps: { include: ["omggif"] },
    server: { watch: { ignored: ["**/src-tauri/**"] } },
    build: {
      target: "chrome90",
      outDir: pages ? "pages-dist" : "dist",
      copyPublicDir: !pages,
    },
  };
};
