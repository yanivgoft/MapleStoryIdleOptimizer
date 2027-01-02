import { PSM } from "tesseract.js";
import { openReader } from "./presetOcr";
import { needsDecimalCheck, recoverDecimal } from "./presetReadings";
import { equipmentLine } from "./equipmentReadings";

export type Box = { x: number; y: number; width: number; height: number };
export const full: Box = { x: 0, y: 0, width: 1, height: 1 };

// Filter positive and negative comparison colors before OCR. Equipment
// amounts are white, with some enhanced labels in cyan.
function prepare(img: ImageBitmap, box: Box) {
  const width = img.width * box.width,
    height = img.height * box.height;
  const zoom = Math.min(3, 2300 / width, 2100 / height);
  const c = document.createElement("canvas");
  c.width = Math.round(width * zoom);
  c.height = Math.round(height * zoom);
  const ctx = c.getContext("2d")!;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, box.x * img.width, box.y * img.height, width, height, 0, 0, c.width, c.height);
  const pixels = ctx.getImageData(0, 0, c.width, c.height);
  const p = pixels.data;
  for (let i = 0; i < p.length; i += 4) {
    const r = p[i],
      g = p[i + 1],
      b = p[i + 2];
    const white = Math.max(r, g, b) - Math.min(r, g, b) < 65 && g - b < 24 && r - b < 32;
    const cyan = g > r + 35 && b > r + 35 && b + 24 >= g;
    const ink = white || cyan ? Math.max(0, Math.min(255, (Math.max(r, g, b) - 125) * 2.6)) : 0;
    p[i] = p[i + 1] = p[i + 2] = 255 - ink;
  }
  ctx.putImageData(pixels, 0, 0);
  return c;
}

type Token = { text: string; left: number; right: number; y: number; height: number };
function byRow(tokens: Token[]) {
  const lines: Token[][] = [];
  for (const word of tokens.sort((a, b) => a.y - b.y)) {
    const row = lines.find(([first]) => Math.abs(first.y - word.y) < Math.max(first.height, word.height) * 0.5);
    if (row) row.push(word);
    else lines.push([word]);
  }
  return lines.map((line) => line.sort((a, b) => a.left - b.left));
}

export async function readEquipment(file: File, box: Box) {
  const img = await createImageBitmap(file);
  let canvas;
  try {
    canvas = prepare(img, box);
  } finally {
    img.close();
  }
  const worker = await openReader();
  try {
    await worker.setParameters({ tessedit_pageseg_mode: PSM.SPARSE_TEXT });
    const { data } = await worker.recognize(canvas, {}, { blocks: true });
    const tokens: Token[] = [];
    for (const block of data.blocks ?? [])
      for (const paragraph of block.paragraphs)
        for (const line of paragraph.lines)
          for (const word of line.words) {
            const { x0, x1, y0, y1 } = word.bbox;
            if (word.text.trim())
              tokens.push({ text: word.text.trim(), left: x0, right: x1, y: (y0 + y1) / 2, height: y1 - y0 });
          }
    // Staggered cards can produce individually valid rows from both items.
    // Allow indentation within one card, but reject separate label columns.
    const rows = byRow(tokens);
    const starts = rows.filter((row) => equipmentLine(row.map((w) => w.text).join(" "))).map((row) => row[0]);
    if (starts.some((a) => starts.some((b) => Math.abs(a.left - b.left) > 8 * Math.max(a.height, b.height)))) {
      return { texts: [], uncertain: [], multiple: true };
    }
    const texts: string[] = [];
    const uncertain: string[] = [];
    await worker.setParameters({ tessedit_pageseg_mode: PSM.SINGLE_LINE });
    for (const row of rows) {
      const text = row.map((w) => w.text).join(" ");
      const line = equipmentLine(text);
      if (!line) {
        if (/\d/.test(text)) texts.push(text);
        continue;
      }
      const last = row[row.length - 1];
      if (needsDecimalCheck(last.text) && row.length > 1) {
        const retries: string[] = [];
        for (const factor of [1.5, 2.5]) {
          const crop = document.createElement("canvas");
          const pad = last.height * 0.35;
          crop.width = Math.ceil((last.right - last.left + 2 * pad) * factor);
          crop.height = Math.ceil((last.height + 2 * pad) * factor);
          const ctx = crop.getContext("2d")!;
          ctx.fillStyle = "white";
          ctx.fillRect(0, 0, crop.width, crop.height);
          ctx.drawImage(
            canvas,
            last.left - pad,
            last.y - last.height / 2 - pad,
            crop.width / factor,
            crop.height / factor,
            0,
            0,
            crop.width,
            crop.height,
          );
          retries.push((await worker.recognize(crop)).data.text);
        }
        const recovered = recoverDecimal(last.text, retries);
        if (recovered.warning) {
          uncertain.push(text);
          continue;
        }
        texts.push(text.slice(0, -last.text.length) + recovered.text);
      } else texts.push(text);
    }
    return { texts, uncertain, multiple: false };
  } finally {
    await worker.terminate();
  }
}
