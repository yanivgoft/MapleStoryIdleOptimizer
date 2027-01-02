import { COMPANION_MAX_LEVEL } from "./companions";
export const roster = [
  "Hero",
  "Paladin",
  "Dark Knight",
  "IL Mage",
  "FP Mage",
  "Bishop",
  "Bow Master",
  "Marksman",
  "Night Lord",
  "Shadower",
  "Buccaneer",
  "Corsair",
  "Night Walker",
  "Wind Archer",
  "Blaze Wizard",
  "Dawn Warrior",
];

function surface(width: number, height: number) {
  const c = document.createElement("canvas");
  c.width = width;
  c.height = height;
  return c.getContext("2d", { willReadFrequently: true })!;
}
const scale = 3;
function gray(ctx: CanvasRenderingContext2D) {
  const a = ctx.getImageData(0, 0, ctx.canvas.width, ctx.canvas.height).data;
  const g = new Float32Array(a.length / 4);
  for (let i = 0; i < g.length; i++) g[i] = (a[4 * i] + a[4 * i + 1] + a[4 * i + 2]) / 3;
  return g;
}
function template(level: number) {
  const ctx = surface(34 * scale, 16 * scale);
  ctx.scale(scale, scale);
  ctx.fillStyle = "#888";
  ctx.fillRect(0, 0, 34, 16);
  ctx.font = "bold 10.5px Arial";
  ctx.textAlign = "right";
  ctx.lineJoin = "round";
  ctx.lineWidth = 2.5;
  ctx.strokeStyle = "#222";
  ctx.fillStyle = "white";
  const text = "Lv. " + level;
  ctx.strokeText(text, 32, 12);
  ctx.fillText(text, 32, 12);
  return gray(ctx);
}
// Compare only the units digit at 3x scale. Search ±5 pixels for subpixel layout differences.
function match(g: Float32Array, t: Float32Array) {
  let best = 0;
  for (let y = -5; y <= 5; y++)
    for (let x = -5; x <= 5; x++) {
      let dot = 0,
        a = 0,
        b = 0;
      for (let j = 9; j < 42; j += 2)
        for (let i = 76; i < 99; i += 2) {
          const u = t[j * 102 + i] - 145,
            v = g[(j + y) * 120 + i + x + 9] - 145;
          dot += u * v;
          a += u * u;
          b += v * v;
        }
      best = Math.max(best, dot / Math.sqrt(a * b || 1));
    }
  return best;
}

export interface Card {
  name: string;
  portrait: string;
  level: number | null;
}
export function classify(scores: number[], lead: number): number | null {
  const tens = lead >= 95;
  if (lead > 80 && !tens) return null;
  const options = scores
    .map((score, i) => ({ score, level: i + 1 }))
    .filter((s) => s.level >= 10 === tens && s.level <= COMPANION_MAX_LEVEL)
    .sort((a, b) => b.score - a.score);
  const [first, second] = options;
  return first && second && first.score >= 0.34 && first.score - second.score >= 0.04 ? first.level : null;
}

// A leading 1 has a tall white stem with a dark outline on both sides.
// In a single-digit label this area contains the space after "Lv.".
function leadingOne(g: Float32Array) {
  let lead = 0;
  for (let x = 70; x <= 80; x++) {
    let d = 0;
    for (let y = 14; y < 33; y++) d += g[y * 120 + x] - (g[y * 120 + x - 5] + g[y * 120 + x + 5]) / 2;
    lead = Math.max(lead, d / 19);
  }
  return lead;
}
export async function readCompanions(file: File): Promise<Card[]> {
  const image = await createImageBitmap(file);
  try {
    const ctx = surface(120, 48);
    const card = surface(132, 132);
    // Centered landscape layout in 589-high reference units. The gold card
    // occupies slot zero. Never compact missing cards or use ranking order.
    const k = image.height / 589;
    const templates = Array.from({ length: COMPANION_MAX_LEVEL }, (_, i) => template(i + 1));
    const rows: Card[] = [];
    for (let slot = 0; slot <= roster.length + 1; slot++) {
      const right = image.width / 2 + (287 + 72 * (slot % 4)) * k;
      const top = (73 + 91.5 * Math.floor(slot / 4)) * k;
      card.drawImage(image, right - 62 * k, top - 3 * k, 66 * k, 66 * k, 0, 0, 132, 132);
      const pixels = card.getImageData(0, 0, 132, 132).data;
      let green = 0,
        gold = 0;
      for (let j = 0; j < pixels.length; j += 4) {
        const r = pixels[j],
          g = pixels[j + 1],
          b = pixels[j + 2];
        if (g > 145 && g - r > 35 && b > 100 && g - b > 8) green++;
        if (r > 180 && g > 135 && r - b > 70 && r > g) gold++;
      }
      if (slot === 0) {
        if (gold < 1000 || green > 800) return [];
        continue;
      }
      if (slot > roster.length) {
        if (green > 1000) return [];
        break;
      }
      if (green < 800) continue;
      ctx.drawImage(image, right - 35 * k, top, 40 * k, 16 * k, 0, 0, 120, 48);
      const g = gray(ctx);
      rows.push({
        name: roster[slot - 1],
        portrait: card.canvas.toDataURL(),
        level: classify(
          templates.map((t) => match(g, t)),
          leadingOne(g),
        ),
      });
    }
    return rows.length >= 4 ? rows : [];
  } finally {
    image.close();
  }
}
