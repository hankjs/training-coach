// The gallery stores animated WebP. Each ANMF contains one compressed
// rectangle; unlike a complete image, it can depend on earlier frames.
export function webpFrames(bytes) {
  const data = new DataView(bytes);
  const type = (i) => String.fromCharCode(...new Uint8Array(bytes, i, 4));
  const uint24 = (i) => data.getUint32(i, true) & 0xffffff;
  if (type(0) !== "RIFF" || type(8) !== "WEBP" || type(12) !== "VP8X")
    throw Error("Invalid WebP header");
  const width = uint24(24) + 1,
    height = uint24(27) + 1;
  const frames = [];
  for (let i = 12; i + 8 <= bytes.byteLength;) {
    const length = data.getUint32(i + 4, true);
    const start = i + 8,
      end = start + length;
    if (end > bytes.byteLength) throw Error("Incomplete WebP chunk");
    if (type(i) === "ANMF") {
      const flags = data.getUint8(start + 15);
      const frame = {
        x: uint24(start) * 2,
        y: uint24(start + 3) * 2,
        w: uint24(start + 6) + 1,
        h: uint24(start + 9) + 1,
        delay: uint24(start + 12),
        dispose: !!(flags & 1),
        replace: !!(flags & 2),
        payload: new Uint8Array(bytes, start + 16, length - 16),
      };
      if (frame.x + frame.w > width || frame.y + frame.h > height)
        throw Error("WebP frame outside canvas");
      frames.push(frame);
    }
    i = end + (length & 1);
  }
  if (frames.length < 2) throw Error("Not animated");
  return { width, height, frames };
}

// Reuse the browser's static WebP decoder for the compressed rectangle,
// including on browsers without the WebCodecs ImageDecoder API.
function rectangle(frame) {
  const header = new Uint8Array(30);
  const view = new DataView(header.buffer);
  header.set([82, 73, 70, 70]); // RIFF
  view.setUint32(4, 22 + frame.payload.length, true);
  header.set([87, 69, 66, 80, 86, 80, 56, 88, 10], 8); // WEBP / VP8X
  if (frame.payload[0] === 65) header[20] = 16; // ALPH
  for (let i = 0; i < 3; i++) {
    header[24 + i] = (frame.w - 1) >>> (8 * i);
    header[27 + i] = (frame.h - 1) >>> (8 * i);
  }
  return new Blob([header, frame.payload], { type: "image/webp" });
}

export function webpReader(bytes) {
  const { width, height, frames } = webpFrames(bytes);
  const canvas = new OffscreenCanvas(width, height);
  const ctx = canvas.getContext("2d");
  const checkpoints = new Map();
  const stride = Math.ceil(
    frames.length /
      Math.max(
        1,
        Math.min(10, Math.floor((12 * 1024 * 1024) / (width * height * 4))),
      ),
  );
  let current = -1;
  return async (index) => {
    if (index < current) {
      current = index - (index % stride);
      ctx.clearRect(0, 0, width, height);
      ctx.drawImage(checkpoints.get(current), 0, 0);
    }
    while (current < index) {
      const prev = frames[current];
      if (prev?.dispose) ctx.clearRect(prev.x, prev.y, prev.w, prev.h);
      const f = frames[++current];
      const image = await createImageBitmap(rectangle(f));
      if (f.replace) ctx.clearRect(f.x, f.y, f.w, f.h);
      ctx.drawImage(image, f.x, f.y);
      image.close();
      if (current % stride === 0 && !checkpoints.has(current))
        checkpoints.set(current, await createImageBitmap(canvas));
    }
    const bitmap = await createImageBitmap(canvas);
    return {
      bitmap,
      index,
      width,
      height,
      count: frames.length,
      delay: frames[index].delay || 100,
    };
  };
}
