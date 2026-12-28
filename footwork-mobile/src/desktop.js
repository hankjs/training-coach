// The macOS configuration alone enables Tauri's global API.
const api = window.__TAURI__;
export async function clipURL(path) {
  if (!api?.window || import.meta.env.DEV) return path;
  const root = await api.path.resourceDir();
  return api.core.convertFileSrc(root.replace(/\/$/, "") + path);
}
