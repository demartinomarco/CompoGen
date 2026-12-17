/**
 * Date/time formatting shared by tables, labels and dialogs: `dd.mm.yyyy`
 * plus 24-hour time. The locale's `toLocaleString` sprinkles am/pm, slashes
 * and seconds into strings nobody scans; one locale-independent formatter
 * keeps every surface on the same spine. Pure functions, unit-testable.
 */
const pad = (n: number) => String(n).padStart(2, "0");

function valid(iso: string): Date | null {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** `dd.mm.yyyy HH:mm` (24-hour), optionally with seconds; falls back to the raw string. */
export function formatDateTime(
  iso: string | null | undefined,
  withSeconds = false,
): string {
  if (!iso) return "–";
  const d = valid(iso);
  if (!d) return iso;
  const date = `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`;
  const time = withSeconds
    ? `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
    : `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return `${date} ${time}`;
}

/** `HH:mm` (24-hour), optionally with seconds; falls back to the raw string. */
export function formatTime(
  iso: string | null | undefined,
  withSeconds = false,
): string {
  if (!iso) return "–";
  const d = valid(iso);
  if (!d) return iso;
  return withSeconds
    ? `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
    : `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
