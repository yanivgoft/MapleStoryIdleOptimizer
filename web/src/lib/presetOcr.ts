import { overview, details, recoverDecimal } from "./presetReadings";
import { createWorker, PSM, type Worker } from "tesseract.js";
import workerPath from "tesseract.js/dist/worker.min.js?url";
import corePath from "tesseract.js-core/tesseract-core-lstm.wasm.js?url";
import english from "@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz?url";

export async function openReader() {
  const worker = await createWorker("eng", 1, {
    workerPath,
    corePath,
    langPath: new URL(".", new URL(english, location.href)).href,
    cacheMethod: "none",
    workerBlobURL: false,
  });
  await worker.setParameters({ tessedit_pageseg_mode: PSM.SINGLE_BLOCK });
  return worker;
}

// Find the centered, light Stat Info sheet against the dimmed game.
// Column coverage tolerates text, row coverage tolerates the CP bar.
function panel(img: ImageBitmap) {
  const c = document.createElement("canvas");
  const w = (c.width = Math.min(img.width, 1600));
  const h = (c.height = Math.round((img.height * w) / img.width));
  const ctx = c.getContext("2d")!;
  ctx.drawImage(img, 0, 0, w, h);
  const pixels = ctx.getImageData(0, 0, w, h).data;
  const light = (x: number, y: number) => pixels[4 * (y * w + x) + 1] > 177;
  function span(n: number, ok: (p: number) => boolean) {
    let a = Math.floor(n / 2),
      b = a;
    while (a > 0 && ok(a - 1)) a--;
    while (b < n && ok(b)) b++;
    return [a, b];
  }
  const [l, r] = span(w, (x) => {
    let n = 0;
    for (let y = Math.floor(h * 0.32); y < h * 0.7; y++) if (light(x, y)) n++;
    return n > h * 0.21;
  });
  const width = r - l;
  const [t, b] = span(h, (y) => {
    let n = 0;
    for (let x = l; x < r; x++) if (light(x, y)) n++;
    return n > width * 0.27;
  });
  const ratio = (b - t) / width;
  if (width < 140 || !(ratio >= 0.65 && ratio <= 1.6)) throw new Error("Stat Info panel not found");
  return {
    x: (l * img.width) / w,
    y: (t * img.height) / h,
    width: (width * img.width) / w,
    detail: ratio < 0.98,
    ratio,
  };
}

export async function readScreen(worker: Worker, file: File) {
  const img = await createImageBitmap(file);
  try {
    const p = panel(img);
    const scale = p.width / (p.detail ? 384 : 274);
    const c = document.createElement("canvas");
    const ctx = c.getContext("2d")!;
    async function crop(x: number, y: number, width: number, height: number) {
      c.width = width * 4;
      c.height = height * 4;
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(img, p.x + x * scale, p.y + y * scale, width * scale, height * scale, 0, 0, c.width, c.height);
      const { data } = await worker.recognize(c, {}, { blocks: true });
      return (
        data.blocks?.flatMap((b) =>
          b.paragraphs.flatMap((p) =>
            p.lines.map((l) => ({ text: l.text.trim(), y: y + (l.bbox.y0 + l.bbox.y1) / 8 })),
          ),
        ) ?? []
      );
    }
    if (p.detail) return details(await crop(5, 4, 375, 254), await crop(30, 172, 156, 84));
    const labels = await crop(10, 4, 168, 335);
    const values = await crop(179, 4, 86, 335);
    const readings = [];
    for (const line of values) {
      const [reading] = overview(labels, [line]);
      if (!reading) continue;
      // Some phone decoders lose a decimal in the full column. Only
      // revisit impossible integer percentages, using the original pixels.
      if (reading.key === "def_pen" && reading.value >= 100 && /^\d{3}\s*%$/.test(line.text)) {
        const retries: string[] = [];
        for (const zoom of [5, 7]) {
          const y = Math.round(line.y);
          c.width = 76 * zoom;
          c.height = 22 * zoom;
          ctx.imageSmoothingQuality = "high";
          ctx.drawImage(img, p.x + 192 * scale, p.y + (y - 11) * scale, 76 * scale, 22 * scale,
            0, 0, c.width, c.height);
          try {
            retries.push((await worker.recognize(c)).data.text.trim());
          } catch {
            break; // Keep the original unchecked value and the rest of the photo.
          }
        }
        reading.value = recoverDecimal(reading.value, retries);
      }
      readings.push(reading);
    }
    return readings;
  } finally {
    img.close();
  }
}
