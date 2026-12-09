import {
  AlertCircle,
  CheckCircle2,
  Database,
  FolderPlus,
  GitBranch,
  Globe,
  Link2,
  Play,
  Plus,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/services/authClient";
import type { DatasetSummaryItem } from "@/services/datasetClient";
import {
  type ConnectorType,
  createFolder,
  createSource,
  type DataFolderItem,
  type DataSourceItem,
  type DatasetIntegratePreviewResult,
  deleteFolder,
  deleteSource,
  discoverProjectRelationships,
  executeDatasetIntegration,
  getProjectLineage,
  importSourceToDataset,
  type LineageEdgeItem,
  listFolders,
  listSources,
  previewDatasetIntegration,
  previewSourceData,
  type RelationshipCandidateItem,
  type SourceCategory,
  type SourcePreviewResult,
  testSourceConnection,
  updateSource,
} from "@/services/sourcesClient";

interface DataSourcesCenterPanelProps {
  projectId: string;
  datasets: DatasetSummaryItem[];
  csrfToken: string;
  canMutate: boolean;
  onDatasetCreated: () => Promise<void>;
  onAuthFailure: (err: unknown) => void;
}

export function DataSourcesCenterPanel({
  projectId,
  datasets,
  csrfToken,
  canMutate,
  onDatasetCreated,
  onAuthFailure,
}: DataSourcesCenterPanelProps) {
  const { i18n } = useTranslation();
  const isAr = i18n.language === "ar";

  const [folders, setFolders] = useState<DataFolderItem[]>([]);
  const [sources, setSources] = useState<DataSourceItem[]>([]);
  const [lineageEdges, setLineageEdges] = useState<LineageEdgeItem[]>([]);
  const [relationships, setRelationships] = useState<RelationshipCandidateItem[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [newFolderName, setNewFolderName] = useState("");
  const [showAddSource, setShowAddSource] = useState(false);
  const [newSourceName, setNewSourceName] = useState("");
  const [newSourceCategory, setNewSourceCategory] = useState<SourceCategory>("api");
  const [newSourceType, setNewSourceType] = useState<ConnectorType>("rest_api");
  const [newSourcePurpose, setNewSourcePurpose] = useState("");

  // Connector configuration state
  const [configuringId, setConfiguringId] = useState<string | null>(null);
  const [cfgUrl, setCfgUrl] = useState("");
  const [cfgMethod, setCfgMethod] = useState<"GET" | "POST">("GET");
  const [cfgAuthType, setCfgAuthType] = useState<"none" | "api_key" | "bearer" | "oauth2">("none");
  const [cfgSecret, setCfgSecret] = useState("");
  const [cfgHost, setCfgHost] = useState("");
  const [cfgPort, setCfgPort] = useState("5432");
  const [cfgDb, setCfgDb] = useState("");
  const [cfgUser, setCfgUser] = useState("");
  const [cfgPassword, setCfgPassword] = useState("");
  const [cfgTable, setCfgTable] = useState("");
  const [previewResult, setPreviewResult] = useState<SourcePreviewResult | null>(null);
  const [discoveredTables, setDiscoveredTables] = useState<string[]>([]);
  const [integratePreview, setIntegratePreview] = useState<DatasetIntegratePreviewResult | null>(null);

  const formatErr = (err: unknown) => {
    if (err instanceof ApiError) return err.message;
    if (err instanceof Error) return err.message;
    return isAr ? "حدث خطأ غير متوقع." : "Unexpected error occurred.";
  };

  const loadAll = useCallback(async () => {
    if (!projectId) return;
    try {
      const [f, s, l] = await Promise.all([
        listFolders(projectId),
        listSources(projectId),
        getProjectLineage(projectId),
      ]);
      setFolders(f);
      setSources(s);
      setLineageEdges(l.edges);
    } catch (err) {
      onAuthFailure(err);
    }
  }, [projectId, onAuthFailure]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreateFolder = async () => {
    if (!newFolderName.trim()) return;
    setErrorMsg(null);
    try {
      await createFolder(projectId, newFolderName.trim(), csrfToken);
      setNewFolderName("");
      await loadAll();
    } catch (err) {
      setErrorMsg(formatErr(err));
    }
  };

  const handleCreateSource = async () => {
    if (!newSourceName.trim()) return;
    setErrorMsg(null);
    try {
      await createSource(
        projectId,
        {
          name: newSourceName.trim(),
          category: newSourceCategory,
          connector_type: newSourceType,
          purpose: newSourcePurpose.trim() || undefined,
        },
        csrfToken,
      );
      setNewSourceName("");
      setNewSourcePurpose("");
      setShowAddSource(false);
      await loadAll();
    } catch (err) {
      setErrorMsg(formatErr(err));
    }
  };

  const openConfigure = (src: DataSourceItem) => {
    setConfiguringId(src.id);
    setPreviewResult(null);
    setDiscoveredTables([]);
    const c = src.config_json || {};
    setCfgUrl(typeof c.url === "string" ? c.url : "");
    setCfgMethod(c.method === "POST" ? "POST" : "GET");
    setCfgAuthType(
      c.auth_type === "api_key" || c.auth_type === "bearer" || c.auth_type === "oauth2"
        ? c.auth_type
        : "none",
    );
    setCfgSecret("");
    setCfgHost(typeof c.host === "string" ? c.host : "");
    setCfgPort(c.port ? String(c.port) : "5432");
    setCfgDb(typeof c.database === "string" ? c.database : "");
    setCfgUser(typeof c.username === "string" ? c.username : "");
    setCfgPassword("");
  };

  const handleSaveConfig = async (src: DataSourceItem) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const config_json: Record<string, unknown> =
        src.category === "api"
          ? { url: cfgUrl.trim(), method: cfgMethod, auth_type: cfgAuthType }
          : {
              host: cfgHost.trim(),
              port: Number(cfgPort) || 5432,
              database: cfgDb.trim(),
              username: cfgUser.trim(),
            };
      const secrets: Record<string, string> | undefined =
        src.category === "api" && cfgSecret
          ? cfgAuthType === "api_key"
            ? { api_key: cfgSecret }
            : { bearer_token: cfgSecret }
          : src.category === "database" && cfgPassword
            ? { password: cfgPassword }
            : undefined;
      await updateSource(src.id, { config_json, secrets }, csrfToken);
      setStatusMsg(isAr ? `تم حفظ إعدادات ${src.name}.` : `Saved configuration for ${src.name}.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(formatErr(err));
    }
  };

  const handleTest = async (src: DataSourceItem) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await testSourceConnection(src.id, csrfToken);
      setDiscoveredTables(res.discovered_items);
      if (res.ok) {
        setStatusMsg(res.message);
      } else {
        setErrorMsg(res.message);
      }
      await loadAll();
    } catch (err) {
      setErrorMsg(formatErr(err));
    }
  };

  const handlePreview = async (src: DataSourceItem) => {
    setErrorMsg(null);
    try {
      const res = await previewSourceData(
        src.id,
        { table_name: cfgTable || undefined, limit: 15 },
        csrfToken,
      );
      setPreviewResult(res);
    } catch (err) {
      setErrorMsg(formatErr(err));
    }
  };

  const handleImport = async (src: DataSourceItem) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const ds = await importSourceToDataset(
        src.id,
        {
          dataset_name: cfgTable ? `${src.name} - ${cfgTable}` : src.name,
          table_name: cfgTable || undefined,
        },
        csrfToken,
      );
      setStatusMsg(
        isAr
          ? `تم استيراد "${ds.name}" إلى مجموعات البيانات بنجاح.`
          : `Imported "${ds.name}" into project datasets.`,
      );
      await loadAll();
      await onDatasetCreated();
    } catch (err) {
      setErrorMsg(formatErr(err));
    }
  };

  const statusTone = (status: DataSourceItem["status"]) => {
    if (status === "connected") return "positive";
    if (status === "error") return "danger";
    return "neutral";
  };

  return (
    <div
      data-testid="data-sources-center"
      className="space-y-4 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)] pb-3">
        <div className="flex items-center gap-2">
          <Database className="h-4 w-4 text-[var(--color-brand)]" />
          <h3 className="text-sm font-semibold">
            {isAr ? "مركز البيانات والمصادر الموحد" : "Unified Data & Sources Center"}
          </h3>
        </div>
        {canMutate && (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              data-testid="discover-relationships-btn"
              onClick={async () => {
                setErrorMsg(null);
                try {
                  const found = await discoverProjectRelationships(projectId, csrfToken);
                  setRelationships(found);
                  setStatusMsg(
                    isAr
                      ? `تم اكتشاف ${found.length} علاقة محتملة بين الجداول.`
                      : `Discovered ${found.length} candidate relationship(s).`,
                  );
                } catch (err) {
                  setErrorMsg(formatErr(err));
                }
              }}
            >
              <Link2 className="h-3.5 w-3.5" />
              {isAr ? "اكتشاف العلاقات" : "Discover Relationships"}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="primary"
              data-testid="add-source-btn"
              onClick={() => setShowAddSource((p) => !p)}
            >
              <Plus className="h-3.5 w-3.5" />
              {isAr ? "إضافة مصدر بيانات" : "Add Data Source"}
            </Button>
          </div>
        )}
      </div>

      {errorMsg && (
        <div className="flex items-center gap-2 rounded border border-[var(--color-danger)]/40 bg-[var(--color-danger-soft)] px-3 py-2 text-xs text-[var(--color-danger)]">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}
      {statusMsg && (
        <div className="flex items-center gap-2 rounded border border-[var(--color-positive)]/40 bg-[var(--color-surface-muted)] px-3 py-2 text-xs">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--color-brand)]" />
          <span>{statusMsg}</span>
        </div>
      )}

      {/* Folders Bar */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="font-medium text-[var(--color-muted-foreground)]">
          {isAr ? "المجلدات:" : "Folders:"}
        </span>
        {folders.map((f) => (
          <Badge key={f.id} tone="neutral">
            {f.name}
            {canMutate && (
              <button
                type="button"
                className="ms-1.5 opacity-70 hover:opacity-100"
                onClick={() => void deleteFolder(f.id, csrfToken).then(loadAll)}
                aria-label={`Delete ${f.name}`}
              >
                ×
              </button>
            )}
          </Badge>
        ))}
        {canMutate && (
          <div className="flex items-center gap-1">
            <input
              type="text"
              value={newFolderName}
              onChange={(e) => setNewFolderName(e.target.value)}
              placeholder={isAr ? "مجلد جديد..." : "New folder..."}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
            />
            <Button type="button" size="sm" variant="ghost" onClick={() => void handleCreateFolder()}>
              <FolderPlus className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>

      {/* Add Source Form */}
      {showAddSource && canMutate && (
        <div className="grid grid-cols-1 gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 p-3 text-xs sm:grid-cols-4">
          <input
            type="text"
            value={newSourceName}
            onChange={(e) => setNewSourceName(e.target.value)}
            placeholder={isAr ? "اسم المصدر (مثل ERP API)" : "Source name (e.g. ERP API)"}
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5"
          />
          <select
            value={newSourceCategory}
            onChange={(e) => {
              const cat = e.target.value as SourceCategory;
              setNewSourceCategory(cat);
              if (cat === "api") setNewSourceType("rest_api");
              else if (cat === "database") setNewSourceType("postgresql");
              else if (cat === "cloud") setNewSourceType("s3");
              else setNewSourceType("xlsx");
            }}
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5"
          >
            <option value="file">{isAr ? "ملف" : "File"}</option>
            <option value="api">{isAr ? "واجهة API" : "REST API"}</option>
            <option value="database">{isAr ? "قاعدة بيانات" : "Database"}</option>
            <option value="cloud">{isAr ? "تخزين سحابي" : "Cloud"}</option>
          </select>
          <select
            value={newSourceType}
            onChange={(e) => setNewSourceType(e.target.value as ConnectorType)}
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5"
          >
            <option value="xlsx">XLSX</option>
            <option value="csv">CSV</option>
            <option value="json">JSON</option>
            <option value="parquet">Parquet</option>
            <option value="rest_api">REST API</option>
            <option value="postgresql">PostgreSQL</option>
            <option value="mysql">MySQL</option>
            <option value="sqlite">SQLite</option>
          </select>
          <div className="flex gap-1">
            <input
              type="text"
              value={newSourcePurpose}
              onChange={(e) => setNewSourcePurpose(e.target.value)}
              placeholder={isAr ? "الغرض" : "Purpose"}
              className="w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5"
            />
            <Button type="button" size="sm" onClick={() => void handleCreateSource()}>
              {isAr ? "إضافة" : "Add"}
            </Button>
          </div>
        </div>
      )}

      {/* Sources List */}
      {sources.length === 0 ? (
        <p className="text-xs text-[var(--color-muted-foreground)]">
          {isAr
            ? "لا توجد مصادر مسجلة لهذا المشروع بعد. يمكنك إضافة مصدر ملف أو API أو قاعدة بيانات."
            : "No sources registered for this project yet. Add a file, REST API, or database source."}
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
          {sources.map((src) => (
            <div
              key={src.id}
              data-testid={`source-card-${src.name}`}
              className="space-y-2 rounded-[var(--radius-control)] border border-[var(--color-border)] p-3 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-semibold">
                  {src.category === "api" ? (
                    <Globe className="h-3.5 w-3.5 text-[var(--color-brand)]" />
                  ) : (
                    <Database className="h-3.5 w-3.5 text-[var(--color-brand)]" />
                  )}
                  <span>{src.name}</span>
                  <Badge tone="neutral">{src.connector_type.toUpperCase()}</Badge>
                </div>
                <Badge tone={statusTone(src.status)}>
                  {src.status === "not_configured" ? "Not Configured" : src.status}
                </Badge>
              </div>
              {src.purpose && (
                <p className="text-[var(--color-muted-foreground)]">{src.purpose}</p>
              )}
              {src.last_error && (
                <p className="text-[11px] text-[var(--color-danger)]">{src.last_error}</p>
              )}
              <div className="flex flex-wrap gap-1.5">
                {canMutate && src.category !== "file" && (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    onClick={() => openConfigure(src)}
                  >
                    {isAr ? "إعداد الاتصال" : "Configure"}
                  </Button>
                )}
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => void handleTest(src)}
                >
                  <Play className="h-3 w-3" />
                  {isAr ? "اختبار" : "Test"}
                </Button>
                {canMutate && (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => void deleteSource(src.id, csrfToken).then(loadAll)}
                  >
                    <Trash2 className="h-3 w-3" />
                  </Button>
                )}
              </div>

              {configuringId === src.id && (
                <div className="space-y-2 border-t border-[var(--color-border)] pt-2">
                  {src.category === "api" ? (
                    <>
                      <input
                        type="url"
                        value={cfgUrl}
                        onChange={(e) => setCfgUrl(e.target.value)}
                        placeholder="https://erp.example.com/api/v1/sales"
                        className="w-full rounded border border-[var(--color-border)] px-2 py-1"
                      />
                      <div className="flex gap-2">
                        <select
                          value={cfgMethod}
                          onChange={(e) => setCfgMethod(e.target.value as "GET" | "POST")}
                          className="rounded border border-[var(--color-border)] px-2 py-1"
                        >
                          <option value="GET">GET</option>
                          <option value="POST">POST</option>
                        </select>
                        <select
                          value={cfgAuthType}
                          onChange={(e) =>
                            setCfgAuthType(
                              e.target.value as "none" | "api_key" | "bearer" | "oauth2",
                            )
                          }
                          className="rounded border border-[var(--color-border)] px-2 py-1"
                        >
                          <option value="none">No Auth</option>
                          <option value="api_key">API Key</option>
                          <option value="bearer">Bearer Token</option>
                          <option value="oauth2">OAuth2</option>
                        </select>
                        <input
                          type="password"
                          value={cfgSecret}
                          onChange={(e) => setCfgSecret(e.target.value)}
                          placeholder={isAr ? "المفتاح السري / التوكن" : "API Key / Token"}
                          className="w-full rounded border border-[var(--color-border)] px-2 py-1"
                        />
                      </div>
                    </>
                  ) : (
                    <div className="grid grid-cols-2 gap-1.5">
                      <input
                        type="text"
                        value={cfgHost}
                        onChange={(e) => setCfgHost(e.target.value)}
                        placeholder="Host"
                        className="rounded border border-[var(--color-border)] px-2 py-1"
                      />
                      <input
                        type="text"
                        value={cfgPort}
                        onChange={(e) => setCfgPort(e.target.value)}
                        placeholder="Port"
                        className="rounded border border-[var(--color-border)] px-2 py-1"
                      />
                      <input
                        type="text"
                        value={cfgDb}
                        onChange={(e) => setCfgDb(e.target.value)}
                        placeholder="Database / SQLite Path"
                        className="rounded border border-[var(--color-border)] px-2 py-1"
                      />
                      <input
                        type="text"
                        value={cfgUser}
                        onChange={(e) => setCfgUser(e.target.value)}
                        placeholder="Read-only User"
                        className="rounded border border-[var(--color-border)] px-2 py-1"
                      />
                      <input
                        type="password"
                        value={cfgPassword}
                        onChange={(e) => setCfgPassword(e.target.value)}
                        placeholder="Password"
                        className="col-span-2 rounded border border-[var(--color-border)] px-2 py-1"
                      />
                      <input
                        type="text"
                        value={cfgTable}
                        onChange={(e) => setCfgTable(e.target.value)}
                        placeholder={
                          discoveredTables.length > 0
                            ? `Table (e.g. ${discoveredTables[0]})`
                            : "Table name for preview/import"
                        }
                        className="col-span-2 rounded border border-[var(--color-border)] px-2 py-1"
                      />
                    </div>
                  )}
                  <div className="flex flex-wrap gap-1.5">
                    <Button type="button" size="sm" onClick={() => void handleSaveConfig(src)}>
                      {isAr ? "حفظ" : "Save"}
                    </Button>
                    <Button type="button" size="sm" variant="secondary" onClick={() => void handlePreview(src)}>
                      {isAr ? "معاينة" : "Preview"}
                    </Button>
                    <Button type="button" size="sm" variant="secondary" onClick={() => void handleImport(src)}>
                      {isAr ? "استيراد للمشروع" : "Import Dataset"}
                    </Button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {previewResult && (
        <div className="space-y-1 rounded border border-[var(--color-border)] p-2 text-xs">
          <div className="font-semibold">
            {isAr ? `معاينة (${previewResult.row_count} صف)` : `Preview (${previewResult.row_count} rows)`}
          </div>
          <div className="max-h-40 overflow-auto">
            <table className="w-full border-collapse text-start">
              <thead>
                <tr>
                  {previewResult.columns.slice(0, 8).map((c) => (
                    <th key={c} className="border-b px-2 py-1">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {previewResult.rows.slice(0, 10).map((r, i) => (
                  <tr key={i}>
                    {previewResult.columns.slice(0, 8).map((c) => (
                      <td key={c} className="border-b px-2 py-1">{String(r[c] ?? "")}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Discovered Relationships & Integration */}
      {relationships.length > 0 && (
        <div className="space-y-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)]/30 p-3 text-xs">
          <div className="font-semibold">
            {isAr ? "العلاقات المكتشفة والدمج الآمن" : "Discovered Relationships & Safe Integration"}
          </div>
          {relationships.map((rel, idx) => (
            <div key={idx} className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2">
              <div>
                <strong>{rel.left_dataset_name}</strong>.{rel.left_column} ↔{" "}
                <strong>{rel.right_dataset_name}</strong>.{rel.right_column}{" "}
                <Badge tone="neutral">{rel.cardinality_estimate}</Badge>
                {rel.warnings.length > 0 && (
                  <div className="text-[11px] text-[var(--color-warning)]">
                    {rel.warnings.join(" ")}
                  </div>
                )}
              </div>
              {canMutate && datasets.length >= 2 && (
                <div className="flex gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    onClick={async () => {
                      const prev = await previewDatasetIntegration(
                        projectId,
                        {
                          left_dataset_id: rel.left_dataset_id,
                          right_dataset_id: rel.right_dataset_id,
                          left_key: rel.left_column,
                          right_key: rel.right_column,
                          join_type: "left",
                          output_dataset_name: `${rel.left_dataset_name}_x_${rel.right_dataset_name}`,
                        },
                        csrfToken,
                      );
                      setIntegratePreview(prev);
                    }}
                  >
                    {isAr ? "معاينة الدمج" : "Preview Join"}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    onClick={async () => {
                      const created = await executeDatasetIntegration(
                        projectId,
                        {
                          left_dataset_id: rel.left_dataset_id,
                          right_dataset_id: rel.right_dataset_id,
                          left_key: rel.left_column,
                          right_key: rel.right_column,
                          join_type: "left",
                          output_dataset_name: `${rel.left_dataset_name}_x_${rel.right_dataset_name}`,
                        },
                        csrfToken,
                      );
                      setStatusMsg(`Created integrated dataset "${created.name}".`);
                      await loadAll();
                      await onDatasetCreated();
                    }}
                  >
                    {isAr ? "تنفيذ الدمج" : "Create Integrated Dataset"}
                  </Button>
                </div>
              )}
            </div>
          ))}
          {integratePreview && (
            <div className="text-[11px]">
              Output rows: {integratePreview.output_rows} (ratio {integratePreview.row_multiplication_ratio}x)
            </div>
          )}
        </div>
      )}

      {/* Data Lineage Visualization */}
      <div data-testid="project-lineage-panel" className="space-y-2 border-t border-[var(--color-border)] pt-3 text-xs">
        <div className="flex items-center gap-1.5 font-semibold">
          <GitBranch className="h-3.5 w-3.5 text-[var(--color-brand)]" />
          <span>{isAr ? "سلسلة تتبع البيانات (Data Lineage)" : "Data Lineage Graph"}</span>
        </div>
        {lineageEdges.length === 0 ? (
          <p className="text-[var(--color-muted-foreground)]">
            {isAr
              ? "سيتم عرض مسار تتبع البيانات هنا تلقائياً عند استيراد المصادر أو تشغيل مراحل سير العمل."
              : "Lineage edges will appear here automatically as sources are ingested and workflow stages execute."}
          </p>
        ) : (
          <ul className="space-y-1">
            {lineageEdges.slice(-15).map((edge) => (
              <li
                key={edge.id}
                className="flex flex-wrap items-center gap-1.5 rounded border border-[var(--color-border)]/70 bg-[var(--color-surface-muted)]/30 px-2 py-1"
              >
                <Badge tone="neutral">{edge.source_node_type}</Badge>
                <span className="font-medium">{edge.source_label}</span>
                <span>→</span>
                <Badge tone="positive">{edge.relationship}</Badge>
                <span>→</span>
                <Badge tone="neutral">{edge.target_node_type}</Badge>
                <span className="font-medium">{edge.target_label}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
