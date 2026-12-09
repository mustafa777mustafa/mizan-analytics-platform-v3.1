/**
 * Lightweight, validated URL query-parameter synchronization without React Router.
 * Only non-sensitive navigation identifiers (tab, UUIDs, stage 1..12) are persisted.
 */

export type ValidatedNavTab =
  | "home"
  | "projects"
  | "workflow"
  | "dashboards"
  | "reports"
  | "audit"
  | "admin";

const VALID_TABS = new Set<ValidatedNavTab>([
  "home",
  "projects",
  "workflow",
  "dashboards",
  "reports",
  "audit",
  "admin",
]);

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface WorkspaceUrlState {
  tab?: ValidatedNavTab;
  ws?: string;
  project?: string;
  dataset?: string;
  stage?: number;
}

export function readWorkspaceUrlState(): WorkspaceUrlState {
  if (typeof window === "undefined") return {};
  const params = new URLSearchParams(window.location.search);
  const out: WorkspaceUrlState = {};

  const tab = params.get("tab") as ValidatedNavTab | null;
  if (tab && VALID_TABS.has(tab)) {
    out.tab = tab;
  }

  const ws = params.get("ws");
  if (ws && UUID_RE.test(ws)) {
    out.ws = ws;
  }

  const project = params.get("project");
  if (project && UUID_RE.test(project)) {
    out.project = project;
  }

  const dataset = params.get("dataset");
  if (dataset && UUID_RE.test(dataset)) {
    out.dataset = dataset;
  }

  const stageRaw = params.get("stage");
  if (stageRaw) {
    const parsed = Number.parseInt(stageRaw, 10);
    if (Number.isInteger(parsed) && parsed >= 1 && parsed <= 12) {
      out.stage = parsed;
    }
  }

  return out;
}

export function writeWorkspaceUrlState(next: WorkspaceUrlState, replace = false): void {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams();

  if (next.tab && VALID_TABS.has(next.tab)) {
    params.set("tab", next.tab);
  }
  if (next.ws && UUID_RE.test(next.ws)) {
    params.set("ws", next.ws);
  }
  if (next.project && UUID_RE.test(next.project)) {
    params.set("project", next.project);
  }
  if (next.dataset && UUID_RE.test(next.dataset)) {
    params.set("dataset", next.dataset);
  }
  if (next.stage && Number.isInteger(next.stage) && next.stage >= 1 && next.stage <= 12) {
    params.set("stage", String(next.stage));
  }

  const qs = params.toString();
  const targetUrl = `${window.location.pathname}${qs ? `?${qs}` : ""}${window.location.hash}`;
  if (targetUrl === `${window.location.pathname}${window.location.search}${window.location.hash}`) {
    return;
  }
  if (replace) {
    window.history.replaceState(null, "", targetUrl);
  } else {
    window.history.pushState(null, "", targetUrl);
  }
}
