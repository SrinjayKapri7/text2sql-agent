"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { type ChartPlan, formatValue } from "@/lib/chart";

// Categorical colors in a fixed order (validated palette: blue, orange, aqua). Never cycled.
const SERIES_COLORS = ["#257de0", "#f47230", "#00b894"];
const AXIS = { fontSize: 12, fill: "#52525b" }; // zinc-600: recessive axis text
const GRID = "#e4e4e7"; // zinc-200

const human = (c: string) => c.replace(/_/g, " ");

type Plotted = Extract<ChartPlan, { kind: "line" | "bar" }>;

function ChartTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: { name?: string | number; value?: unknown; color?: string }[];
  label?: string | number;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-zinc-200 bg-white px-3 py-2 text-xs shadow-sm">
      <p className="mb-1 font-medium text-zinc-900">{String(label)}</p>
      {payload.map((p) => (
        <p
          key={String(p.name)}
          className="flex items-center gap-2 text-zinc-700"
        >
          <span
            className="inline-block h-2 w-2 rounded-full"
            style={{ background: p.color }}
          />
          {human(String(p.name))}:{" "}
          <span className="tabular-nums text-zinc-900">
            {formatValue(p.value)}
          </span>
        </p>
      ))}
    </div>
  );
}

// Legend text stays in text color; the colored dot carries the identity. Keeps series order.
const SeriesLegend = () => (
  <Legend
    itemSorter={null}
    iconType="circle"
    iconSize={8}
    wrapperStyle={{ fontSize: 12 }}
    formatter={(value) => (
      <span style={{ color: "#3f3f46" }}>{human(String(value))}</span>
    )}
  />
);

const compact = (v: number) =>
  Math.abs(v) >= 1000
    ? new Intl.NumberFormat("en-US", { notation: "compact" }).format(v)
    : String(v);

export function ResultChart({ plan }: { plan: Plotted }) {
  const many = plan.series.length > 1; // legend only for 2+ series
  const caption = `${plan.series.map(human).join(", ")} by ${human(plan.labelKey)}`;

  if (plan.kind === "line") {
    return (
      <figure className="w-full">
        <figcaption className="mb-1 text-xs text-zinc-500">
          {caption}
        </figcaption>
        <div className="h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={plan.data}
              margin={{ top: 8, right: 16, bottom: 4, left: 0 }}
            >
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis
                dataKey={plan.labelKey}
                tick={AXIS}
                tickLine={false}
                axisLine={{ stroke: GRID }}
                minTickGap={16}
              />
              <YAxis
                tick={AXIS}
                tickLine={false}
                axisLine={false}
                tickFormatter={compact}
                width={48}
              />
              <Tooltip
                content={<ChartTooltip />}
                cursor={{ stroke: "#a1a1aa", strokeDasharray: "3 3" }}
              />
              {many && <SeriesLegend />}
              {plan.series.map((s, i) => (
                <Line
                  key={s}
                  type="monotone"
                  dataKey={s}
                  stroke={SERIES_COLORS[i]}
                  strokeWidth={2}
                  dot={
                    plan.data.length <= 24
                      ? { r: 3, strokeWidth: 0, fill: SERIES_COLORS[i] }
                      : false
                  }
                  activeDot={{ r: 5, stroke: "#ffffff", strokeWidth: 2 }}
                  connectNulls
                  isAnimationActive={false}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </figure>
    );
  }

  // Bars are horizontal: long category names stay readable
  const height = Math.max(160, plan.data.length * (many ? 34 : 26) + 48);
  return (
    <figure className="w-full">
      <figcaption className="mb-1 text-xs text-zinc-500">{caption}</figcaption>
      <div className="w-full" style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={plan.data}
            layout="vertical"
            margin={{ top: 4, right: 24, bottom: 4, left: 0 }}
            barGap={2}
          >
            <CartesianGrid stroke={GRID} horizontal={false} />
            <XAxis
              type="number"
              tick={AXIS}
              tickLine={false}
              axisLine={false}
              tickFormatter={compact}
            />
            <YAxis
              type="category"
              dataKey={plan.labelKey}
              tick={AXIS}
              tickLine={false}
              axisLine={{ stroke: GRID }}
              width={120}
              interval={0}
              tickFormatter={(v: string) =>
                String(v).length > 18 ? String(v).slice(0, 17) + "…" : String(v)
              }
            />
            <Tooltip content={<ChartTooltip />} cursor={{ fill: "#f4f4f5" }} />
            {many && <SeriesLegend />}
            {plan.series.map((s, i) => (
              <Bar
                key={s}
                dataKey={s}
                fill={SERIES_COLORS[i]}
                radius={[0, 4, 4, 0]}
                maxBarSize={22}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}