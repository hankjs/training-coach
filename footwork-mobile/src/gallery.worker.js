import { webpReader } from "./webp.js";
import { GifReader } from "omggif";

// All source GIFs keep the previous frame. Cache at most 12 RGBA
// checkpoints so a backwards step doesn't replay the entire CA.
let reader,
  pixels,
  stride,
  current = -1;
const cache = new Map();
let webp;
self.onmessage = async ({ data: { bytes, index, format } }) => {
  if (format === "webp" || webp) {
    try {
      if (bytes) webp = webpReader(bytes);
      const frame = await webp(index);
      self.postMessage(frame, [frame.bitmap]);
    } catch {
      self.postMessage({ fallback: true });
    }
    return;
  }
  if (bytes) {
    reader = new GifReader(new Uint8Array(bytes));
    pixels = new Uint8ClampedArray(reader.width * reader.height * 4);
    stride = Math.ceil(reader.numFrames() / 12);
  }
  const base = index - (index % stride);
  if (current > index || current < base) {
    if (cache.has(base)) {
      pixels.set(cache.get(base));
      current = base;
    } else if (current > index) current = -1;
  }
  while (current < index) {
    reader.decodeAndBlitFrameRGBA(++current, pixels);
    if (current % stride === 0 && !cache.has(current))
      cache.set(current, pixels.slice());
  }
  const rgba = pixels.slice();
  self.postMessage(
    {
      index,
      rgba,
      width: reader.width,
      height: reader.height,
      count: reader.numFrames(),
      delay: reader.frameInfo(index).delay * 10,
    },
    [rgba.buffer],
  );
};
