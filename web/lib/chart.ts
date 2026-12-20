// Decides HOW to show a query result: one big number, a line chart, a bar chart, or table only.
// Pure function (no React) so it is easy to test.

export type ChartPlan =
  | { kind: "stat"; label: string; value: number }
  | { kind: "line" | "bar"; labelKey: string; series: string[]; data: Record<string, unknown>[] }
  | { kind: "none" };

const TIME_NAME = /(^|_)(date|day|week|month|quarter|year|period|time)(_|$)/i;   // whole words: order_date, month
const ORDINAL_NAME = /(^|_)(score|rating|stars?|rank|level|hour|weekday)(_|$)/i;   // small scales read as categories
const ISO_DATE = /^\d{4}(-\d{2}){0,2}([T ].*)?$/;
const MAX_BARS = 30;       // more categories than this → table only
const MAX_SERIES = 3;      // more colors than this get hard to tell apart
const SAME_SCALE = 20;     // one axis only: series must be within 20× of the first one

const isNum = (v: unknown) => typeof v === "number" && Number.isFinite(v);

export function planChart(columns: string[], rows: unknown[][]): ChartPlan {
  if (rows.length === 0 || columns.length === 0) return { kind: "none" };

  // A numeric column = every non-null value is a number (and at least one value exists)
  const numeric = columns.map((_, j) => {
    const vals = rows.map((r) => r[j]).filter((v) => v !== null && v !== undefined);
    return vals.length > 0 && vals.every(isNum);
  });

  // 1 row × 1 number → one big number
  if (rows.length === 1 && columns.length === 1 && numeric[0]) {
    return { kind: "stat", label: columns[0], value: rows[0][0] as number };
  }

  // Label column: first non-numeric column, or a numeric "year"/"month" column
  let labelIdx = numeric.findIndex((n) => !n);
  if (labelIdx === -1 && columns.length > 1 && (TIME_NAME.test(columns[0]) || ORDINAL_NAME.test(columns[0]))) {
    labelIdx = 0;
  }
  if (labelIdx === -1) return { kind: "none" };

  const valueIdx = columns.map((_, j) => j).filter((j) => j !== labelIdx && numeric[j]);
  if (valueIdx.length === 0 || rows.length < 2) return { kind: "none" };

  // One axis rule: drop series on a very different scale (never a second y-axis)
  const maxAbs = (j: number) => Math.max(...rows.map((r) => Math.abs((r[j] as number) ?? 0)));
  const base = maxAbs(valueIdx[0]) || 1;
  const series = valueIdx
    .filter((j) => {
      const m = maxAbs(j);
      return m <= base * SAME_SCALE && m * SAME_SCALE >= base;
    })
    .slice(0, MAX_SERIES)
    .map((j) => columns[j]);

  const labelKey = columns[labelIdx];
  const labels = rows.map((r) => r[labelIdx]);
  const isTime =
    TIME_NAME.test(labelKey) || labels.every((v) => typeof v === "string" && ISO_DATE.test(v));

  let data = rows.map((r) => Object.fromEntries(columns.map((c, j) => [c, r[j]])));
  if (isTime) {
    // Sort only real dates / numbers; names like "Monday" keep the SQL's own order
    const sortable = labels.every((v) => isNum(v) || (typeof v === "string" && ISO_DATE.test(v)));
    if (sortable) {
      data = [...data].sort((a, b) =>
        String(a[labelKey]).localeCompare(String(b[labelKey]), "en", { numeric: true }),
      );
    }
    return { kind: "line", labelKey, series, data };
  }
  if (rows.length > MAX_BARS) return { kind: "none" };
  return { kind: "bar", labelKey, series, data };
}

export function formatValue(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    return Number.isInteger(v)
      ? v.toLocaleString("en-US")
      : v.toLocaleString("en-US", { maximumFractionDigits: 2 });
  }
  return String(v);
}