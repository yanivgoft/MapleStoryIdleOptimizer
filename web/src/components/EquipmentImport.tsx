import { comparisonCard } from "../lib/equipmentCards";
import { useRef, useState, useEffect, type PointerEvent, type ReactNode } from "react";
import type { Box } from "../lib/equipmentOcr";
import { equipmentDraft } from "../lib/equipmentReadings";
import { type EquipSide, sideHasContent } from "../lib/equipment";
import { NONE_STAT } from "../lib/cubes";
import "./presetImport.css";
import "./equipmentImport.css";

type Props = {
  replacement: boolean;
  title: string;
  stats: string[];
  side: EquipSide;
  onChange: (side: EquipSide) => void;
  editor: (draft: EquipSide, edit: (side: EquipSide) => void) => ReactNode;
};
function point(e: PointerEvent<HTMLDivElement>) {
  const rect = e.currentTarget.getBoundingClientRect();
  const clamp = (v: number) => Math.min(1, Math.max(0, v));
  return { x: clamp((e.clientX - rect.left) / rect.width), y: clamp((e.clientY - rect.top) / rect.height) };
}
export function EquipmentImport({ replacement, title, stats, side, onChange, editor }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const sequence = useRef(0);
  const [file, setFile] = useState<File>();
  const [url, setUrl] = useState("");
  const [area, setArea] = useState<Box>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState<EquipSide>();
  const [skipped, setSkipped] = useState<string[]>([]);
  const [undo, setUndo] = useState<{ before: EquipSide; after: EquipSide }>();
  useEffect(() => {
    if (!file) return;
    const src = URL.createObjectURL(file);
    setUrl(src);
    return () => URL.revokeObjectURL(src);
  }, [file]);
  useEffect(
    () => () => {
      sequence.current++;
    },
    [],
  );
  function reset(next?: File) {
    sequence.current++;
    drag.current = null;
    setUrl("");
    setFile(next);
    setBusy(false);
    setError("");
    setDraft(undefined);
    setArea(undefined);
    setSkipped([]);
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    const start = drag.current;
    if (!start || busy) return;
    const pos = point(e);
    setArea({
      x: Math.min(start.x, pos.x),
      y: Math.min(start.y, pos.y),
      width: Math.abs(start.x - pos.x),
      height: Math.abs(start.y - pos.y),
    });
  }
  async function scan() {
    if (!file || busy) return;
    const id = ++sequence.current;
    setBusy(true);
    setError("");
    setDraft(undefined);
    setSkipped([]);
    try {
      const { readEquipment, full } = await import("../lib/equipmentOcr");
      if (id !== sequence.current) return;
      const { texts, uncertain, multiple } = await readEquipment(file, area ?? full);
      if (id !== sequence.current) return;
      if (multiple) {
        setError("Found more than one column. Drag around just one item’s stat rows and try again.");
        return;
      }
      const result = equipmentDraft(texts, stats);
      setSkipped([...uncertain, ...result.skipped]);
      if (!result.count) setError("No equipment stats found. Select one item’s stat rows or try a clearer photo.");
      else setDraft(result.side);
    } catch {
      if (id === sequence.current) setError("Unable to read the image. Try a PNG or JPEG and check your connection.");
    } finally {
      if (id === sequence.current) setBusy(false);
    }
  }
  const incomplete = draft?.lines.some((l) => l.stat !== NONE_STAT && l.value === null);
  const apply = () => {
    if (!draft || incomplete || !sideHasContent(draft)) return;
    if (dialog.current?.querySelector('[aria-invalid="true"]')) {
      setError("Correct the highlighted value before applying.");
      return;
    }
    setUndo({ before: side, after: draft });
    onChange(draft);
    dialog.current?.close();
  };
  return (
    <div className="preset-import equip-import">
      <button type="button" aria-label={"Import screenshot for " + title} onClick={() => dialog.current?.showModal()}>
        Import screenshot
      </button>
      {undo?.after === side && (
        <button
          type="button"
          aria-label={"Undo import for " + title}
          onClick={() => {
            onChange(undo.before);
            setUndo(undefined);
          }}
        >
          Undo
        </button>
      )}
      <dialog ref={dialog} aria-label={"Import " + title} onClose={() => reset()}>
        <header>
          <strong>{title} · Screenshot</strong>
          <button type="button" onClick={() => dialog.current?.close()}>
            Cancel
          </button>
        </header>
        <div className="preset-body">
          <p>Choose an English equipment screenshot. Your photo stays on this device.</p>
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            aria-label={"Choose photo for " + title}
            disabled={busy}
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) reset(f);
            }}
          />
          {url && (
            <>
              <p>Check the highlighted area. Drag to select one item’s stat rows if needed. Include labels and values.</p>
              <div
                className="equipment-photo"
                onPointerDown={(e) => {
                  if (busy || !e.isPrimary) return;
                  e.currentTarget.setPointerCapture(e.pointerId);
                  drag.current = point(e);
                }}
                onPointerMove={move}
                onPointerUp={(e) => {
                  if (!drag.current) return;
                  const a = point(e);
                  const b = drag.current;
                  if (Math.abs(a.x - b.x) < 0.05 || Math.abs(a.y - b.y) < 0.05) {
                    setArea(undefined);
                  } else move(e);
                  drag.current = null;
                  setDraft(undefined);
                  setSkipped([]);
                  setError("");
                }}
                onPointerCancel={() => {
                  drag.current = null;
                  setArea(undefined);
                }}
              >
                <img
                  onLoad={(e) => setArea(comparisonCard(e.currentTarget, replacement))}
                  src={url}
                  alt="Equipment screenshot"
                  draggable={false}
                />
                {area && (
                  <span
                    style={{
                      left: area.x * 100 + "%",
                      top: area.y * 100 + "%",
                      width: area.width * 100 + "%",
                      height: area.height * 100 + "%",
                    }}
                  />
                )}
              </div>
              <div className="equipment-scan">
                <button type="button" disabled={busy} onClick={scan}>
                  {area ? "Read selection" : "Read screenshot"}
                </button>
                {area && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setArea(undefined);
                      setDraft(undefined);
                      setSkipped([]);
                    }}
                  >
                    Reset selection
                  </button>
                )}
              </div>
            </>
          )}
          <div role="status">{busy ? "Reading equipment…" : error}</div>
          {!!skipped.length && (
            <details>
              <summary>Not imported · {skipped.length} rows</summary>
              <p>Unsupported, uncertain or extra lines. Check the photo before applying.</p>
              <ul>
                {skipped.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            </details>
          )}
          {draft && (
            <>
              <p>
                Verify all six fields, especially decimals. Applying replaces only {title.toLowerCase()}. Empty lines
                clear previous values.
              </p>
              {draft.attack === null && <p className="preset-alert">Attack was not read. Check the fixed value.</p>}
              {editor(draft, setDraft)}
            </>
          )}
        </div>
        {draft && (
          <footer>
            <button
              type="button"
              className="preset-apply"
              disabled={incomplete || !sideHasContent(draft)}
              onClick={apply}
            >
              Apply to {title.toLowerCase()}
            </button>
          </footer>
        )}
      </dialog>
    </div>
  );
}
