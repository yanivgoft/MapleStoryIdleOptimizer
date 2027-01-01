import { useEffect, useRef, useState } from "react";
import type { ClassSchema, FormState } from "../types";
import { getValue, groupFields, visibleGroups } from "../lib/schemaForm";
import { review, checked, applyReviewed, type Proposal } from "../lib/presetReview";
import type { Reading } from "../lib/presetReadings";
import "./presetImport.css";

type Props = { state: FormState; schema: ClassSchema; onState: (s: FormState) => void };
export function PresetImport({ state, schema, onState }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const run = useRef(0);
  const [rows, setRows] = useState<Proposal[]>([]);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [undo, setUndo] = useState<{ before: FormState; after: FormState; count: number }>();
  const [photos, setPhotos] = useState<File[]>([]);
  const [preview, setPreview] = useState<number>();
  const [url, setUrl] = useState("");
  useEffect(
    () => () => {
      run.current++;
    },
    [],
  );
  useEffect(() => {
    const file = preview === undefined ? undefined : photos[preview];
    if (!file) {
      setUrl("");
      return;
    }
    const src = URL.createObjectURL(file);
    setUrl(src);
    return () => URL.revokeObjectURL(src);
  }, [photos, preview]);
  function clear() {
    run.current++;
    setBusy("");
    setRows([]);
    setMessage("");
    setPhotos([]);
    setPreview(undefined);
  }
  async function scan(files: File[]) {
    if (!files.length) return;
    clear();
    if (files.length > 12) {
      setMessage("Choose up to 12 photos of the same preset.");
      return;
    }
    const id = run.current;
    setBusy("Loading the on-device reader…");
    setPhotos(files);
    const results: Reading[][] = [];
    let worker;
    try {
      const { openReader, readScreen } = await import("../lib/presetOcr");
      if (id !== run.current) return;
      worker = await openReader();
      for (const file of files) {
        if (id !== run.current) return;
        setBusy("Reading photo " + (results.length + 1) + " of " + files.length + "…");
        try {
          results.push(await readScreen(worker, file));
        } catch {
          results.push([]);
        }
      }
      if (id !== run.current) return;
      const proposed = review(schema, state.contentType, results);
      setRows(proposed);
      const skipped = results.flatMap((r, i) => (r.length ? [] : [i + 1]));
      if (!proposed.length)
        setMessage(
          "No matching stats. Use full English Stat Info screenshots and check the selected class and content.",
        );
      else if (skipped.length)
        setMessage("Could not read photos " + skipped.join(", ") + ". Their values will stay unchanged.");
    } catch {
      if (id === run.current) setMessage("Could not load the reader. Check your connection and try again.");
    } finally {
      if (id === run.current) setBusy("");
      await worker?.terminate();
    }
  }
  const missing = rows.length
    ? visibleGroups(groupFields(schema), state.contentType)
        .filter((g) =>
          ["Offense", "Main stats", "Damage modifiers", "Additional bonuses", "Skill levels"].includes(g.name),
        )
        .flatMap((g) => g.fields)
        .filter((f) => !rows.some((r) => r.field.key === f.key))
    : [];
  const count = rows.filter((r) => r.selected).length;
  const invalid = rows.some((r) => r.selected && checked(r.field, r.text) === null);
  function edit(index: number, patch: Partial<Proposal>) {
    setRows((current) => current.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  }
  function apply() {
    const next = applyReviewed(state, rows);
    setUndo({ before: state, after: next, count });
    onState(next);
    dialog.current?.close();
  }
  return (
    <div className="preset-import">
      <button type="button" onClick={() => dialog.current?.showModal()}>
        Import preset screenshots
      </button>
      {undo?.after === state && (
        <span role="status">
          {" "}
          Applied {undo.count} stats.{" "}
          <button
            type="button"
            onClick={() => {
              onState(undo.before);
              setUndo(undefined);
            }}
          >
            Undo
          </button>
        </span>
      )}
      <dialog ref={dialog} aria-label="Import preset screenshots" onClose={clear}>
        <header>
          <strong>Import preset screenshots</strong>
          <button type="button" onClick={() => dialog.current?.close()}>
            Cancel
          </button>
        </header>
        <div className="preset-body">
          <strong>
            {schema.name} · {state.contentType}
          </strong>
          <p>
            Choose full screenshots of Stat Info from one English preset. Scroll to include all rows. For Attack and
            your main stat, also open ⓘ and capture Current Stats.
          </p>
          <p>Photos stay on this device. Only confirmed values enter your calculator.</p>
          <input
            type="file"
            aria-label="Choose preset screenshots"
            multiple
            accept="image/png,image/jpeg,image/webp"
            disabled={!!busy}
            onChange={(e) => {
              const files = Array.from(e.target.files ?? []);
              e.target.value = "";
              void scan(files);
            }}
          />
          <div role="status">{busy || message}</div>
          {!!rows.length && (
            <>
              <p>
                Check each reading before applying. Only applicable stats are shown. Unlisted values stay unchanged.
                Shared fields affect all presets.
              </p>
              {missing.length > 0 && (
                <details>
                  <summary>Check manually · {missing.length} {missing.length === 1 ? "field" : "fields"}</summary>
                  <p>{missing.map((f) => f.label).join(", ")}. Check these manually if needed.</p>
                </details>
              )}
              <label>
                Check photo{" "}
                <select
                  value={preview ?? ""}
                  onChange={(e) => setPreview(e.target.value === "" ? undefined : Number(e.target.value))}
                >
                  <option value="">Choose photo</option>
                  {photos.map((f, i) => (
                    <option key={i} value={i}>
                      {i + 1} · {f.name}
                    </option>
                  ))}
                </select>
              </label>
              {url && <img src={url} alt="Selected preset screenshot" />}
              {rows.map(({ field, text, selected, warning, source }, i) => {
                const bad = checked(field, text) === null;
                return (
                  <div className="preset-row" key={field.key}>
                    <input
                      aria-label={"Apply " + field.label}
                      type="checkbox"
                      checked={selected}
                      onChange={(e) => edit(i, { selected: e.target.checked })}
                    />
                    <div>
                      {field.label}
                      {field.unit === "%" && !field.label.includes("%") ? " %" : ""}
                      <small>
                        Current {getValue(state, field) ?? "—"} · Photo {source}
                        {field.per_content ? "" : " · Shared"}
                      </small>
                      {warning && <small className="preset-alert">{warning}</small>}
                      {bad && <small className="preset-alert">Enter a valid value or skip.</small>}
                    </div>
                    <input
                      type="text"
                      inputMode="decimal"
                      aria-label={"Import " + field.label}
                      aria-invalid={bad}
                      value={text}
                      onChange={(e) => edit(i, { text: e.target.value, selected: true })}
                    />
                  </div>
                );
              })}
            </>
          )}
        </div>
        {!!rows.length && (
          <footer>
            <button type="button" onClick={() => setRows(rows.map((r) => ({ ...r, selected: false })))}>
              Clear selection
            </button>
            <button className="preset-apply" type="button" disabled={!count || invalid} onClick={apply}>
              Apply {count} stats
            </button>
          </footer>
        )}
      </dialog>
    </div>
  );
}
