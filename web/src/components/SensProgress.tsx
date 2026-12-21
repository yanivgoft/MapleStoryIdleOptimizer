import type { SensProgress as Progress } from "../lib/sensitivity";
import { progressText } from "../lib/sensitivity";
import { ProgressBar } from "./ProgressBar";
import "./sensitivity.css";

/**
 * Progress of a streamed stat-value calculation: a progress bar (role="progressbar", the counts are its value text) and a visible line "Calculating <what>: 12 of 29 rows".
 * The live region says only "Calculating <what>" and does not change while rows arrive, so a screen reader is not read every row; the visible line is hidden from it for the
 * same reason (the bar carries the numbers).  Before the first row the server is setting up the character (a moving bar without numbers).  No DPS figure anywhere.
 */
export function SensProgress({ progress, what = "stat values" }: { progress: Progress; what?: string }) {
  const preparing = progress.stage === "preparing";
  return (
    <div className="sens-progress">
      <span role="status" className="sr-only">
        {preparing ? `Preparing ${what}` : `Calculating ${what}`}
      </span>
      <span className="sens-loading" aria-hidden="true">
        <span className="spinner" /> {preparing ? "Setting up your character..." : `Calculating ${what}: ${progressText(progress)}`}
      </span>
      {preparing ? (
        <ProgressBar label={`Progress of the ${what}`} valueText="Setting up your character" />
      ) : (
        <ProgressBar label={`Progress of the ${what}`} value={progress.done} max={progress.total} fraction={progress.fraction} valueText={progressText(progress)} />
      )}
    </div>
  );
}
