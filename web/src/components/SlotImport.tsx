import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { ArtifactInfo, ArtifactSchema, ArtifactsState } from "../types";
import { setStar, setLine, lineCount, starOptions } from "../lib/artifacts";
import type { PotentialTables } from "../lib/artifactPotentials";
import { setRow, type CubesMeta, type CubesState } from "../lib/cubes";
import { artifactReading, gearReading, sameArtifact } from "../lib/slotReadings";
import "./presetImport.css";

type Props = { label: string } & (
  | { kind: "gear"; slot: string; meta: CubesMeta; state?: CubesState; onState: (s: CubesState) => void }
  | {
      kind: "artifact";
      info: ArtifactInfo;
      art: ArtifactSchema;
      tables: PotentialTables;
      state: ArtifactsState;
      onState: (s: ArtifactsState) => void;
    }
);
type Scan = Awaited<ReturnType<typeof import("../lib/slotOcr").scanSlot>>;

export function SlotImport(p: Props) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        className="link"
        aria-label={"Import screenshot for " + p.label}
        onClick={() => setOpen(true)}
      >
        Screenshot
      </button>
      {open && createPortal(<Review {...p} close={() => setOpen(false)} />, document.body)}
    </>
  );
}
function Review(p: Props & { close: () => void }) {
  const id = useRef(0);
  const [data, setData] = useState<Scan>();
  const [message, setMessage] = useState("");
  const [skip, setSkip] = useState<number[]>([]);
  async function scan(file: File) {
    const token = ++id.current;
    setData(undefined);
    setSkip([]);
    setMessage("Reading screenshot…");
    try {
      const { scanSlot } = await import("../lib/slotOcr");
      const result = await scanSlot(file, p.kind === "artifact", p.kind === "gear" ? p.meta.stats : p.tables.stats);
      if (token !== id.current) return;
      setData(result);
      setMessage("");
    } catch {
      if (token === id.current) setMessage("Unable to read this photo. Try a clear PNG or JPEG.");
    }
  }
  const groups: { title: string; details: string; valid: boolean }[] = [];
  let apply: (() => void) | undefined;
  let warning = "";
  if (data?.kind === "gear" && p.kind === "gear") {
    let next = p.state ?? {};
    data.tracks.forEach((raw, i) => {
      const type = p.meta.potential_types[i];
      const row = gearReading(p.meta, p.slot, type, raw);
      groups.push({
        title: type,
        valid: !!row,
        details: row
          ? [row.rarity === "mystic" ? "Mystic" : raw.rarity + " · " + row.pity + " pity", ...raw.lines].join(" · ")
          : "Couldn’t verify the rarity, pity or all three rolls. This track will stay unchanged.",
      });
      if (row && !skip.includes(i)) next = setRow(next, p.slot, type, row);
    });
    apply = () => p.onState(next);
  }
  if (data?.kind === "artifact" && p.kind === "artifact") {
    const { info, art, tables } = p;
    if (!sameArtifact(p.label, data.title))
      warning = "Couldn’t match the selected artifact. Open " + p.label + " in the game and try again.";
    else if (!starOptions(art, info.key).some((o) => o.value === data.star))
      warning = "Couldn’t verify this artifact’s star level.";
    else {
      let next = setStar(art, p.state, info.key, data.star);
      for (let i = 0; i < lineCount(info); i++) {
        if (data.star < (tables.line_min_star[info.rank]?.[i] ?? 0)) continue;
        const text = data.lines[i] ?? "";
        const roll = artifactReading(tables, text);
        if (roll && !skip.includes(groups.length)) next = setLine(art, next, info.key, i, roll);
        groups.push({
          title: "Line " + (i + 1),
          valid: !!roll,
          details: roll ? roll.rarity + " · " + text : "Couldn’t verify this line. Its previous value will be kept.",
        });
      }
      apply = () => p.onState(next);
    }
  }
  return (
    <div className="preset-import">
      <dialog
        aria-label={"Import " + p.label}
        ref={(el) => {
          if (el && !el.open) el.showModal();
        }}
        onClose={p.close}
      >
        <header>
          <strong>{p.label} · Screenshot</strong>
          <button type="button" onClick={p.close}>
            Cancel
          </button>
        </header>
        <div className="preset-body">
          <p>
            Choose a full landscape screenshot of{" "}
            {p.kind === "gear" ? "Potential Options for " + p.label : "the selected artifact’s details"}. Your photo
            stays on this device.
          </p>
          <input
            type="file"
            aria-label="Choose slot screenshot"
            accept="image/png,image/jpeg,image/webp"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) void scan(file);
            }}
          />
          <div role="status">{warning || message}</div>
          {apply && (
            <p>
              {data?.kind === "artifact"
                ? "Set " +
                  p.label +
                  " to " +
                  data.star +
                  " ★ and update checked lines. Locked lines and equipped slots stay unchanged."
                : "Confirm this is your " +
                  p.label +
                  " slot. Checked tracks replace their rarity, pity and all three lines."}
            </p>
          )}
          {groups.map((g, i) => (
            <label key={i} className="preset-row" style={{ gridTemplateColumns: "22px 1fr" }}>
              <input
                type="checkbox"
                disabled={!g.valid}
                checked={g.valid && !skip.includes(i)}
                onChange={(e) => setSkip(e.target.checked ? skip.filter((x) => x !== i) : [...skip, i])}
              />
              <span>
                {g.title}
                <small>{g.details}</small>
              </span>
            </label>
          ))}
        </div>
        {apply && (
          <footer>
            <button
              className="preset-apply"
              type="button"
              disabled={p.kind === "gear" && !groups.some((g, i) => g.valid && !skip.includes(i))}
              onClick={() => {
                apply?.();
                p.close();
              }}
            >
              Apply to {p.label}
            </button>
          </footer>
        )}
      </dialog>
    </div>
  );
}
