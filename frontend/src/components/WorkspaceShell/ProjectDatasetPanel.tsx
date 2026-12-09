import {
  Activity,
  AlertCircle,
  Archive,
  ArrowLeft,
  BarChart3,
  CheckCircle2,
  Database,
  Download,
  FileSpreadsheet,
  FileText,
  FolderKanban,
  GitBranch,
  History,
  LayoutDashboard,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { DataSourcesCenterPanel } from "@/components/WorkspaceShell/DataSourcesCenterPanel";
import { DatasetUploadWizard } from "@/components/WorkspaceShell/DatasetUploadWizard";
import { DatasetWorkbenchPanel } from "@/components/WorkspaceShell/DatasetWorkbenchPanel";
import { KpiManagerPanel } from "@/components/WorkspaceShell/KpiManagerPanel";
import { WorkflowPipelinePanel } from "@/components/WorkspaceShell/WorkflowPipelinePanel";
import { fetchLatestWorkflowRecovery } from "@/services/workflowClient";
import { getProjectLineage, type LineageEdgeItem } from "@/services/sourcesClient";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { readWorkspaceUrlState, writeWorkspaceUrlState } from "@/lib/urlState";
import { ApiError } from "@/services/authClient";
import {
  activateDatasetVersion,
  archiveDataset,
  completeDatasetUpload,
  computeFileSha256Hex,
  createProject,
  deleteDatasetPermanently,
  deleteDatasetVersion,
  deleteProjectPermanently,
  type DatasetDetailItem,
  type DatasetProfileResponse,
  type DatasetSummaryItem,
  getDatasetDetail,
  getDatasetProfile,
  inferUploadFileDescriptor,
  initDatasetUpload,
  listDatasets,
  listProjects,
  profileDataset,
  type ProjectItem,
  requestDatasetDownloadUrl,
  resolveStorageUrl,
  updateProject,
  uploadFileToPresignedUrl,
} from "@/services/datasetClient";
import { bootstrapSalesAnalyticsProject } from "@/services/sourcesClient";

interface ProjectDatasetPanelProps {
  workspaceId: string;
  workspaceName: string;
  workspaceRole: string | null;
  csrfToken: string;
  onAuthFailure: (err: unknown) => void;
  onAuditRefresh: () => Promise<void>;
  requestedSection?:
    | "overview"
    | "datasets"
    | "workflow"
    | "results"
    | "kpis"
    | "dashboards"
    | "reports"
    | "audit";
}

function formatByteSize(bytes: number | null): string {
  if (bytes === null || bytes < 0) return "-";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function statusTone(status: string): "positive" | "warning" | "danger" | "neutral" {
  if (status === "ready") return "positive";
  if (status === "profiling" || status === "registered") return "warning";
  if (status === "failed" || status === "archived") return "danger";
  return "neutral";
}

export function ProjectDatasetPanel({
  workspaceId,
  workspaceName,
  workspaceRole,
  csrfToken,
  onAuthFailure,
  onAuditRefresh,
  requestedSection,
}: ProjectDatasetPanelProps) {
  const { t, i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";

  type ProjectSection =
    | "overview"
    | "datasets"
    | "workflow"
    | "results"
    | "kpis"
    | "dashboards"
    | "reports"
    | "audit";

  const [projectSearch, setProjectSearch] = useState("");
  const [projectStatusFilter, setProjectStatusFilter] = useState<"all" | "active" | "archived">("all");
  const [projectSortBy, setProjectSortBy] = useState<"updated" | "name" | "datasets">("updated");
  const [editingProjectId, setEditingProjectId] = useState<string | null>(null);
  const [showUploadWizard, setShowUploadWizard] = useState(false);
  const [switchingVersionNum, setSwitchingVersionNum] = useState<number | null>(null);
  const [compareVersionA, setCompareVersionA] = useState<number | "">("");
  const [compareVersionB, setCompareVersionB] = useState<number | "">("");
  const [editProjectName, setEditProjectName] = useState("");
  const [editProjectDesc, setEditProjectDesc] = useState("");
  const [isSavingProject, setIsSavingProject] = useState(false);
  const [confirmDeleteProjectId, setConfirmDeleteProjectId] = useState<string | null>(null);
  const [isDeletingProject, setIsDeletingProject] = useState(false);
  const [projectDeleteError, setProjectDeleteError] = useState<string | null>(null);
  const [pendingDeleteDataset, setPendingDeleteDataset] = useState<DatasetSummaryItem | null>(null);
  const [isDeletingDataset, setIsDeletingDataset] = useState(false);
  const [datasetDeleteError, setDatasetDeleteError] = useState<string | null>(null);
  const [pendingDeleteVersion, setPendingDeleteVersion] = useState<{
    datasetId: string;
    versionNumber: number;
  } | null>(null);
  const [isDeletingVersion, setIsDeletingVersion] = useState(false);
  const [versionDeleteError, setVersionDeleteError] = useState<string | null>(null);
  const [isProjectWorkspaceOpen, setIsProjectWorkspaceOpen] = useState(true);
  const [activeSection, setActiveSection] = useState<ProjectSection>("datasets");
  const [dashboardRefreshTick, setDashboardRefreshTick] = useState(0);

  useEffect(() => {
    if (requestedSection) {
      setActiveSection(requestedSection);
    }
  }, [requestedSection]);

  const normalizedRole = (workspaceRole ?? "").toLowerCase();
  const canCreateOrUpload =
    normalizedRole === "owner" || normalizedRole === "admin" || normalizedRole === "analyst";
  const canArchive = normalizedRole === "owner" || normalizedRole === "admin";

  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [datasets, setDatasets] = useState<DatasetSummaryItem[]>([]);
  const [selectedDatasetDetail, setSelectedDatasetDetail] = useState<DatasetDetailItem | null>(
    null,
  );
  const [includeArchived, setIncludeArchived] = useState(false);
  const [dataCenterTab, setDataCenterTab] = useState<"collections" | "sources">("collections");
  const [projectLineage, setProjectLineage] = useState<LineageEdgeItem[]>([]);

  const [projectName, setProjectName] = useState("");
  const [projectDesc, setProjectDesc] = useState("");
  const [isCreatingProject, setIsCreatingProject] = useState(false);

  const [targetDatasetId, setTargetDatasetId] = useState<string>("");
  const [datasetName, setDatasetName] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploadStageLabel, setUploadStageLabel] = useState<string | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number>(0);

  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [profilingId, setProfilingId] = useState<string | null>(null);
  const [activeProfile, setActiveProfile] = useState<DatasetProfileResponse | null>(null);
  const [pendingArchiveId, setPendingArchiveId] = useState<string | null>(null);
  const [archivingId, setArchivingId] = useState<string | null>(null);
  const [panelError, setPanelError] = useState<string | null>(null);
  const [panelSuccess, setPanelSuccess] = useState<string | null>(null);

  const mapDatasetError = useCallback(
    (err: unknown): string => {
      if (err instanceof ApiError) {
        if (err.status === 403) return t("auth.errors.forbidden");
        if (err.status === 410) return t("datasets.errors.expiredUpload");
        if (err.status === 413) return t("datasets.errors.fileTooLarge");
        if (err.status === 415 || err.status === 422) {
          if (err.message && !err.message.startsWith("HTTP ")) {
            return err.message;
          }
          return t("datasets.errors.validationFailed");
        }
        if (err.status === 404) {
          if (err.message && !err.message.startsWith("HTTP ")) {
            return err.message;
          }
          return t("datasets.errors.notFound", {
            defaultValue: "العنصر المطلوب غير موجود أو تم حذفه بالفعل.",
          });
        }
        if (err.status === 409) return t("datasets.errors.conflictError");
        if (err.status >= 500 && err.message && !err.message.startsWith("HTTP ")) {
          return err.message;
        }
        if (err.status === 0) return t("auth.errors.networkError");
      }
      return t("datasets.errors.genericError");
    },
    [t],
  );

  const loadProjectsForWorkspace = useCallback(async () => {
    setPanelError(null);
    try {
      const items = await listProjects(workspaceId);
      setProjects(items);
      const urlProj = readWorkspaceUrlState().project;
      let recoveredProjectId = "";
      if (!urlProj) {
        try {
          const recovery = await fetchLatestWorkflowRecovery();
          if (
            recovery.has_active_recovery &&
            recovery.project_id &&
            items.some((p) => p.id === recovery.project_id)
          ) {
            recoveredProjectId = recovery.project_id;
          }
        } catch {
          // ignore if recovery endpoint unavailable in unit mocks
        }
      }
      setSelectedProjectId((prev) =>
        prev && items.some((p) => p.id === prev)
          ? prev
          : urlProj && items.some((p) => p.id === urlProj)
            ? urlProj
            : recoveredProjectId || (items[0]?.id ?? ""),
      );
    } catch (err) {
      onAuthFailure(err);
      setProjects([]);
      setSelectedProjectId("");
      setPanelError(mapDatasetError(err));
    }
  }, [workspaceId, onAuthFailure, mapDatasetError]);

  useEffect(() => {
    if (!selectedProjectId) return;
    const current = readWorkspaceUrlState();
    writeWorkspaceUrlState(
      {
        ...current,
        project: selectedProjectId,
        dataset: activeProfile?.dataset_id ?? current.dataset,
      },
      true,
    );
  }, [selectedProjectId, activeProfile?.dataset_id]);

  const loadDatasetsForProject = useCallback(
    async (projectId: string) => {
      if (!projectId) {
        setDatasets([]);
        setSelectedDatasetDetail(null);
        return;
      }
      try {
        const items = await listDatasets(projectId, includeArchived);
        setDatasets(items);
        getProjectLineage(projectId)
          .then((res) => setProjectLineage(res.edges))
          .catch(() => setProjectLineage([]));
      } catch (err) {
        onAuthFailure(err);
        setPanelError(mapDatasetError(err));
      }
    },
    [includeArchived, onAuthFailure, mapDatasetError],
  );

  useEffect(() => {
    void loadProjectsForWorkspace();
  }, [loadProjectsForWorkspace]);

  useEffect(() => {
    void loadDatasetsForProject(selectedProjectId);
  }, [selectedProjectId, loadDatasetsForProject]);

  const handleInspectDataset = async (datasetId: string) => {
    setPanelError(null);
    try {
      const detail = await getDatasetDetail(datasetId);
      setSelectedDatasetDetail(detail);
    } catch (err) {
      onAuthFailure(err);
      setPanelError(mapDatasetError(err));
    }
  };

  const handleCreateProject = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!projectName.trim()) return;
    setIsCreatingProject(true);
    setPanelError(null);
    setPanelSuccess(null);
    try {
      const created = await createProject(
        workspaceId,
        { name: projectName.trim(), description: projectDesc.trim() || undefined },
        csrfToken,
      );
      setProjectName("");
      setProjectDesc("");
      setProjects((prev) => [...prev, created]);
      setSelectedProjectId(created.id);
      setPanelSuccess(t("datasets.projectCreatedSuccess", { name: created.name }));
      await onAuditRefresh();
    } catch (err) {
      onAuthFailure(err);
      setPanelError(mapDatasetError(err));
    } finally {
      setIsCreatingProject(false);
    }
  };

  const handleUploadSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedProjectId || !selectedFile) return;

    const { sourceType, contentType } = inferUploadFileDescriptor(selectedFile);
    if (!sourceType) {
      setPanelError(t("datasets.errors.unsupportedFile"));
      return;
    }

    const effectiveName =
      datasetName.trim() || selectedFile.name.replace(/\.[^.]+$/, "") || selectedFile.name;

    setPanelError(null);
    setPanelSuccess(null);
    setUploadProgress(0);
    setUploadStageLabel(t("datasets.uploadingInit"));

    try {
      const initRes = await initDatasetUpload(
        selectedProjectId,
        {
          name: effectiveName,
          source_type: sourceType,
          original_filename: selectedFile.name,
          content_type: contentType,
          byte_size: selectedFile.size,
          dataset_id: targetDatasetId || null,
        },
        csrfToken,
      );

      setUploadStageLabel(t("datasets.uploadingBytes", { percent: 0 }));
      await uploadFileToPresignedUrl(
        initRes.upload_url,
        selectedFile,
        initRes.required_headers,
        (percent) => {
          setUploadProgress(percent);
          setUploadStageLabel(t("datasets.uploadingBytes", { percent }));
        },
      );

      setUploadStageLabel(t("datasets.uploadingVerify"));
      const sha256 = await computeFileSha256Hex(selectedFile);
      const completed = await completeDatasetUpload(
        initRes.dataset_id,
        initRes.upload_id,
        sha256,
        csrfToken,
      );

      setSelectedFile(null);
      setDatasetName("");
      setTargetDatasetId("");
      setSelectedDatasetDetail(completed);
      setPanelSuccess(t("datasets.uploadCompletedSuccess", { name: completed.name }));
      await loadDatasetsForProject(selectedProjectId);
      await onAuditRefresh();
    } catch (err) {
      onAuthFailure(err);
      setPanelError(mapDatasetError(err));
    } finally {
      setUploadStageLabel(null);
      setUploadProgress(0);
    }
  };

  const handleDownload = async (datasetId: string, versionNumber?: number) => {
    setDownloadingId(datasetId);
    setPanelError(null);
    try {
      const res = await requestDatasetDownloadUrl(datasetId, versionNumber, csrfToken);
      const href = resolveStorageUrl(res.download_url);
      const anchor = document.createElement("a");
      anchor.href = href;
      anchor.download = res.filename;
      anchor.rel = "noopener";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
    } catch (err) {
      onAuthFailure(err);
      setPanelError(mapDatasetError(err));
    } finally {
      setDownloadingId(null);
    }
  };

  const handleExplore = async (datasetId: string, versionNumber?: number | null) => {
    setProfilingId(datasetId);
    setPanelError(null);
    try {
      const profile = await profileDataset(
        datasetId,
        versionNumber ?? undefined,
        csrfToken,
      );
      setActiveProfile(profile);
      await onAuditRefresh();
    } catch (err) {
      onAuthFailure(err);
      if (err instanceof ApiError && err.status === 404) {
        try {
          const cached = await getDatasetProfile(datasetId, versionNumber ?? undefined);
          setActiveProfile(cached);
          return;
        } catch {
          // surface original error below
        }
      }
      setPanelError(mapDatasetError(err));
    } finally {
      setProfilingId(null);
    }
  };

  const handleConfirmArchive = async (datasetId: string) => {
    setArchivingId(datasetId);
    setPanelError(null);
    try {
      await archiveDataset(datasetId, csrfToken);
      setPendingArchiveId(null);
      if (selectedDatasetDetail?.id === datasetId) {
        setSelectedDatasetDetail(null);
      }
      if (activeProfile?.dataset_id === datasetId) {
        setActiveProfile(null);
      }
      await loadDatasetsForProject(selectedProjectId);
      await onAuditRefresh();
    } catch (err) {
      onAuthFailure(err);
      setPanelError(mapDatasetError(err));
    } finally {
      setArchivingId(null);
    }
  };

  const handleSaveProjectEdit = async (projectId: string) => {
    if (!editProjectName.trim()) return;
    setIsSavingProject(true);
    setPanelError(null);
    setPanelSuccess(null);
    try {
      const updated = await updateProject(
        projectId,
        {
          name: editProjectName.trim(),
          description: editProjectDesc.trim() || null,
        },
        csrfToken,
      );
      setProjects((prev) => prev.map((p) => (p.id === projectId ? updated : p)));
      setEditingProjectId(null);
      setPanelSuccess(isAr ? `تم تحديث المشروع "${updated.name}".` : `Updated project "${updated.name}".`);
      await onAuditRefresh();
    } catch (err) {
      onAuthFailure(err);
      setPanelError(mapDatasetError(err));
    } finally {
      setIsSavingProject(false);
    }
  };

  const handleConfirmDeleteProject = async (projectId: string) => {
    setIsDeletingProject(true);
    setProjectDeleteError(null);
    setPanelError(null);
    setPanelSuccess(null);
    try {
      await deleteProjectPermanently(projectId, csrfToken);
      setConfirmDeleteProjectId(null);
      setProjects((prev) => prev.filter((p) => p.id !== projectId));
      if (selectedProjectId === projectId) {
        setSelectedProjectId("");
        setIsProjectWorkspaceOpen(false);
        setDatasets([]);
        setSelectedDatasetDetail(null);
      }
      setPanelSuccess(isAr ? "تم حذف المشروع وكل بياناته نهائيًا." : "Project and all of its data were deleted.");
      await onAuditRefresh();
    } catch (err) {
      onAuthFailure(err);
      setProjectDeleteError(mapDatasetError(err));
    } finally {
      setIsDeletingProject(false);
    }
  };

  const handleConfirmDeleteDataset = async () => {
    if (!pendingDeleteDataset) return;
    const datasetId = pendingDeleteDataset.id;
    setIsDeletingDataset(true);
    setDatasetDeleteError(null);
    setPanelError(null);
    setPanelSuccess(null);
    try {
      await deleteDatasetPermanently(datasetId, csrfToken);
      setPendingDeleteDataset(null);
      setDatasets((prev) => prev.filter((d) => d.id !== datasetId));
      if (selectedDatasetDetail?.id === datasetId) {
        setSelectedDatasetDetail(null);
      }
      if (activeProfile?.dataset_id === datasetId) {
        setActiveProfile(null);
      }
      setProjects((prev) =>
        prev.map((p) =>
          p.id === selectedProjectId && typeof p.dataset_count === "number"
            ? { ...p, dataset_count: Math.max(0, p.dataset_count - 1) }
            : p,
        ),
      );
      setPanelSuccess(isAr ? "تم حذف الملف وكل إصداراته نهائيًا." : "File and all of its versions were deleted.");
      await onAuditRefresh();
    } catch (err) {
      onAuthFailure(err);
      setDatasetDeleteError(mapDatasetError(err));
    } finally {
      setIsDeletingDataset(false);
    }
  };

  const handleConfirmDeleteVersion = async () => {
    if (!pendingDeleteVersion) return;
    const { datasetId, versionNumber } = pendingDeleteVersion;
    setIsDeletingVersion(true);
    setVersionDeleteError(null);
    try {
      await deleteDatasetVersion(datasetId, versionNumber, csrfToken);
      setPendingDeleteVersion(null);
      setSelectedDatasetDetail((prev) =>
        prev && prev.id === datasetId
          ? { ...prev, versions: prev.versions.filter((v) => v.version_number !== versionNumber) }
          : prev,
      );
      setPanelSuccess(
        isAr ? `تم حذف الإصدار v${versionNumber} نهائيًا.` : `Version v${versionNumber} was deleted.`,
      );
      await onAuditRefresh();
    } catch (err) {
      onAuthFailure(err);
      setVersionDeleteError(mapDatasetError(err));
    } finally {
      setIsDeletingVersion(false);
    }
  };

  const filteredProjects = projects
    .filter((p) => {
      if (projectStatusFilter !== "all" && p.status !== projectStatusFilter) {
        return false;
      }
      const q = projectSearch.trim().toLowerCase();
      if (!q) return true;
      return (
        p.name.toLowerCase().includes(q) ||
        (p.description ?? "").toLowerCase().includes(q)
      );
    })
    .sort((a, b) => {
      if (projectSortBy === "name") {
        return a.name.localeCompare(b.name);
      }
      if (projectSortBy === "datasets") {
        return (b.dataset_count ?? 0) - (a.dataset_count ?? 0);
      }
      const aTime = new Date(a.latest_activity_at ?? a.updated_at).getTime();
      const bTime = new Date(b.latest_activity_at ?? b.updated_at).getTime();
      return bTime - aTime;
    });
  const activeProject = projects.find((p) => p.id === selectedProjectId) ?? null;
  const activeUploadableDatasets = datasets.filter((d) => d.status !== "archived");

  return (
    <div
      data-testid="projects-panel"
      className="space-y-6 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)] pb-3">
        <div className="flex items-center gap-2">
          <FolderKanban className="h-4 w-4 text-[var(--color-brand)]" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-[var(--color-foreground-heading)]">
            {t("datasets.projectsHeading")} — {workspaceName}
          </h3>
        </div>
        {!canCreateOrUpload && (
          <p data-testid="viewer-readonly-note" className="text-xs text-[var(--color-muted-foreground)]">
            {t("datasets.viewerReadOnlyNote")}
          </p>
        )}
      </div>

      {panelError && (
        <div
          role="alert"
          data-testid="dataset-panel-error"
          className="flex items-center gap-2 rounded-[var(--radius-control)] border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-3 text-sm text-[var(--color-destructive)]"
        >
          <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{panelError}</span>
        </div>
      )}

      {panelSuccess && (
        <div
          role="status"
          data-testid="dataset-panel-success"
          className="flex items-center justify-between gap-2 rounded-[var(--radius-control)] border border-[var(--color-positive)]/30 bg-[var(--color-positive-soft)] p-3 text-sm text-[var(--color-positive)]"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{panelSuccess}</span>
          </div>
          <button
            type="button"
            onClick={() => setPanelSuccess(null)}
            className="text-xs underline opacity-80 hover:opacity-100"
          >
            {t("datasets.dismissAction")}
          </button>
        </div>
      )}

      <ConfirmDialog
        open={pendingDeleteDataset !== null}
        isAr={isAr}
        testId="delete-dataset-dialog"
        title={
          isAr
            ? `حذف الملف «${pendingDeleteDataset?.name ?? ""}» نهائيًا؟`
            : `Permanently delete “${pendingDeleteDataset?.name ?? ""}”?`
        }
        description={
          isAr
            ? "سيتم حذف الملف وكل إصداراته والملفات المخزنة، مع ملفات التحليل والمقترحات ومؤشرات الأداء ولوحات المعلومات والتقارير وسير العمل المرتبطة به. لا يمكن التراجع عن هذا الإجراء. (للإخفاء مع الاحتفاظ بالسجل استخدم الأرشفة.)"
            : "The file, all of its versions and stored copies are removed, together with its analyses, proposals, KPIs, dashboards, reports and workflow runs. This cannot be undone. (Use Archive to hide it while keeping its history.)"
        }
        confirmLabel={isAr ? "حذف نهائي" : "Delete permanently"}
        busy={isDeletingDataset}
        error={datasetDeleteError}
        onConfirm={() => void handleConfirmDeleteDataset()}
        onCancel={() => {
          setPendingDeleteDataset(null);
          setDatasetDeleteError(null);
        }}
      />

      <ConfirmDialog
        open={pendingDeleteVersion !== null}
        isAr={isAr}
        testId="delete-version-dialog"
        title={
          isAr
            ? `حذف الإصدار v${pendingDeleteVersion?.versionNumber ?? ""}؟`
            : `Delete version v${pendingDeleteVersion?.versionNumber ?? ""}?`
        }
        description={
          isAr
            ? "سيتم حذف هذا الإصدار وملفه المخزن وملفات التحليل والمقترحات المرتبطة به. يبقى الإصدار النشط والإصدارات الأخرى كما هي. لا يمكن التراجع عن هذا الإجراء."
            : "This version, its stored file and the profiles/proposals tied to it are removed. The active version and other versions are kept. This cannot be undone."
        }
        confirmLabel={isAr ? "حذف الإصدار" : "Delete version"}
        busy={isDeletingVersion}
        error={versionDeleteError}
        onConfirm={() => void handleConfirmDeleteVersion()}
        onCancel={() => {
          setPendingDeleteVersion(null);
          setVersionDeleteError(null);
        }}
      />

      {selectedProjectId && isProjectWorkspaceOpen && activeProject && (
        <div
          data-testid="project-workspace-header"
          className="space-y-3 rounded-[var(--radius-control)] border border-[var(--color-border-strong)] bg-[var(--color-surface)] p-4"
        >
          <nav
            aria-label={isAr ? "مسار التنقل الهرمي" : "Workspace hierarchy breadcrumbs"}
            data-testid="workspace-breadcrumbs"
            className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--color-muted-foreground)]"
          >
            <button
              type="button"
              onClick={() => setIsProjectWorkspaceOpen(false)}
              className="hover:text-[var(--color-brand)] hover:underline"
            >
              {workspaceName || (isAr ? "مساحة العمل" : "Workspace")}
            </button>
            <span>/</span>
            <button
              type="button"
              onClick={() => setIsProjectWorkspaceOpen(false)}
              className="hover:text-[var(--color-brand)] hover:underline"
            >
              {isAr ? "المشاريع" : "Projects"}
            </button>
            <span>/</span>
            <span className="font-medium text-[var(--color-foreground)]">{activeProject.name}</span>
            <span>/</span>
            <span className="font-medium text-[var(--color-brand)]">{activeSection}</span>
            {activeProfile && (
              <>
                <span>/</span>
                <span>
                  {activeProfile.context.dataset_name} (v{activeProfile.version_number})
                </span>
              </>
            )}
          </nav>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setIsProjectWorkspaceOpen(false)}
                  data-testid="back-to-main-workspace"
                >
                  <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{isAr ? "العودة لمساحة العمل الرئيسية" : "Main Workspace"}</span>
                </Button>
                <h4
                  data-testid={`project-item-${activeProject.id}`}
                  className="text-base font-semibold text-[var(--color-foreground-heading)]"
                >
                  {activeProject.name}
                </h4>
                <Badge tone="positive">{activeProject.status}</Badge>
                {activeProfile && (
                  <Badge tone="neutral">
                    {activeProfile.context.dataset_name} (v{activeProfile.version_number})
                  </Badge>
                )}
              </div>
              {activeProject.description && (
                <p className="text-xs text-[var(--color-muted-foreground)]">
                  {activeProject.description}
                </p>
              )}
            </div>
            <div className="text-xs text-[var(--color-muted-foreground)]">
              {isAr
                ? `مجموعات البيانات: ${datasets.length}`
                : `Datasets: ${datasets.length}`}
            </div>
          </div>

          <nav
            aria-label={isAr ? "التنقل السياقي للمشروع" : "Contextual project navigation"}
            data-testid="project-section-nav"
            className="flex flex-wrap items-center gap-1.5 border-t border-[var(--color-border)] pt-3"
          >
            {(
              [
                { id: "datasets", labelEn: "Data Center", labelAr: "مركز البيانات" },
                { id: "overview", labelEn: "Project Summary", labelAr: "ملخص المشروع" },
              ] as Array<{ id: ProjectSection; labelEn: string; labelAr: string }>
            ).map((tab) => (
              <Button
                key={tab.id}
                type="button"
                size="sm"
                variant={activeSection === tab.id ? "primary" : "ghost"}
                onClick={() => setActiveSection(tab.id)}
                data-testid={`project-tab-${tab.id}`}
              >
                {isAr ? tab.labelAr : tab.labelEn}
              </Button>
            ))}
            <span className="mx-1 text-[var(--color-border)]">|</span>
            <Button
              type="button"
              size="sm"
              variant={activeSection === "workflow" ? "primary" : "secondary"}
              onClick={() => setActiveSection("workflow")}
              data-testid="project-tab-workflow"
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{isAr ? "فتح في سير العمل الذكي" : "Open in Workflow"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant={activeSection === "dashboards" ? "primary" : "ghost"}
              onClick={() => setActiveSection("dashboards")}
              data-testid="project-tab-dashboards"
            >
              <span>{isAr ? "اللوحات" : "Dashboards"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant={activeSection === "reports" ? "primary" : "ghost"}
              onClick={() => setActiveSection("reports")}
              data-testid="project-tab-reports"
            >
              <span>{isAr ? "التقارير" : "Reports"}</span>
            </Button>
          </nav>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {(!isProjectWorkspaceOpen || !selectedProjectId) && (
        <div className="space-y-4">
          <div className="space-y-2">
            <div className="relative">
              <Search className="pointer-events-none absolute start-2.5 top-2.5 h-3.5 w-3.5 text-[var(--color-muted-foreground)]" />
              <input
                type="search"
                value={projectSearch}
                onChange={(e) => setProjectSearch(e.target.value)}
                placeholder={isAr ? "بحث في المشاريع..." : "Search projects..."}
                data-testid="project-search-input"
                className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] py-1.5 pe-3 ps-8 text-xs"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label={isAr ? "تصفية حسب الحالة" : "Filter by status"}
                data-testid="project-status-filter"
                value={projectStatusFilter}
                onChange={(e) =>
                  setProjectStatusFilter(e.target.value as "all" | "active" | "archived")
                }
                className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
              >
                <option value="all">{isAr ? "كل الحالات" : "All statuses"}</option>
                <option value="active">{isAr ? "نشط" : "Active"}</option>
                <option value="archived">{isAr ? "مؤرشف" : "Archived"}</option>
              </select>
              <select
                aria-label={isAr ? "ترتيب المشاريع" : "Sort projects"}
                data-testid="project-sort-select"
                value={projectSortBy}
                onChange={(e) =>
                  setProjectSortBy(e.target.value as "updated" | "name" | "datasets")
                }
                className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
              >
                <option value="updated">{isAr ? "الأحدث نشاطاً" : "Latest activity"}</option>
                <option value="name">{isAr ? "الاسم" : "Name"}</option>
                <option value="datasets">{isAr ? "عدد البيانات" : "Dataset count"}</option>
              </select>
            </div>
          </div>
          {filteredProjects.length === 0 ? (
            <p className="text-sm text-[var(--color-muted-foreground)]">
              {t("datasets.noProjects")}
            </p>
          ) : (
            <ul className="space-y-2">
              {filteredProjects.map((project) => {
                const isSelected = project.id === selectedProjectId;
                const isEditing = editingProjectId === project.id;
                const isConfirmingDelete = confirmDeleteProjectId === project.id;
                const activityIso = project.latest_activity_at ?? project.updated_at;
                return (
                  <li
                    key={project.id}
                    className={`rounded-[var(--radius-control)] border p-2.5 text-sm transition-colors ${
                      isSelected
                        ? "border-[var(--color-brand)] bg-[var(--color-brand-soft)]"
                        : "border-[var(--color-border)] bg-[var(--color-surface)]"
                    }`}
                  >
                    {isEditing ? (
                      <div className="space-y-2" data-testid={`project-edit-form-${project.id}`}>
                        <input
                          type="text"
                          value={editProjectName}
                          onChange={(e) => setEditProjectName(e.target.value)}
                          placeholder={isAr ? "اسم المشروع" : "Project name"}
                          className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                        />
                        <input
                          type="text"
                          value={editProjectDesc}
                          onChange={(e) => setEditProjectDesc(e.target.value)}
                          placeholder={isAr ? "الوصف" : "Description"}
                          className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                        />
                        <div className="flex gap-2">
                          <Button
                            type="button"
                            size="sm"
                            disabled={isSavingProject || !editProjectName.trim()}
                            onClick={() => void handleSaveProjectEdit(project.id)}
                          >
                            {isSavingProject ? (isAr ? "جارٍ الحفظ..." : "Saving...") : isAr ? "حفظ" : "Save"}
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            onClick={() => setEditingProjectId(null)}
                          >
                            {isAr ? "إلغاء" : "Cancel"}
                          </Button>
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-1.5">
                        <button
                          type="button"
                          data-testid={`project-item-${project.id}`}
                          aria-pressed={isSelected}
                          onClick={() => {
                            setSelectedProjectId(project.id);
                            setIsProjectWorkspaceOpen(true);
                            setSelectedDatasetDetail(null);
                          }}
                          className="w-full text-start"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate font-semibold">{project.name}</span>
                            <Badge tone={project.status === "active" ? "positive" : "neutral"}>
                              {project.status}
                            </Badge>
                          </div>
                          {project.description && (
                            <div className="truncate text-xs text-[var(--color-muted-foreground)]">
                              {project.description}
                            </div>
                          )}
                          <div className="mt-1 flex flex-wrap items-center gap-3 text-[11px] text-[var(--color-muted-foreground)]">
                            <span>
                              {isAr
                                ? `البيانات: ${project.dataset_count ?? 0}`
                                : `Datasets: ${project.dataset_count ?? 0}`}
                            </span>
                            <span>
                              {isAr ? "آخر نشاط:" : "Activity:"}{" "}
                              {new Date(activityIso).toLocaleDateString()}
                            </span>
                          </div>
                        </button>
                        {canCreateOrUpload && (
                          <div className="flex flex-wrap items-center justify-end gap-1 border-t border-[var(--color-border)] pt-1.5">
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              data-testid={`project-edit-btn-${project.id}`}
                              onClick={() => {
                                setEditingProjectId(project.id);
                                setEditProjectName(project.name);
                                setEditProjectDesc(project.description ?? "");
                                setConfirmDeleteProjectId(null);
                              }}
                            >
                              <Pencil className="h-3 w-3" />
                              {isAr ? "تعديل" : "Edit"}
                            </Button>
                            {canArchive && (
                              <Button
                                type="button"
                                size="sm"
                                variant="ghost"
                                data-testid={`project-delete-btn-${project.id}`}
                                className="text-[var(--md-sys-color-error)]"
                                onClick={() => {
                                  setProjectDeleteError(null);
                                  setConfirmDeleteProjectId(project.id);
                                }}
                              >
                                <Trash2 className="h-3 w-3" />
                                {isAr ? "حذف" : "Delete"}
                              </Button>
                            )}
                          </div>
                        )}
                        <ConfirmDialog
                          open={isConfirmingDelete}
                          isAr={isAr}
                          testId={`project-delete-confirm-${project.id}`}
                          title={isAr ? `حذف المشروع «${project.name}»؟` : `Delete project “${project.name}”?`}
                          description={
                            isAr
                              ? `سيتم حذف المشروع نهائيًا مع ${project.dataset_count ?? 0} ملف بيانات وكل إصداراتها والتحليلات ومؤشرات الأداء ولوحات المعلومات والتقارير وسير العمل والملفات المخزنة. لا يمكن التراجع عن هذا الإجراء.`
                              : `The project is permanently deleted together with its ${project.dataset_count ?? 0} dataset(s), all versions, analyses, KPIs, dashboards, reports, workflow runs and stored files. This cannot be undone.`
                          }
                          confirmLabel={isAr ? "حذف المشروع" : "Delete project"}
                          busy={isDeletingProject}
                          error={projectDeleteError}
                          onConfirm={() => void handleConfirmDeleteProject(project.id)}
                          onCancel={() => {
                            setConfirmDeleteProjectId(null);
                            setProjectDeleteError(null);
                          }}
                        />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          {canCreateOrUpload && (
            <form
              data-testid="create-project-form"
              onSubmit={(e) => void handleCreateProject(e)}
              className="space-y-3 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
            >
              <div className="space-y-1">
                <label htmlFor="new-project-name" className="block text-xs font-medium">
                  {t("datasets.createProjectLabel")}
                </label>
                <input
                  id="new-project-name"
                  type="text"
                  required
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  placeholder={t("datasets.createProjectPlaceholder")}
                  className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-sm"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="new-project-desc" className="block text-xs font-medium">
                  {t("datasets.createProjectDescLabel")}
                </label>
                <input
                  id="new-project-desc"
                  type="text"
                  value={projectDesc}
                  onChange={(e) => setProjectDesc(e.target.value)}
                  placeholder={t("datasets.createProjectDescPlaceholder")}
                  className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-sm"
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" variant="primary" size="sm" disabled={isCreatingProject}>
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>
                    {isCreatingProject
                      ? t("datasets.creatingProjectAction")
                      : t("datasets.createProjectAction")}
                  </span>
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  data-testid="bootstrap-sales-analytics-btn"
                  onClick={async () => {
                    setPanelError(null);
                    try {
                      await bootstrapSalesAnalyticsProject(workspaceId, csrfToken);
                      await loadProjectsForWorkspace();
                      setPanelSuccess(
                        isAr
                          ? "تم تجهيز مشروع Sales Analytics بالمصادر الأربعة المعتمدة."
                          : "Bootstrapped Sales Analytics project with the 4 approved sources.",
                      );
                    } catch (err) {
                      onAuthFailure(err);
                      setPanelError(mapDatasetError(err));
                    }
                  }}
                >
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{isAr ? "تجهيز Sales Analytics" : "Bootstrap Sales Analytics"}</span>
                </Button>
              </div>
            </form>
          )}
        </div>
        )}

        <div className={isProjectWorkspaceOpen && selectedProjectId ? "space-y-4 lg:col-span-3" : "space-y-4 lg:col-span-2"}>
          {activeSection === "datasets" && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="flex items-center gap-2 text-sm font-semibold text-[var(--color-foreground-heading)]">
              <FileSpreadsheet className="h-4 w-4" aria-hidden="true" />
              <span>{t("datasets.datasetsHeading")}</span>
            </h4>
            <label className="flex items-center gap-2 text-xs text-[var(--color-muted-foreground)]">
              <input
                type="checkbox"
                checked={includeArchived}
                onChange={(e) => setIncludeArchived(e.target.checked)}
              />
              <span>{t("datasets.includeArchivedLabel")}</span>
            </label>
          </div>
          )}

          {!selectedProjectId || !isProjectWorkspaceOpen ? (
            <p className="text-sm text-[var(--color-muted-foreground)]">
              {t("datasets.selectProjectHint")}
            </p>
          ) : activeSection === "overview" && activeProject ? (
            <div
              data-testid="project-section-overview"
              className="grid grid-cols-1 gap-4 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 md:grid-cols-3"
            >
              <div className="space-y-1 rounded border border-[var(--color-border)] p-3">
                <div className="flex items-center gap-1.5 text-xs text-[var(--color-muted-foreground)]">
                  <Database className="h-3.5 w-3.5" />
                  <span>{isAr ? "مجموعات البيانات" : "Datasets"}</span>
                </div>
                <div className="text-xl font-semibold">{datasets.length}</div>
              </div>
              <div className="space-y-1 rounded border border-[var(--color-border)] p-3">
                <div className="flex items-center gap-1.5 text-xs text-[var(--color-muted-foreground)]">
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>{isAr ? "مجموعة البيانات النشطة" : "Active Dataset"}</span>
                </div>
                <div className="truncate text-sm font-semibold">
                  {activeProfile?.context.dataset_name ?? datasets[0]?.name ?? "-"}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 rounded border border-[var(--color-border)] p-3">
                <Button type="button" size="sm" variant="primary" onClick={() => setActiveSection("workflow")}>
                  {isAr ? "فتح سير العمل (12 مرحلة)" : "Open 12-Stage Workflow"}
                </Button>
                <Button type="button" size="sm" variant="secondary" onClick={() => setActiveSection("datasets")}>
                  {isAr ? "إدارة البيانات" : "Manage Datasets"}
                </Button>
              </div>
            </div>
          ) : activeSection === "audit" ? (
            <div
              data-testid="project-section-audit"
              className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-sm text-[var(--color-muted-foreground)]"
            >
              <div className="flex items-center gap-2 font-semibold text-[var(--color-foreground)]">
                <Activity className="h-4 w-4 text-[var(--color-brand)]" />
                <span>{isAr ? "سجل النشاط والتدقيق غير القابل للتعديل" : "Immutable Project Activity & Audit"}</span>
              </div>
              <p className="mt-1 text-xs">
                {isAr
                  ? "يتم تسجيل جميع عمليات الرفع والتحليل والتجهيز وسير العمل في سجل التدقيق المحمي أدناه."
                  : "All uploads, profiling, preprocessing, and workflow actions are recorded in the tenant-scoped audit log below."}
              </p>
            </div>
          ) : activeSection !== "datasets" ? null : (
            <>
              <div
                data-testid="unified-data-center-bar"
                className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 px-3 py-2 text-xs"
              >
                <span className="font-semibold text-[var(--color-foreground-heading)]">
                  {isAr ? "مركز البيانات والمصادر الموحد" : "Unified Data & Sources Center"}
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    variant={dataCenterTab === "collections" ? "primary" : "ghost"}
                    onClick={() => setDataCenterTab("collections")}
                    data-testid="datacenter-tab-collections"
                  >
                    {isAr ? `مجموعات البيانات (${datasets.length})` : `Datasets & Versions (${datasets.length})`}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant={dataCenterTab === "sources" ? "primary" : "ghost"}
                    onClick={() => setDataCenterTab("sources")}
                    data-testid="datacenter-tab-sources"
                  >
                    {isAr ? "المصادر وتتبع البيانات (Lineage)" : "Data Sources & Lineage"}
                  </Button>
                </div>
              </div>

              {dataCenterTab === "sources" && (
                <DataSourcesCenterPanel
                  projectId={selectedProjectId}
                  datasets={datasets}
                  csrfToken={csrfToken}
                  canMutate={canCreateOrUpload}
                  onAuthFailure={onAuthFailure}
                  onDatasetCreated={async () => {
                    await loadDatasetsForProject(selectedProjectId);
                    await onAuditRefresh();
                  }}
                />
              )}
              {dataCenterTab === "collections" && canCreateOrUpload && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)]/50 px-3 py-2">
                  <span className="text-xs font-medium text-[var(--color-foreground-heading)]">
                    {isAr ? "رفع وإعداد مجموعة بيانات" : "Upload & Prepare Dataset"}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant={showUploadWizard ? "secondary" : "primary"}
                    data-testid="toggle-upload-wizard-btn"
                    onClick={() => setShowUploadWizard((prev) => !prev)}
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    {showUploadWizard
                      ? isAr ? "إغلاق المعالج الموجه" : "Close Guided Wizard"
                      : isAr ? "فتح معالج الرفع الموجه (5 خطوات)" : "Guided Upload Wizard (5 Steps)"}
                  </Button>
                </div>
              )}
              {dataCenterTab === "collections" && canCreateOrUpload && showUploadWizard && (
                <DatasetUploadWizard
                  projectId={selectedProjectId}
                  csrfToken={csrfToken}
                  existingDatasets={datasets}
                  onAuthFailure={onAuthFailure}
                  onCancel={() => setShowUploadWizard(false)}
                  onCompleted={async (detail, profile) => {
                    await loadDatasetsForProject(selectedProjectId);
                    setSelectedDatasetDetail(detail);
                    if (profile) {
                      setActiveProfile(profile);
                    }
                    setShowUploadWizard(false);
                    setPanelSuccess(
                      isAr
                        ? `تم حفظ مجموعة البيانات "${detail.name}" بنجاح.`
                        : `Saved dataset "${detail.name}" (v${detail.current_version_number ?? 1}).`,
                    );
                    await onAuditRefresh();
                  }}
                />
              )}
              {dataCenterTab === "collections" && canCreateOrUpload && (
                <details
                  data-testid="advanced-quick-upload"
                  className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
                >
                  <summary className="cursor-pointer text-xs font-medium text-[var(--color-muted-foreground)] hover:text-[var(--color-foreground)]">
                    {isAr
                      ? "خيار متقدم: الرفع السريع بخطوة واحدة (CSV / XLSX / JSON)"
                      : "Advanced: Quick Single-Step Upload (CSV / XLSX / JSON)"}
                  </summary>
                  <form
                    data-testid="dataset-upload-form"
                    onSubmit={(e) => void handleUploadSubmit(e)}
                    className="mt-3 space-y-3 border-t border-[var(--color-border)] pt-3"
                  >
                  <div className="text-xs font-semibold text-[var(--color-foreground-heading)]">
                    {t("datasets.uploadHeading")}
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <label htmlFor="upload-target-dataset" className="block text-xs font-medium">
                        {t("datasets.targetDatasetLabel")}
                      </label>
                      <select
                        id="upload-target-dataset"
                        value={targetDatasetId}
                        onChange={(e) => {
                          const chosenId = e.target.value;
                          setTargetDatasetId(chosenId);
                          const existing = datasets.find((d) => d.id === chosenId);
                          if (existing) {
                            setDatasetName(existing.name);
                          }
                        }}
                        className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-sm"
                      >
                        <option value="">{t("datasets.targetNewDataset")}</option>
                        {activeUploadableDatasets.map((ds) => (
                          <option key={ds.id} value={ds.id}>
                            {t("datasets.targetExistingPrefix")} {ds.name} (v
                            {ds.current_version_number ?? 0})
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="space-y-1">
                      <label htmlFor="upload-dataset-name" className="block text-xs font-medium">
                        {t("datasets.datasetNameLabel")}
                      </label>
                      <input
                        id="upload-dataset-name"
                        type="text"
                        value={datasetName}
                        onChange={(e) => setDatasetName(e.target.value)}
                        placeholder={t("datasets.datasetNamePlaceholder")}
                        className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-sm"
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap items-end gap-3">
                    <div className="min-w-0 flex-1 space-y-1">
                      <label htmlFor="dataset-file-input" className="block text-xs font-medium">
                        {t("datasets.fileLabel")}
                      </label>
                      <input
                        id="dataset-file-input"
                        data-testid="dataset-file-input"
                        type="file"
                        accept=".csv,.xlsx,.parquet,.json"
                        onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                        className="w-full text-xs"
                      />
                    </div>
                    <Button
                      type="submit"
                      variant="primary"
                      size="sm"
                      data-testid="dataset-upload-submit"
                      disabled={!selectedFile || uploadStageLabel !== null}
                    >
                      <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{uploadStageLabel ?? t("datasets.uploadAction")}</span>
                    </Button>
                  </div>
                  {uploadStageLabel && (
                    <div className="h-1.5 w-full overflow-hidden rounded bg-[var(--color-surface-muted)]">
                      <div
                        className="h-full bg-[var(--color-brand)] transition-all"
                        style={{ width: `${uploadProgress}%` }}
                      />
                    </div>
                  )}
                </form>
                </details>
              )}

              {datasets.length === 0 ? (
                <div className="rounded-[var(--radius-control)] border border-dashed border-[var(--color-border)] bg-[var(--color-surface)] p-6 text-center text-sm text-[var(--color-muted-foreground)]">
                  {t("datasets.noDatasets")}
                </div>
              ) : (
                <div
                  data-testid="dataset-library-grid"
                  className="grid grid-cols-1 gap-3 md:grid-cols-2"
                >
                  {datasets.map((dataset) => {
                    const isDetailOpen = selectedDatasetDetail?.id === dataset.id;
                    return (
                      <div
                        key={dataset.id}
                        data-testid={`dataset-item-${dataset.id}`}
                        className="flex flex-col justify-between gap-3 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-sm shadow-[var(--sheet-shadow,none)]"
                      >
                        <div className="space-y-2">
                          <div className="flex items-start justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => void handleInspectDataset(dataset.id)}
                              className="text-start font-semibold text-[var(--color-foreground)] hover:text-[var(--color-brand)] hover:underline"
                            >
                              {dataset.name}
                            </button>
                            <Badge tone={statusTone(dataset.status)}>
                              {t(`datasets.status.${dataset.status}`, {
                                defaultValue: dataset.status,
                              })}
                            </Badge>
                          </div>

                          <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs text-[var(--color-muted-foreground)]">
                            <div className="truncate">
                              <span className="font-medium">{t("datasets.formatLabel")}:</span>{" "}
                              <span className="uppercase">{dataset.source_type}</span>
                            </div>
                            <div className="tabular-figures">
                              <span className="font-medium">{t("datasets.versionLabel")}:</span>{" "}
                              v{dataset.current_version_number ?? "-"}
                            </div>
                            <div className="tabular-figures">
                              <span className="font-medium">{t("datasets.sizeLabel")}:</span>{" "}
                              {formatByteSize(dataset.byte_size)}
                            </div>
                            <div className="tabular-figures">
                              <span className="font-medium">{t("datasets.uploadedDateLabel")}:</span>{" "}
                              {new Date(dataset.created_at).toLocaleDateString()}
                            </div>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5 border-t border-[var(--color-border)] pt-2.5">
                          {dataset.status === "ready" && (
                            <>
                              <Button
                                type="button"
                                variant="secondary"
                                size="sm"
                                disabled={profilingId === dataset.id}
                                data-testid={`open-prep-dataset-${dataset.id}`}
                                onClick={async () => {
                                  await handleExplore(dataset.id, dataset.current_version_number);
                                  setActiveSection("datasets");
                                }}
                              >
                                <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                                <span>{isAr ? "تجهيز متسلسل (7 مراحل)" : "Prepare (7 Stages)"}</span>
                              </Button>
                              <Button
                                type="button"
                                variant="primary"
                                size="sm"
                                disabled={profilingId === dataset.id}
                                data-testid={`open-workflow-dataset-${dataset.id}`}
                                onClick={async () => {
                                  await handleExplore(dataset.id, dataset.current_version_number);
                                  setActiveSection("workflow");
                                }}
                              >
                                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                                <span>{isAr ? "سير العمل الذكي" : "Workflow"}</span>
                              </Button>
                              <Button
                                type="button"
                                variant="secondary"
                                size="sm"
                                data-testid={`download-dataset-${dataset.id}`}
                                disabled={downloadingId === dataset.id}
                                onClick={() => void handleDownload(dataset.id)}
                              >
                                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                                <span>
                                  {downloadingId === dataset.id
                                    ? t("datasets.downloadingAction")
                                    : t("datasets.downloadAction")}
                                </span>
                              </Button>
                            </>
                          )}
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            data-testid={`history-dataset-${dataset.id}`}
                            onClick={() => {
                              if (isDetailOpen) {
                                setSelectedDatasetDetail(null);
                              } else {
                                void handleInspectDataset(dataset.id);
                              }
                            }}
                          >
                            <History className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>{t("datasets.historyAction")}</span>
                          </Button>
                          {canArchive && dataset.status !== "archived" && (
                            pendingArchiveId === dataset.id ? (
                              <div className="flex items-center gap-1">
                                <Button
                                  type="button"
                                  variant="secondary"
                                  size="sm"
                                  data-testid={`confirm-archive-dataset-${dataset.id}`}
                                  className="border-[var(--color-destructive)]/40 text-[var(--color-destructive)]"
                                  disabled={archivingId === dataset.id}
                                  onClick={() => void handleConfirmArchive(dataset.id)}
                                >
                                  <span>
                                    {archivingId === dataset.id
                                      ? t("datasets.archivingAction")
                                      : t("datasets.archiveConfirmAction")}
                                  </span>
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => setPendingArchiveId(null)}
                                >
                                  {t("datasets.cancelAction")}
                                </Button>
                              </div>
                            ) : (
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                data-testid={`archive-dataset-${dataset.id}`}
                                onClick={() => setPendingArchiveId(dataset.id)}
                              >
                                <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                                <span>{t("datasets.archiveAction")}</span>
                              </Button>
                            )
                          )}
                          {canCreateOrUpload && (
                            <Button
                              type="button"
                              variant="danger"
                              size="sm"
                              data-testid={`delete-dataset-${dataset.id}`}
                              disabled={isDeletingDataset}
                              onClick={() => {
                                setDatasetDeleteError(null);
                                setPendingDeleteDataset(dataset);
                              }}
                            >
                              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>{isAr ? "حذف نهائي" : "Delete"}</span>
                            </Button>
                          )}
                        </div>

                        {isDetailOpen &&
                          selectedDatasetDetail &&
                          selectedDatasetDetail.versions.length > 0 && (
                            <div
                              data-testid={`dataset-versions-panel-${dataset.id}`}
                              className="space-y-3 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-2.5 text-xs"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-semibold text-[var(--color-foreground-heading)]">
                                  {t("datasets.versionsHeading")}
                                </span>
                                {selectedDatasetDetail.schema_metadata && (
                                  <div className="flex flex-wrap gap-1.5">
                                    {typeof selectedDatasetDetail.schema_metadata.selected_worksheet === "string" && (
                                      <Badge tone="neutral">
                                        {isAr ? "الورقة:" : "Sheet:"}{" "}
                                        {selectedDatasetDetail.schema_metadata.selected_worksheet}
                                      </Badge>
                                    )}
                                    {typeof selectedDatasetDetail.schema_metadata.target_column === "string" && (
                                      <Badge tone="positive">
                                        {isAr ? "الهدف:" : "Target:"}{" "}
                                        {selectedDatasetDetail.schema_metadata.target_column}
                                      </Badge>
                                    )}
                                  </div>
                                )}
                              </div>
                              {typeof selectedDatasetDetail.schema_metadata?.description === "string" &&
                                selectedDatasetDetail.schema_metadata.description && (
                                  <p className="text-[var(--color-muted-foreground)]">
                                    {selectedDatasetDetail.schema_metadata.description}
                                  </p>
                                )}
                              <ul className="space-y-1.5">
                                {selectedDatasetDetail.versions.map((ver) => {
                                  const isActiveVersion =
                                    ver.version_number === selectedDatasetDetail.current_version_number;
                                  return (
                                    <li
                                      key={ver.id}
                                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--color-border)]/70 bg-[var(--color-surface)] px-2 py-1.5"
                                    >
                                      <div className="flex flex-wrap items-center gap-2 tabular-figures">
                                        <span className="font-semibold">v{ver.version_number}</span>
                                        {isActiveVersion && (
                                          <Badge tone="positive">{isAr ? "نشط" : "Active"}</Badge>
                                        )}
                                        <span>{formatByteSize(ver.byte_size)}</span>
                                        <span className="text-[var(--color-muted-foreground)]">
                                          {ver.sha256_checksum?.slice(0, 12) ?? "-"}
                                        </span>
                                        <span className="text-[var(--color-muted-foreground)]">
                                          {new Date(ver.created_at).toLocaleDateString()}
                                        </span>
                                      </div>
                                      <div className="flex items-center gap-1">
                                        {canCreateOrUpload && !isActiveVersion && (
                                          <Button
                                            type="button"
                                            size="sm"
                                            variant="secondary"
                                            disabled={switchingVersionNum === ver.version_number}
                                            data-testid={`activate-version-v${ver.version_number}`}
                                            onClick={async () => {
                                              setSwitchingVersionNum(ver.version_number);
                                              setPanelError(null);
                                              try {
                                                const updated = await activateDatasetVersion(
                                                  dataset.id,
                                                  ver.version_number,
                                                  csrfToken,
                                                );
                                                setSelectedDatasetDetail(updated);
                                                await loadDatasetsForProject(selectedProjectId);
                                                setPanelSuccess(
                                                  isAr
                                                    ? `تم تفعيل الإصدار v${ver.version_number} دون تعديل التحليلات السابقة.`
                                                    : `Switched active version to v${ver.version_number} without altering existing analyses.`,
                                                );
                                                await onAuditRefresh();
                                              } catch (err) {
                                                onAuthFailure(err);
                                                setPanelError(mapDatasetError(err));
                                              } finally {
                                                setSwitchingVersionNum(null);
                                              }
                                            }}
                                          >
                                            {isAr ? "تفعيل" : "Set Active"}
                                          </Button>
                                        )}
                                        {dataset.status === "ready" && (
                                          <Button
                                            type="button"
                                            variant="ghost"
                                            size="sm"
                                            onClick={() =>
                                              void handleDownload(dataset.id, ver.version_number)
                                            }
                                          >
                                            <Download className="h-3 w-3" aria-hidden="true" />
                                            <span>v{ver.version_number}</span>
                                          </Button>
                                        )}
                                        {canCreateOrUpload && !isActiveVersion && (
                                          <Button
                                            type="button"
                                            variant="ghost"
                                            size="sm"
                                            className="text-[var(--md-sys-color-error)]"
                                            data-testid={`delete-version-v${ver.version_number}`}
                                            aria-label={
                                              isAr
                                                ? `حذف الإصدار v${ver.version_number}`
                                                : `Delete version v${ver.version_number}`
                                            }
                                            onClick={() => {
                                              setVersionDeleteError(null);
                                              setPendingDeleteVersion({
                                                datasetId: dataset.id,
                                                versionNumber: ver.version_number,
                                              });
                                            }}
                                          >
                                            <Trash2 className="h-3 w-3" aria-hidden="true" />
                                          </Button>
                                        )}
                                      </div>
                                    </li>
                                  );
                                })}
                              </ul>
                              {/* Dataset-Scoped Data Lineage */}
                              {(() => {
                                const versionIds = new Set(selectedDatasetDetail.versions.map((v) => v.id));
                                const dsEdges = projectLineage.filter(
                                  (e) =>
                                    e.source_node_id === dataset.id ||
                                    e.target_node_id === dataset.id ||
                                    (e.source_node_id != null && versionIds.has(e.source_node_id)) ||
                                    (e.target_node_id != null && versionIds.has(e.target_node_id)),
                                );
                                return (
                                  <div
                                    data-testid={`dataset-lineage-${dataset.id}`}
                                    className="space-y-1.5 border-t border-[var(--color-border)] pt-2"
                                  >
                                    <div className="flex items-center gap-1.5 font-semibold text-[var(--color-foreground-heading)]">
                                      <GitBranch className="h-3.5 w-3.5 text-[var(--color-brand)]" />
                                      <span>{isAr ? "سلسلة تتبع البيانات (Data Lineage)" : "Dataset Data Lineage"}</span>
                                    </div>
                                    {dsEdges.length === 0 ? (
                                      <p className="text-[var(--color-muted-foreground)]">
                                        {isAr
                                          ? "سيتم عرض مسار تتبع البيانات هنا تلقائياً عند استيراد المصادر أو تشغيل مراحل سير العمل."
                                          : "Data lineage will appear here automatically when sources are imported or workflow stages run."}
                                      </p>
                                    ) : (
                                      <ul className="space-y-1">
                                        {dsEdges.map((edge) => (
                                          <li
                                            key={edge.id}
                                            className="flex flex-wrap items-center gap-1.5 rounded border border-[var(--color-border)]/70 bg-[var(--color-surface)] px-2 py-1"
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
                                );
                              })()}
                              {selectedDatasetDetail.versions.length >= 2 && (
                                <div className="space-y-2 border-t border-[var(--color-border)] pt-2">
                                  <div className="font-semibold">
                                    {isAr ? "مقارنة الإصدارات" : "Compare Versions"}
                                  </div>
                                  <div className="flex flex-wrap items-center gap-2">
                                    <select
                                      aria-label={isAr ? "الإصدار الأول" : "Version A"}
                                      value={compareVersionA}
                                      onChange={(e) =>
                                        setCompareVersionA(
                                          e.target.value ? Number(e.target.value) : "",
                                        )
                                      }
                                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1"
                                    >
                                      <option value="">{isAr ? "اختر الإصدار أ" : "Select vA"}</option>
                                      {selectedDatasetDetail.versions.map((v) => (
                                        <option key={v.id} value={v.version_number}>
                                          v{v.version_number}
                                        </option>
                                      ))}
                                    </select>
                                    <span>vs</span>
                                    <select
                                      aria-label={isAr ? "الإصدار الثاني" : "Version B"}
                                      value={compareVersionB}
                                      onChange={(e) =>
                                        setCompareVersionB(
                                          e.target.value ? Number(e.target.value) : "",
                                        )
                                      }
                                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1"
                                    >
                                      <option value="">{isAr ? "اختر الإصدار ب" : "Select vB"}</option>
                                      {selectedDatasetDetail.versions.map((v) => (
                                        <option key={v.id} value={v.version_number}>
                                          v{v.version_number}
                                        </option>
                                      ))}
                                    </select>
                                  </div>
                                  {compareVersionA !== "" &&
                                    compareVersionB !== "" &&
                                    (() => {
                                      const vA = selectedDatasetDetail.versions.find(
                                        (v) => v.version_number === compareVersionA,
                                      );
                                      const vB = selectedDatasetDetail.versions.find(
                                        (v) => v.version_number === compareVersionB,
                                      );
                                      if (!vA || !vB) return null;
                                      const sizeDiff = (vB.byte_size ?? 0) - (vA.byte_size ?? 0);
                                      return (
                                        <div className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2">
                                          <div>
                                            {isAr ? "الفرق في الحجم:" : "Size delta:"}{" "}
                                            <strong>
                                              {sizeDiff >= 0 ? `+${sizeDiff}` : sizeDiff} bytes
                                            </strong>
                                          </div>
                                          <div>
                                            {isAr ? "تطابق المحتوى (SHA-256):" : "Checksum match:"}{" "}
                                            {vA.sha256_checksum === vB.sha256_checksum
                                              ? isAr ? "متطابق" : "Identical"
                                              : isAr ? "مختلف" : "Changed"}
                                          </div>
                                        </div>
                                      );
                                    })()}
                                </div>
                              )}
                            </div>
                          )}
                      </div>
                    );
                  })}
                </div>
              )}
            </>
          )}
        </div>
      </div>

      {selectedProjectId && isProjectWorkspaceOpen && activeSection === "workflow" && (
        <WorkflowPipelinePanel
          projectId={selectedProjectId}
          projectName={projects.find((p) => p.id === selectedProjectId)?.name}
          datasets={datasets}
          selectedDatasetId={
            activeProfile?.dataset_id ?? datasets[0]?.id ?? null
          }
          selectedDatasetName={
            activeProfile?.context.dataset_name ?? datasets[0]?.name ?? null
          }
          onSelectDataset={(dsId) => void handleExplore(dsId)}
          onAuthFailure={onAuthFailure}
          csrfToken={csrfToken}
          canMutate={canCreateOrUpload}
          onDatasetCreated={async () => {
            await loadDatasetsForProject(selectedProjectId);
            await onAuditRefresh();
          }}
          onWorkflowUpdated={async () => {
            if (activeProfile) {
              const refreshed = await getDatasetProfile(activeProfile.dataset_id);
              setActiveProfile(refreshed);
            }
            await loadDatasetsForProject(selectedProjectId);
            await onAuditRefresh();
          }}
        />
      )}

      {activeProfile &&
        (activeSection === "kpis" ||
          activeSection === "dashboards" ||
          activeSection === "reports") && (
          <div className="space-y-5">
            {(activeSection === "kpis" || activeSection === "dashboards") && (
              <KpiManagerPanel
                datasetId={activeProfile.dataset_id}
                projectId={selectedProjectId}
                columns={activeProfile.context.columns.map((c) => c.name)}
                csrfToken={csrfToken}
                canMutate={canCreateOrUpload}
                onDashboardUpdated={() => setDashboardRefreshTick((v) => v + 1)}
              />
            )}
            {(activeSection === "dashboards" || activeSection === "reports") && (
              <DatasetWorkbenchPanel
                projectId={selectedProjectId}
                datasetId={activeProfile.dataset_id}
                datasetName={activeProfile.context.dataset_name}
                canMutate={canCreateOrUpload}
                csrfToken={csrfToken}
                dashboardRefreshTick={dashboardRefreshTick}
                mode={activeSection === "reports" ? "reports" : "dashboards"}
                onAuthFailure={onAuthFailure}
                onDatasetVersionCreated={async () => {
                  await loadDatasetsForProject(selectedProjectId);
                  const refreshed = await getDatasetProfile(activeProfile.dataset_id);
                  setActiveProfile(refreshed);
                  await onAuditRefresh();
                }}
              />
            )}
          </div>
        )}
      {!activeProfile &&
        (activeSection === "results" ||
          activeSection === "kpis" ||
          activeSection === "dashboards" ||
          activeSection === "reports") && (
          <div
            data-testid="select-dataset-first-hint"
            className="flex items-center justify-between gap-3 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-muted-foreground)]"
          >
            <div className="flex items-center gap-2">
              {activeSection === "kpis" ? (
                <BarChart3 className="h-4 w-4 text-[var(--color-brand)]" />
              ) : activeSection === "dashboards" ? (
                <LayoutDashboard className="h-4 w-4 text-[var(--color-brand)]" />
              ) : (
                <FileText className="h-4 w-4 text-[var(--color-brand)]" />
              )}
              <span>
                {isAr
                  ? "اختر مجموعة بيانات واضغط (استكشاف EDA) لعرض النتائج والمؤشرات واللوحات والتقارير."
                  : "Select a dataset and click Explore (EDA) to open results, KPIs, dashboards, and reports."}
              </span>
            </div>
            <Button type="button" size="sm" variant="secondary" onClick={() => setActiveSection("datasets")}>
              {isAr ? "الانتقال إلى مجموعات البيانات" : "Go to Datasets"}
            </Button>
          </div>
        )}
    </div>
  );
}
