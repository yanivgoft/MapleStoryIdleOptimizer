import "./progress.css";

interface Props {
  /** accessible name ("Stat values progress") */
  label: string;
  /** rows done / rows in all: the numbers the screen reader gets (aria-valuenow / aria-valuemax); omit both for an indeterminate bar */
  value?: number;
  max?: number;
  /** how full the bar LOOKS, 0..1 (default value / max): the work of the rows is not equal, so a bar of row counts would stall on the heavy ones */
  fraction?: number;
  /** text alternative of the value ("12 of 29 rows") */
  valueText?: string;
}

/** A progress bar (role="progressbar"), determinate with `value` / `max`, otherwise indeterminate (a moving bar and no aria-valuenow). */
export function ProgressBar({ label, value, max, fraction, valueText }: Props) {
  const determinate = value !== undefined && max !== undefined;
  const width = determinate ? Math.round(100 * (fraction ?? (max > 0 ? value / max : 0))) : 0;
  return (
    <div
      className={`progress${determinate ? "" : " indeterminate"}`}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={determinate ? max : undefined}
      aria-valuenow={determinate ? value : undefined}
      aria-valuetext={valueText}
    >
      <span style={determinate ? { width: `${Math.max(0, Math.min(100, width))}%` } : undefined} />
    </div>
  );
}
