import type { Box } from "./equipmentOcr";

// Landscape comparison panels are centered and scale with screen height.
// Check for both lime On-Equip Effect headings before suggesting either crop.
export function comparisonCard(image: HTMLImageElement, replacement: boolean): Box | undefined {
  const scale = 589 / image.naturalHeight;
  const width = image.naturalWidth * scale;
  if (!Number.isFinite(width) || width < 660) return;
  const canvas = document.createElement("canvas");
  canvas.width = 660;
  canvas.height = 26;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.drawImage(image, 330 - width / 2, -272, width, 589);
  const pixels = ctx.getImageData(0, 0, 660, 26).data;
  for (const start of [15, 303]) {
    let columns = 0;
    for (let x = start; x < start + 102; x++) {
      for (let y = 0; y < 26; y++) {
        const i = 4 * (y * 660 + x);
        const r = pixels[i],
          g = pixels[i + 1],
          b = pixels[i + 2];
        if (g > 115 && r > 90 && g >= r && g - b > 50) {
          columns++;
          break;
        }
      }
    }
    if (columns < 45) return;
  }
  return { x: 0.5 + (replacement ? -34 : -322) / width, y: 300 / 589, width: 276 / width, height: 200 / 589 };
}
