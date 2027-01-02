import { useRef, useState } from "react";
import type { Card } from "../lib/companionOcr";
import { LEVEL_OPTIONS } from "../lib/companions";
import "./presetImport.css";

type Levels = Record<string, number>;
export function CompanionImport({
  levels,
  names,
  apply,
}: {
  levels: Levels;
  names: readonly string[];
  apply: (next: Levels) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const sequence = useRef(0);
  const [rows, setRows] = useState<Card[]>([]);
  const [status, setStatus] = useState("");
  const [undo, setUndo] = useState<{ before: Levels; after: Levels }>();
  const count = rows.filter((r) => r.level !== null).length;
  async function scan(file: File) {
    const id = ++sequence.current;
    setStatus("Reading levels…");
    setRows([]);
    try {
      const { readCompanions } = await import("../lib/companionOcr");
      const cards = (await readCompanions(file)).filter((r) => names.includes(r.name));
      if (id !== sequence.current) return;
      setRows(cards);
      setStatus(
        cards.length
          ? ""
          : "Couldn’t find the companion grid. Use the full landscape screen with the gold card at the top left of the list.",
      );
    } catch {
      if (id === sequence.current) setStatus("Couldn’t read this image. Try a PNG or JPEG screenshot.");
    }
  }
  return (
    <div className="preset-import">
      <button type="button" onClick={() => dialog.current?.showModal()}>
        Import companion screenshot
      </button>
      {undo?.after === levels && (
        <button
          type="button"
          onClick={() => {
            apply(undo.before);
            setUndo(undefined);
          }}
        >
          Undo import
        </button>
      )}
      <dialog
        ref={dialog}
        aria-label="Import companion levels"
        onClose={() => {
          sequence.current++;
          setRows([]);
          setStatus("");
        }}
      >
        <header>
          <strong>Import companion levels</strong>
          <button type="button" onClick={() => dialog.current?.close()}>
            Cancel
          </button>
        </header>
        <div className="preset-body">
          <p>
            Choose a full landscape screenshot with the companion list scrolled to the top. The photo stays on your
            device.
          </p>
          <input
            type="file"
            aria-label="Choose companion screenshot"
            accept="image/png,image/jpeg,image/webp"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) void scan(f);
            }}
          />
          <div role="status">{status}</div>
          {rows.length > 0 && (
            <p>
              Check the names and levels against the portraits. Only green cards are included. Missing or unreadable
              levels stay unchanged.
            </p>
          )}
          {rows.map((r) => (
            <label key={r.name} className="preset-row companion-scan-row">
              <img src={r.portrait} alt="" />
              <span>
                {r.name}
                <small>Current {levels[r.name] ?? "–"}</small>
              </span>
              <select
                aria-label={"Import " + r.name + " level"}
                value={r.level ?? ""}
                onChange={(e) => {
                  const level = Number(e.target.value) || null;
                  setRows(rows.map((a) => (a.name === r.name ? { ...a, level } : a)));
                }}
              >
                <option value="">Keep current</option>
                {LEVEL_OPTIONS.slice(1).map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
        {rows.length > 0 && (
          <footer>
            <button
              className="preset-apply"
              type="button"
              disabled={!count}
              onClick={() => {
                const next = { ...levels };
                for (const row of rows) if (row.level !== null) next[row.name] = row.level;
                setUndo({ before: levels, after: next });
                apply(next);
                dialog.current?.close();
              }}
            >
              Apply {count} levels
            </button>
          </footer>
        )}
      </dialog>
    </div>
  );
}
