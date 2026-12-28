import vue from "@vitejs/plugin-vue";
export default {
  plugins: [vue()],
  // The GIF decoder is only imported by a worker, outside Vite's entry scan.
  optimizeDeps: { include: ["omggif"] },
  server: { watch: { ignored: ["**/src-tauri/**"] } },
  build: { target: "chrome90" },
};
