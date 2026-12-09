import { ArrowUpDown, LayoutDashboard, Search } from "lucide-react";
import { useMemo, useState } from "react";

import { ChartFromSpec, extractChartEntries } from "@/components/charts/ChartFromSpec";
import { PublishChartModal } from "@/components/charts/PublishChartModal";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { AgentCrewTimeline, isAgentStageList } from "@/components/WorkspaceShell/AgentCrewTimeline";

interface StructuredOutputRendererProps {
  isAr: boolean;
  payload: Record<string, unknown>;
  mode?: "input" | "output";
  testId?: string;
  /** Dataset used to compute data for AI chart specs that carry no numbers */
  datasetId?: string | null;
  csrfToken?: string;
}

interface ScalarRow {
  field: string;
  value: string;
}

function formatCell(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "boolean") return val ? "Yes" : "No";
  if (typeof val === "number") return Number.isInteger(val) ? String(val) : val.toFixed(4).replace(/\.?0+$/, "");
  if (Array.isArray(val)) return val.map((v) => formatCell(v)).join(", ");
  if (typeof val === "object") {
    const entries = Object.entries(val as Record<string, unknown>);
    return entries.map(([k, v]) => `${k}: ${formatCell(v)}`).join(" · ");
  }
  return String(val);
}

function SubArrayTable({
  isAr,
  label,
  rows,
}: {
  isAr: boolean;
  label: string;
  rows: Array<Record<string, unknown>>;
}) {
  const [query, setQuery] = useState("");
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortAsc, setSortAsc] = useState(true);
  const [page, setPage] = useState(1);
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const pageSize = 8;

  const cols = useMemo(() => {
    const keys = new Set<string>();
    for (const r of rows) {
      if (r && typeof r === "object") {
        Object.keys(r).forEach((k) => keys.add(k));
      }
    }
    return Array.from(keys);
  }, [rows]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    let list = rows;
    if (q) {
      list = list.filter((r) =>
        cols.some((c) => formatCell(r[c]).toLowerCase().includes(q)),
      );
    }
    if (sortCol) {
      list = [...list].sort((a, b) => {
        const av = formatCell(a[sortCol]);
        const bv = formatCell(b[sortCol]);
        return sortAsc ? av.localeCompare(bv) : bv.localeCompare(av);
      });
    }
    return list;
  }, [rows, cols, query, sortCol, sortAsc]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const visible = filtered.slice((safePage - 1) * pageSize, safePage * pageSize);

  if (cols.length === 0) return null;

  return (
    <div className="space-y-1.5 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[11px] font-semibold text-[var(--color-foreground-heading)]">
          {label} ({filtered.length})
        </span>
        <div className="relative min-w-[160px]">
          <Search className="pointer-events-none absolute start-2 top-1.5 h-3 w-3 text-[var(--color-muted-foreground)]" />
          <input
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            placeholder={isAr ? "بحث..." : "Filter..."}
            className="w-full rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] py-0.5 ps-7 pe-2 text-[11px]"
          />
        </div>
      </div>

      <div className="max-h-56 overflow-auto rounded border border-[var(--color-border)]">
        <table className="w-full border-collapse text-start text-[11px]">
          <thead className="sticky top-0 z-10 bg-[var(--color-surface-muted)] text-[var(--color-foreground-heading)]">
            <tr>
              {cols.map((col) => (
                <th key={col} className="border-b border-[var(--color-border)] px-2 py-1 text-start font-semibold whitespace-nowrap">
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 hover:text-[var(--color-brand)]"
                    onClick={() => {
                      if (sortCol === col) setSortAsc((s) => !s);
                      else {
                        setSortCol(col);
                        setSortAsc(true);
                      }
                    }}
                  >
                    <span>{col.replace(/_/g, " ")}</span>
                    <ArrowUpDown className="h-2.5 w-2.5 opacity-60" />
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((row, idx) => (
              <tr
                key={idx}
                onClick={() => setSelectedIdx(selectedIdx === idx ? null : idx)}
                className={`cursor-pointer border-b border-[var(--color-border)]/60 ${
                  selectedIdx === idx ? "bg-[var(--color-brand-soft)]/30" : "hover:bg-[var(--color-surface-muted)]/40"
                }`}
              >
                {cols.map((col) => (
                  <td key={col} className="px-2 py-1 whitespace-nowrap">
                    {formatCell(row[col])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {totalPages > 1 && (
        <div className="flex items-center justify-between text-[10px] text-[var(--color-muted-foreground)]">
          <span>
            {isAr ? `صفحة ${safePage} من ${totalPages}` : `Page ${safePage} of ${totalPages}`}
          </span>
          <div className="flex gap-1">
            <Button type="button" size="sm" variant="ghost" disabled={safePage <= 1} onClick={() => setPage((p) => p - 1)}>
              {isAr ? "السابق" : "Prev"}
            </Button>
            <Button type="button" size="sm" variant="ghost" disabled={safePage >= totalPages} onClick={() => setPage((p) => p + 1)}>
              {isAr ? "التالي" : "Next"}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

export function StructuredOutputRenderer({
  isAr,
  payload,
  mode = "output",
  testId = "structured-output-renderer",
  datasetId,
  csrfToken = "",
}: StructuredOutputRendererProps) {
  const [publishEntry, setPublishEntry] = useState<{ title: string; spec: Record<string, unknown> } | null>(null);
  const [publishBanner, setPublishBanner] = useState<string | null>(null);
  const crewStages = isAgentStageList(payload?.agent_stages) ? payload.agent_stages : null;

  // Valid chart specs (AI recommended_charts, copilot chart_spec/native_chart, workflow charts)
  // are rendered as real charts and removed from the text/table rendering below.
  const { charts: chartEntries, rest: nonChartPayload } = useMemo(
    () => (mode === "output" ? extractChartEntries(payload || {}) : { charts: [], rest: payload || {} }),
    [payload, mode],
  );

  const { scalarRows, tableSections } = useMemo(() => {
    const scalars: ScalarRow[] = [];
    const tables: Array<{ label: string; rows: Array<Record<string, unknown>> }> = [];

    for (const [key, val] of Object.entries(nonChartPayload)) {
      if (key === "agent_stages" && isAgentStageList(val)) {
        continue; // rendered by AgentCrewTimeline
      }
      if (key === "agent_trace" && val && typeof val === "object") {
        const trace = val as Record<string, unknown>;
        if (Array.isArray(trace.executions) && trace.executions.length > 0) {
          tables.push({
            label: isAr ? "سجل تنفيذ الوكلاء" : "Agent Execution Activity",
            rows: trace.executions as Array<Record<string, unknown>>,
          });
        }
        continue;
      }
      if (Array.isArray(val) && val.length > 0 && typeof val[0] === "object" && val[0] !== null) {
        tables.push({
          label: key.replace(/_/g, " "),
          rows: val as Array<Record<string, unknown>>,
        });
      } else if (val && typeof val === "object" && !Array.isArray(val)) {
        const nested = Object.entries(val as Record<string, unknown>);
        const nestedArray = nested.find(
          ([, nv]) => Array.isArray(nv) && nv.length > 0 && typeof nv[0] === "object",
        );
        if (nestedArray) {
          tables.push({
            label: `${key.replace(/_/g, " ")} — ${nestedArray[0].replace(/_/g, " ")}`,
            rows: nestedArray[1] as Array<Record<string, unknown>>,
          });
        }
        for (const [nk, nv] of nested) {
          if (!Array.isArray(nv) || typeof nv[0] !== "object") {
            scalars.push({ field: `${key}.${nk}`.replace(/_/g, " "), value: formatCell(nv) });
          }
        }
      } else {
        scalars.push({ field: key.replace(/_/g, " "), value: formatCell(val) });
      }
    }
    return { scalarRows: scalars, tableSections: tables };
  }, [nonChartPayload, isAr]);

  if (scalarRows.length === 0 && tableSections.length === 0 && !crewStages && chartEntries.length === 0) {
    return (
      <p className="text-[11px] text-[var(--color-muted-foreground)]" data-testid={testId}>
        {isAr ? "لا توجد بيانات مهيكلة متاحة." : "No structured data available yet."}
      </p>
    );
  }

  return (
    <div data-testid={testId} className="space-y-2.5">
      {crewStages && <AgentCrewTimeline isAr={isAr} stages={crewStages} />}

      {chartEntries.length > 0 && (
        <div className="space-y-2" data-testid={`${testId}-charts`}>
          {publishBanner && (
            <div className="rounded-xl bg-[var(--color-positive-soft)] px-3 py-1.5 text-[11px] font-medium text-[var(--color-positive)]">
              {publishBanner}
            </div>
          )}
          <div className="grid gap-2.5 md:grid-cols-2">
            {chartEntries.map((entry, idx) => (
              <div key={`${entry.key}-${idx}`} className="space-y-1.5">
                <ChartFromSpec
                  raw={entry.raw}
                  isAr={isAr}
                  datasetId={datasetId}
                  testId={`${testId}-chart-${idx}`}
                  height={260}
                />
                {datasetId && (
                  <div className="flex justify-end">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      data-testid={`${testId}-publish-chart-${idx}`}
                      onClick={() =>
                        setPublishEntry({
                          title: entry.key || (isAr ? "رسم بياني" : "AI Chart"),
                          spec: (typeof entry.raw === "object" && entry.raw !== null
                            ? entry.raw
                            : { value: entry.raw }) as Record<string, unknown>,
                        })
                      }
                    >
                      <LayoutDashboard className="h-3.5 w-3.5" />
                      {isAr ? "اعتماد ونشر في لوحة" : "Approve & Publish"}
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>
          {datasetId && publishEntry && (
            <PublishChartModal
              open={!!publishEntry}
              onClose={() => setPublishEntry(null)}
              datasetId={datasetId}
              csrfToken={csrfToken}
              isAr={isAr}
              chartTitle={publishEntry.title}
              chartSpec={publishEntry.spec}
              source="ai_generated"
              onPublished={(res) => {
                setPublishBanner(
                  isAr
                    ? `تم نشر الرسم في لوحة «${res.dashboard.title}»`
                    : `Published chart to "${res.dashboard.title}"`,
                );
              }}
            />
          )}
        </div>
      )}

      {scalarRows.length > 0 && (
        <div className="max-h-48 overflow-auto rounded border border-[var(--color-border)] bg-[var(--color-surface)]">
          <table className="w-full border-collapse text-start text-[11px]">
            <thead className="sticky top-0 z-10 bg-[var(--color-surface-muted)] text-[var(--color-foreground-heading)]">
              <tr>
                <th className="border-b border-[var(--color-border)] px-2.5 py-1 text-start font-semibold">
                  {isAr ? (mode === "input" ? "المُدخل" : "المؤشر / الحقل") : mode === "input" ? "Input Parameter" : "Field / Metric"}
                </th>
                <th className="border-b border-[var(--color-border)] px-2.5 py-1 text-start font-semibold">
                  {isAr ? "القيمة" : "Value"}
                </th>
              </tr>
            </thead>
            <tbody>
              {scalarRows.map((row, idx) => (
                <tr key={idx} className="border-b border-[var(--color-border)]/60 hover:bg-[var(--color-surface-muted)]/30">
                  <td className="px-2.5 py-1 font-medium text-[var(--color-foreground)] whitespace-nowrap">
                    {row.field}
                  </td>
                  <td className="px-2.5 py-1 text-[var(--color-muted-foreground)]">
                    <Badge tone="neutral">{row.value}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tableSections.map((sec, idx) => (
        <SubArrayTable key={idx} isAr={isAr} label={sec.label} rows={sec.rows} />
      ))}
    </div>
  );
}
