import { parseRoll, type TrackText } from "./slotReadings";
import { openReader } from "./presetOcr";
import { PSM } from "tesseract.js";
export async function scanSlot(file: File, artifact: boolean, stats: string[]) {
  const img = await createImageBitmap(file);
  try {
    const k = img.height / 589;
    function crop(x: number, y: number, w: number, h: number, zoom = 4) {
      const c = document.createElement("canvas");
      c.width = w * zoom;
      c.height = h * zoom;
      const ctx = c.getContext("2d")!;
      ctx.drawImage(img, img.width / 2 + (x - 640) * k, y * k, w * k, h * k, 0, 0, c.width, c.height);
      return ctx;
    }
    const worker = await openReader();
    try {
      async function read(x: number, y: number, w: number, h: number, threshold = 138) {
        const ctx = crop(x, y, w, h);
        const c = ctx.canvas;
        const pixels = ctx.getImageData(0, 0, c.width, c.height),
          d = pixels.data;
        for (let i = 0; i < d.length; i += 4)
          d[i] = d[i + 1] = d[i + 2] = 255 - (Math.max(d[i], d[i + 1], d[i + 2]) - threshold + 35) * 3.6;
        ctx.putImageData(pixels, 0, 0);
        // Encode these small crops immediately. The browser can defer canvas.toBlob during rapid imports.
        return (await worker.recognize(c.toDataURL())).data.text.trim().replace(/\s+/g, " ");
      }
      await worker.setParameters({ tessedit_pageseg_mode: PSM.SINGLE_LINE });

      const tracks: TrackText[] = [];
      if (!artifact) {
        for (const y of [0, 135]) {
          const rarity = await read(752, 144 + y, 90, 20, 95);
          const pity = rarity.toLowerCase() === "mystic" ? "" : await read(987, 140 + y, 72, 19);
          const lines = [];
          for (const t of [176, 202, 228]) {
            let text = await read(734, t + y, 325, 25);
            if (!parseRoll(text, stats)) {
              await worker.setParameters({ tessedit_pageseg_mode: PSM.SINGLE_BLOCK });
              const label = await read(735, t + y - 2, 164, 29);
              const amount = await read(988, t + y - 2, 70, 29);
              await worker.setParameters({ tessedit_pageseg_mode: PSM.SINGLE_LINE });
              if (parseRoll(label + " " + amount, stats)) text = label + " " + amount;
            }
            lines.push(text);
          }
          tracks.push({ rarity, pity, lines });
        }
        return { kind: "gear" as const, tracks };
      }
      const title = await read(564, 116, 151, 26);
      const digit = await read(821, 233, 17, 23);
      const star = /^[0-7]$/.test(digit) ? Number(digit) : NaN;
      // The inventory effect takes a variable number of rows. Locate the yellow
      // Potential Options heading, then sample successive rows at a fixed pitch.
      const pixels = crop(488, 270, 117, 105, 1).getImageData(0, 0, 117, 105).data;
      let sum = 0,
        count = 0;
      for (let i = 0; i < pixels.length; i += 4) {
        const r = pixels[i],
          g = pixels[i + 1],
          b = pixels[i + 2];
        if (r > 100 && g > 110 && g - b > 60 && r - b > 45) {
          count++;
          sum += Math.floor(i / 468);
        }
      }
      const lines = [];
      if (count > 40) {
        const center = 270 + Math.round(sum / count) + 40;
        for (let i = 0; i < 3; i++) lines.push(await read(592, center + Math.round(i * 42.5) - 12, 236, 24, 110));
      }
      return { kind: "artifact" as const, title, star, lines };
    } finally {
      await worker.terminate();
    }
  } finally {
    img.close();
  }
}
