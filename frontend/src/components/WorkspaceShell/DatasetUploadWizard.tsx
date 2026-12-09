import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileSpreadsheet,
  Sparkles,
  Upload,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/services/authClient";
import {
  completeDatasetUpload,
  computeFileSha256Hex,
  type DatasetDetailItem,
  type DatasetProfileResponse,
  type DatasetSummaryItem,
  detectUploadFileDescriptor,
  type FileDetectionResult,
  inferUploadFileDescriptor,
  initDatasetUpload,
  profileDataset,
  type UploadSourceType,
  updateDatasetMetadata,
  uploadFileToPresignedUrl,
} from "@/services/datasetClient";

interface DatasetUploadWizardProps {
  projectId: string;
  csrfToken: string;
  existingDatasets: DatasetSummaryItem[];
  onCompleted: (detail: DatasetDetailItem, profile: DatasetProfileResponse | null) => Promise<void> | void;
  onCancel?: () => void;
  onAuthFailure: (err: unknown) => void;
}

interface WorksheetMeta {
  name: string;
  max_row?: number | null;
  max_column?: number | null;
}

interface CsvInXlsxRecoveryState {
  detected: boolean;
  confirmedAsCsv: boolean;
  delimiter: "," | ";" | "\t" | "|";
  encoding: "utf-8" | "windows-1256" | "iso-8859-1";
  rawBytes: ArrayBuffer;
  previewRows: string[][];
}

function parsePreviewCsvRows(text: string, delimiter: string, maxRows = 6): string[][] {
  const lines = text
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .split("\n")
    .filter((line) => line.trim().length > 0)
    .slice(0, maxRows);
  return lines.map((line) => {
    const cells: string[] = [];
    let current = "";
    let inQuotes = false;
    for (let i = 0; i < line.length; i += 1) {
      const ch = line[i];
      if (ch === '"') {
        if (inQuotes && line[i + 1] === '"') {
          current += '"';
          i += 1;
        } else {
          inQuotes = !inQuotes;
        }
      } else if (ch === delimiter && !inQuotes) {
        cells.push(current.trim());
        current = "";
      } else {
        current += ch;
      }
    }
    cells.push(current.trim());
    return cells;
  });
}

function detectDelimiterFromText(text: string): "," | ";" | "\t" | "|" {
  const firstLine = text.split(/\r?\n/, 1)[0] ?? "";
  const candidates: Array<"," | ";" | "\t" | "|"> = [",", ";", "\t", "|"];
  let best: "," | ";" | "\t" | "|" = ",";
  let bestCount = 0;
  for (const delim of candidates) {
    const count = firstLine.split(delim).length - 1;
    if (count > bestCount) {
      bestCount = count;
      best = delim;
    }
  }
  return best;
}

function decodePreviewBuffer(buffer: ArrayBuffer, encoding: "utf-8" | "windows-1256" | "iso-8859-1"): string {
  const bytes = new Uint8Array(buffer);
  try {
    return new TextDecoder(encoding).decode(bytes);
  } catch {
    try {
      return new TextDecoder("utf-8").decode(bytes);
    } catch {
      let text = "";
      for (let i = 0; i < bytes.length; i += 1) {
        text += String.fromCharCode(bytes[i]);
      }
      return text;
    }
  }
}

async function readBlobBuffer(blob: Blob): Promise<ArrayBuffer> {
  if (typeof FileReader !== "undefined") {
    try {
      return await new Promise<ArrayBuffer>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve((reader.result as ArrayBuffer) ?? new ArrayBuffer(0));
        reader.onerror = () => reject(reader.error ?? new Error("Failed to read file"));
        reader.readAsArrayBuffer(blob);
      });
    } catch {
      // Fall through
    }
  }
  if (typeof blob.arrayBuffer === "function") {
    return blob.arrayBuffer();
  }
  return new Response(blob).arrayBuffer();
}

export function DatasetUploadWizard({
  projectId,
  csrfToken,
  existingDatasets,
  onCompleted,
  onCancel,
  onAuthFailure,
}: DatasetUploadWizardProps) {
  const { i18n } = useTranslation();
  const isAr = i18n.language === "ar";

  const [step, setStep] = useState<1 | 2 | 3 | 4 | 5>(1);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [datasetName, setDatasetName] = useState("");
  const [targetDatasetId, setTargetDatasetId] = useState("");
  const [uploadProgress, setUploadProgress] = useState(0);
  const [isWorking, setIsWorking] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [uploadedDetail, setUploadedDetail] = useState<DatasetDetailItem | null>(null);
  const [worksheets, setWorksheets] = useState<WorksheetMeta[]>([]);
  const [selectedWorksheet, setSelectedWorksheet] = useState<string>("");
  const [previewProfile, setPreviewProfile] = useState<DatasetProfileResponse | null>(null);

  const [description, setDescription] = useState("");
  const [analysisInstructions, setAnalysisInstructions] = useState("");
  const [targetColumn, setTargetColumn] = useState("");
  const [csvInXlsx, setCsvInXlsx] = useState<CsvInXlsxRecoveryState | null>(null);
  const [fileDetection, setFileDetection] = useState<FileDetectionResult | null>(null);
  const [manualSourceType, setManualSourceType] = useState<UploadSourceType | "">("");

  const formatErr = (err: unknown): string => {
    if (err instanceof ApiError) return err.message;
    if (err instanceof Error) return err.message;
    return isAr ? "حدث خطأ أثناء معالجة الملف." : "An error occurred while processing the dataset.";
  };

  const detectedDescriptor = selectedFile ? inferUploadFileDescriptor(selectedFile) : null;

  const inspectFileMismatch = async (file: File) => {
    if (!file.name.toLowerCase().endsWith(".xlsx")) return;
    try {
      const sampleSlice = file.slice(0, Math.min(file.size, 8192));
      const buffer = await readBlobBuffer(sampleSlice);
      const bytes = new Uint8Array(buffer);
      // OOXML .xlsx is a ZIP archive starting with PK\x03\x04 (or PK\x05\x06)
      const isZip =
        bytes.length >= 4 &&
        bytes[0] === 0x50 &&
        bytes[1] === 0x4b &&
        (bytes[2] === 0x03 || bytes[2] === 0x05);
      if (isZip) return;

      const nulCount = bytes.reduce((acc, b) => (b === 0 ? acc + 1 : acc), 0);
      if (nulCount > 2) return;

      const sampleText = decodePreviewBuffer(buffer, "utf-8");
      const looksTabularText =
        sampleText.includes("\n") ||
        sampleText.includes(",") ||
        sampleText.includes(";") ||
        sampleText.includes("\t");
      if (!looksTabularText) return;

      const fullBuffer = await readBlobBuffer(file);
      const detectedDelimiter = detectDelimiterFromText(sampleText);
      const previewRows = parsePreviewCsvRows(sampleText, detectedDelimiter);
      setCsvInXlsx({
        detected: true,
        confirmedAsCsv: false,
        delimiter: detectedDelimiter,
        encoding: "utf-8",
        rawBytes: fullBuffer,
        previewRows,
      });
    } catch {
      // Fallback: let server validation inspect bytes if browser File slice/decode isn't available
    }
  };

  const handleFileChange = (file: File | null) => {
    setSelectedFile(file);
    setErrorMsg(null);
    setCsvInXlsx(null);
    setFileDetection(null);
    setManualSourceType("");
    if (file && !datasetName.trim()) {
      const base = file.name.replace(/\.[^.]+$/, "");
      setDatasetName(base);
    }
    if (file) {
      void inspectFileMismatch(file);
      void detectUploadFileDescriptor(file).then((det) => {
        setFileDetection(det);
      });
    }
  };

  const handleCsvRecoveryOptionChange = (
    nextEncoding: "utf-8" | "windows-1256" | "iso-8859-1",
    nextDelimiter: "," | ";" | "\t" | "|",
  ) => {
    if (!csvInXlsx) return;
    const sample = decodePreviewBuffer(csvInXlsx.rawBytes.slice(0, 8192), nextEncoding);
    const previewRows = parsePreviewCsvRows(sample, nextDelimiter);
    setCsvInXlsx({
      ...csvInXlsx,
      encoding: nextEncoding,
      delimiter: nextDelimiter,
      previewRows,
    });
  };

  const handleConfirmImportAsCsv = async () => {
    if (!selectedFile || !csvInXlsx || isWorking) return;
    const decoded = decodePreviewBuffer(csvInXlsx.rawBytes, csvInXlsx.encoding);
    const normalizedCsvText =
      csvInXlsx.delimiter === ","
        ? decoded
        : parsePreviewCsvRows(decoded, csvInXlsx.delimiter, Number.MAX_SAFE_INTEGER)
            .map((row) =>
              row
                .map((cell) =>
                  /[",\n]/.test(cell) ? `"${cell.replace(/"/g, '""')}"` : cell,
                )
                .join(","),
            )
            .join("\n");
    const csvFilename = selectedFile.name.replace(/\.xlsx$/i, ".csv");
    const convertedFile = new File([normalizedCsvText], csvFilename, { type: "text/csv" });
    setSelectedFile(convertedFile);
    setCsvInXlsx({ ...csvInXlsx, confirmedAsCsv: true });
    await executeStep1Upload(convertedFile, "csv", "text/csv");
  };

  const handleStep1Upload = async () => {
    if (!selectedFile || isWorking) return;
    if (csvInXlsx?.detected && !csvInXlsx.confirmedAsCsv) {
      setErrorMsg(
        isAr
          ? "هذا الملف محفوظ بامتداد .xlsx ولكنه نص CSV. يرجى تأكيد الاستيراد كملف CSV أدناه أو اختيار ملف Excel صالح."
          : "This file has an .xlsx extension but contains plain CSV text. Please confirm importing as CSV below or select another file.",
      );
      return;
    }
    if (selectedFile.name.toLowerCase().endsWith(".xls")) {
      setErrorMsg(
        isAr
          ? "ملفات .xls القديمة غير مدعومة؛ يرجى حفظ الملف بصيغة .xlsx وإعادة المحاولة."
          : "Legacy .xls files are not supported; please save as .xlsx and re-upload.",
      );
      return;
    }
    if (fileDetection?.corruptedReason && !manualSourceType) {
      setErrorMsg(fileDetection.corruptedReason);
      return;
    }
    const inferred = inferUploadFileDescriptor(selectedFile);
    const sourceType =
      manualSourceType || fileDetection?.sourceType || inferred.sourceType;
    const contentType =
      manualSourceType
        ? inferred.contentType
        : (fileDetection?.contentType || inferred.contentType);
    if (!sourceType) {
      setErrorMsg(
        isAr
          ? "صيغة الملف غير مدعومة. الصيغ المدعومة: CSV, XLSX, Parquet, JSON."
          : "Unsupported file format. Supported formats: CSV, XLSX, Parquet, JSON.",
      );
      return;
    }
    if (selectedFile.size <= 0) {
      setErrorMsg(isAr ? "الملف المحدد فارغ." : "Selected file is empty.");
      return;
    }
    await executeStep1Upload(selectedFile, sourceType, contentType);
  };

  const executeStep1Upload = async (
    fileToUpload: File,
    sourceType: "csv" | "xlsx" | "parquet" | "json",
    contentType: string,
  ) => {
    setIsWorking(true);
    setErrorMsg(null);
    setUploadProgress(0);
    try {
      const sha256Hex = await computeFileSha256Hex(fileToUpload);
      const initRes = await initDatasetUpload(
        projectId,
        {
          name: datasetName.trim() || fileToUpload.name,
          source_type: sourceType,
          original_filename: fileToUpload.name,
          content_type: contentType,
          byte_size: fileToUpload.size,
          dataset_id: targetDatasetId || null,
        },
        csrfToken,
      );
      await uploadFileToPresignedUrl(
        initRes.upload_url,
        fileToUpload,
        initRes.required_headers,
        (pct) => setUploadProgress(pct),
      );
      const detail = await completeDatasetUpload(
        initRes.dataset_id,
        initRes.upload_id,
        sha256Hex,
        csrfToken,
      );
      setUploadedDetail(detail);

      const latestVersion =
        detail.versions.find((v) => v.version_number === detail.current_version_number) ??
        detail.versions[detail.versions.length - 1];
      const rawSheets = (latestVersion?.metadata_snapshot?.worksheets ?? []) as WorksheetMeta[];
      setWorksheets(Array.isArray(rawSheets) ? rawSheets : []);
      if (Array.isArray(rawSheets) && rawSheets.length > 0) {
        setSelectedWorksheet(rawSheets[0].name);
      } else {
        setSelectedWorksheet("");
      }
      setStep(2);
    } catch (err) {
      onAuthFailure(err);
      setErrorMsg(formatErr(err));
    } finally {
      setIsWorking(false);
    }
  };

  const handleStep2ToPreview = async () => {
    if (!uploadedDetail || isWorking) return;
    setIsWorking(true);
    setErrorMsg(null);
    try {
      let currentDetail = uploadedDetail;
      if (uploadedDetail.source_type === "xlsx" && selectedWorksheet) {
        currentDetail = await updateDatasetMetadata(
          uploadedDetail.id,
          { selected_worksheet: selectedWorksheet },
          csrfToken,
        );
        setUploadedDetail(currentDetail);
      }
      const profiled = await profileDataset(
        currentDetail.id,
        currentDetail.current_version_number ?? undefined,
        csrfToken,
      );
      setPreviewProfile(profiled);
      setStep(3);
    } catch (err) {
      onAuthFailure(err);
      setErrorMsg(formatErr(err));
    } finally {
      setIsWorking(false);
    }
  };

  const handleStep5Save = async () => {
    if (!uploadedDetail || isWorking) return;
    setIsWorking(true);
    setErrorMsg(null);
    try {
      const updated = await updateDatasetMetadata(
        uploadedDetail.id,
        {
          description: description.trim() || null,
          analysis_instructions: analysisInstructions.trim() || null,
          target_column: targetColumn || null,
          selected_worksheet:
            uploadedDetail.source_type === "xlsx" && selectedWorksheet ? selectedWorksheet : null,
        },
        csrfToken,
      );
      await onCompleted(updated, previewProfile);
      setSelectedFile(null);
      setDatasetName("");
      setTargetDatasetId("");
      setUploadedDetail(null);
      setPreviewProfile(null);
      setDescription("");
      setAnalysisInstructions("");
      setTargetColumn("");
      setStep(1);
    } catch (err) {
      onAuthFailure(err);
      setErrorMsg(formatErr(err));
    } finally {
      setIsWorking(false);
    }
  };

  const stepsMeta = [
    { num: 1, en: "Upload", ar: "الرفع" },
    { num: 2, en: "Worksheet", ar: "ورقة العمل" },
    { num: 3, en: "Preview", ar: "المعاينة" },
    { num: 4, en: "Metadata", ar: "البيانات الوصفية" },
    { num: 5, en: "Review", ar: "المراجعة" },
  ] as const;

  const previewColumns = previewProfile?.context.columns ?? [];
  const previewRows = previewProfile?.context.masked_sample_rows ?? [];

  return (
    <div
      data-testid="dataset-upload-wizard"
      className="space-y-4 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)] pb-3">
        <div className="flex items-center gap-2">
          <Upload className="h-4 w-4 text-[var(--color-brand)]" />
          <h3 className="text-sm font-semibold">
            {isAr ? "معالج رفع وإعداد البيانات" : "Guided Dataset Upload Wizard"}
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {stepsMeta.map((s) => (
            <Badge
              key={s.num}
              tone={step === s.num ? "positive" : step > s.num ? "neutral" : "neutral"}
            >
              {s.num}. {isAr ? s.ar : s.en}
            </Badge>
          ))}
        </div>
      </div>

      {errorMsg && (
        <div
          role="alert"
          data-testid="wizard-error-banner"
          className="flex items-center gap-2 rounded-[var(--radius-control)] border border-[var(--color-danger)]/40 bg-[var(--color-danger-soft)] px-3 py-2 text-xs text-[var(--color-danger)]"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {step === 1 && (
        <div className="space-y-3" data-testid="wizard-step-1">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">
                {isAr ? "اسم مجموعة البيانات" : "Dataset name"}
              </label>
              <input
                type="text"
                value={datasetName}
                onChange={(e) => setDatasetName(e.target.value)}
                placeholder={isAr ? "مثال: مبيعات الربع الرابع" : "e.g. Q4 Sales"}
                data-testid="wizard-dataset-name"
                className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">
                {isAr ? "إنشاء جديد أو تحديث إصدار" : "New dataset or version update"}
              </label>
              <select
                value={targetDatasetId}
                onChange={(e) => setTargetDatasetId(e.target.value)}
                data-testid="wizard-target-dataset"
                className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-sm"
              >
                <option value="">{isAr ? "مجموعة بيانات جديدة" : "Create new dataset"}</option>
                {existingDatasets
                  .filter((d) => d.status !== "archived")
                  .map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name} (v{d.current_version_number ?? 1})
                    </option>
                  ))}
              </select>
            </div>
          </div>

          <div className="rounded-[var(--radius-control)] border border-dashed border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 p-4">
            <input
              type="file"
              accept=".csv,.xlsx,.parquet,.json"
              data-testid="wizard-file-input"
              onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
              className="block w-full text-xs"
            />
            <p className="mt-2 text-xs text-[var(--color-muted-foreground)]">
              {isAr
                ? "الصيغ المدعومة: CSV, XLSX (OOXML), Parquet, JSON."
                : "Supported formats: CSV, XLSX (OOXML), Parquet, JSON."}
            </p>
            {selectedFile && (
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                <Badge tone="neutral">{selectedFile.name}</Badge>
                <Badge tone="neutral">{(selectedFile.size / 1024).toFixed(1)} KB</Badge>
                <Badge tone={detectedDescriptor?.sourceType ? "positive" : "danger"}>
                  {detectedDescriptor?.sourceType?.toUpperCase() ?? "UNSUPPORTED"}
                </Badge>
              </div>
            )}
          </div>

          {selectedFile && fileDetection && (
            <div
              data-testid="auto-file-detection-banner"
              className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3 text-xs space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-[var(--color-foreground-heading)]">
                    {isAr ? "الكشف التلقائي عن الصيغة:" : "Detected Format:"}
                  </span>
                  <Badge tone={fileDetection.corruptedReason ? "danger" : fileDetection.extensionMismatch ? "warning" : "positive"}>
                    {fileDetection.sourceType
                      ? fileDetection.sourceType.toUpperCase()
                      : isAr
                        ? "غير محدد"
                        : "Unknown"}
                  </Badge>
                  {fileDetection.extensionMismatch && fileDetection.extensionType && (
                    <span className="text-[var(--color-warning)]">
                      {isAr
                        ? `الامتداد (.${fileDetection.extensionType}) يختلف عن المحتوى الفعلي (${fileDetection.sourceType?.toUpperCase()}).`
                        : `Extension (.${fileDetection.extensionType}) differs from actual content (${fileDetection.sourceType?.toUpperCase()}).`}
                    </span>
                  )}
                </div>
                {(fileDetection.ambiguous || !fileDetection.sourceType || fileDetection.extensionMismatch) && (
                  <label className="flex items-center gap-1.5">
                    <span className="text-[var(--color-muted-foreground)]">
                      {isAr ? "تحديد يدوي:" : "Manual format:"}
                    </span>
                    <select
                      data-testid="manual-file-format-select"
                      value={manualSourceType || fileDetection.sourceType || ""}
                      onChange={(e) => setManualSourceType(e.target.value as UploadSourceType | "")}
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                    >
                      <option value="">{isAr ? "تلقائي" : "Auto"}</option>
                      <option value="csv">CSV</option>
                      <option value="xlsx">XLSX</option>
                      <option value="json">JSON</option>
                      <option value="parquet">Parquet</option>
                    </select>
                  </label>
                )}
              </div>
              {fileDetection.corruptedReason && (
                <p className="text-[var(--color-danger)]">{fileDetection.corruptedReason}</p>
              )}
            </div>
          )}

          {csvInXlsx?.detected && !csvInXlsx.confirmedAsCsv && (
            <div
              data-testid="csv-in-xlsx-confirm-banner"
              className="space-y-3 rounded-[var(--radius-control)] border border-[var(--color-warning)]/50 bg-[var(--color-warning-soft)] p-3 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="space-y-0.5">
                  <div className="font-semibold text-[var(--color-foreground-heading)]">
                    {isAr
                      ? "تم اكتشاف محتوى CSV نصي داخل ملف بامتداد .xlsx"
                      : "Plain CSV Text Detected Inside .xlsx File"}
                  </div>
                  <p className="text-[var(--color-muted-foreground)]">
                    {isAr
                      ? "هذا الملف يستخدم امتداد .xlsx، لكنه يحتوي على نص CSV وليس أرشيف Excel حقيقي. يمكنك مراجعة المعاينة وتأكيد الاستيراد كملف CSV."
                      : "This file uses an .xlsx extension, but its internal content is plain CSV text rather than a ZIP/OOXML Excel workbook. Review the preview and confirm importing it as CSV."}
                  </p>
                </div>
                <Badge tone="warning">CSV-in-XLSX</Badge>
              </div>

              <div className="flex flex-wrap items-end gap-3">
                <label className="space-y-1">
                  <span className="block font-medium">{isAr ? "الترميز" : "Encoding"}</span>
                  <select
                    data-testid="csv-in-xlsx-encoding-select"
                    value={csvInXlsx.encoding}
                    onChange={(e) =>
                      handleCsvRecoveryOptionChange(
                        e.target.value as "utf-8" | "windows-1256" | "iso-8859-1",
                        csvInXlsx.delimiter,
                      )
                    }
                    className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                  >
                    <option value="utf-8">UTF-8</option>
                    <option value="windows-1256">Windows-1256 (Arabic)</option>
                    <option value="iso-8859-1">ISO-8859-1 (Latin-1)</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="block font-medium">{isAr ? "الفاصل" : "Delimiter"}</span>
                  <select
                    data-testid="csv-in-xlsx-delimiter-select"
                    value={csvInXlsx.delimiter}
                    onChange={(e) =>
                      handleCsvRecoveryOptionChange(
                        csvInXlsx.encoding,
                        e.target.value as "," | ";" | "\t" | "|",
                      )
                    }
                    className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                  >
                    <option value=",">Comma (,)</option>
                    <option value=";">Semicolon (;)</option>
                    <option value={"\t"}>Tab (\t)</option>
                    <option value="|">Pipe (|)</option>
                  </select>
                </label>
              </div>

              {csvInXlsx.previewRows.length > 0 && (
                <div
                  data-testid="csv-in-xlsx-preview-table"
                  className="max-h-40 overflow-auto rounded border border-[var(--color-border)] bg-[var(--color-surface)]"
                >
                  <table className="w-full text-start text-[11px]">
                    <thead className="bg-[var(--color-surface-muted)] font-semibold">
                      <tr>
                        {csvInXlsx.previewRows[0].map((col, idx) => (
                          <th key={idx} className="border-b border-[var(--color-border)] px-2 py-1 text-start">
                            {col || `col_${idx + 1}`}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {csvInXlsx.previewRows.slice(1).map((row, rIdx) => (
                        <tr key={rIdx} className="border-b border-[var(--color-border)] last:border-0">
                          {row.map((cell, cIdx) => (
                            <td key={cIdx} className="px-2 py-1">
                              {cell}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="primary"
                  disabled={isWorking}
                  data-testid="confirm-import-as-csv-btn"
                  onClick={() => void handleConfirmImportAsCsv()}
                >
                  {isAr ? "تأكيد والاستيراد كملف CSV" : "Confirm & Import as CSV"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={isWorking}
                  onClick={() => handleFileChange(null)}
                >
                  {isAr ? "إلغاء واختيار ملف آخر" : "Choose Another File"}
                </Button>
              </div>
            </div>
          )}

          {isWorking && (
            <div className="space-y-1">
              <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--color-surface-muted)]">
                <div
                  className="h-full bg-[var(--color-brand)] transition-all"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
              <p className="text-xs text-[var(--color-muted-foreground)]">{uploadProgress}%</p>
            </div>
          )}

          <div className="flex justify-end gap-2">
            {onCancel && (
              <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
                {isAr ? "إلغاء" : "Cancel"}
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              disabled={!selectedFile || isWorking}
              data-testid="wizard-upload-next-btn"
              onClick={() => void handleStep1Upload()}
            >
              {isWorking
                ? isAr ? "جارٍ الرفع والتحقق..." : "Uploading & validating..."
                : isAr ? "رفع والتحقق" : "Upload & Validate"}
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      )}

      {step === 2 && uploadedDetail && (
        <div className="space-y-3" data-testid="wizard-step-2">
          {uploadedDetail.source_type === "xlsx" && worksheets.length > 0 ? (
            <div className="space-y-2">
              <div className="flex items-center gap-2 text-xs font-medium">
                <FileSpreadsheet className="h-4 w-4 text-[var(--color-brand)]" />
                <span>
                  {isAr
                    ? "اختر ورقة العمل من ملف Excel:"
                    : "Select the XLSX worksheet to preview & analyze:"}
                </span>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {worksheets.map((ws) => (
                  <button
                    key={ws.name}
                    type="button"
                    data-testid={`wizard-sheet-${ws.name}`}
                    onClick={() => setSelectedWorksheet(ws.name)}
                    className={`rounded-[var(--radius-control)] border p-2.5 text-start text-xs transition-colors ${
                      selectedWorksheet === ws.name
                        ? "border-[var(--color-brand)] bg-[var(--color-brand-soft)] font-semibold"
                        : "border-[var(--color-border)] bg-[var(--color-surface)]"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span>{ws.name}</span>
                      {ws.max_row != null && (
                        <Badge tone="neutral">
                          {ws.max_row} × {ws.max_column ?? "?"}
                        </Badge>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-xs text-[var(--color-muted-foreground)]">
              {isAr
                ? `تم التحقق من الملف بصيغة ${uploadedDetail.source_type.toUpperCase()} بنجاح.`
                : `${uploadedDetail.source_type.toUpperCase()} file validated successfully. Proceed to data preview.`}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              size="sm"
              disabled={isWorking}
              data-testid="wizard-preview-btn"
              onClick={() => void handleStep2ToPreview()}
            >
              {isWorking
                ? isAr ? "جارٍ تحميل المعاينة..." : "Loading preview..."
                : isAr ? "معاينة البيانات" : "Load Preview"}
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      )}

      {step === 3 && previewProfile && (
        <div className="space-y-3" data-testid="wizard-step-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge tone="positive">
              {isAr
                ? `${previewProfile.context.row_count} صف`
                : `${previewProfile.context.row_count} rows`}
            </Badge>
            <Badge tone="neutral">
              {isAr
                ? `${previewProfile.context.column_count} عمود`
                : `${previewProfile.context.column_count} columns`}
            </Badge>
          </div>
          {previewRows.length > 0 && (
            <div className="max-h-60 overflow-auto rounded-[var(--radius-control)] border border-[var(--color-border)]">
              <table className="w-full border-collapse text-start text-xs">
                <thead className="bg-[var(--color-surface-muted)]">
                  <tr>
                    {previewColumns.slice(0, 8).map((c) => (
                      <th key={c.name} className="border-b border-[var(--color-border)] px-2 py-1.5 font-medium">
                        {c.name} <span className="text-[10px] opacity-70">({c.semantic_kind})</span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {previewRows.slice(0, 8).map((row, idx) => (
                    <tr key={idx} className="border-b border-[var(--color-border)]/60">
                      {previewColumns.slice(0, 8).map((c) => (
                        <td key={c.name} className="max-w-[160px] truncate px-2 py-1">
                          {row[c.name] == null ? "—" : String(row[c.name])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="flex justify-between">
            <Button type="button" variant="ghost" size="sm" onClick={() => setStep(2)}>
              <ChevronLeft className="h-3.5 w-3.5" />
              {isAr ? "السابق" : "Back"}
            </Button>
            <Button type="button" size="sm" data-testid="wizard-to-metadata-btn" onClick={() => setStep(4)}>
              {isAr ? "إعداد البيانات الوصفية" : "Configure Metadata"}
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      )}

      {step === 4 && (
        <div className="space-y-3" data-testid="wizard-step-4">
          <div>
            <label className="mb-1 block text-xs font-medium">
              {isAr ? "وصف مجموعة البيانات" : "Dataset description"}
            </label>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={isAr ? "ماذا تمثل هذه البيانات؟" : "Describe what this dataset represents..."}
              data-testid="wizard-description-input"
              className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">
              {isAr ? "تعليمات التحليل الخاصة" : "Special analysis instructions"}
            </label>
            <textarea
              rows={2}
              value={analysisInstructions}
              onChange={(e) => setAnalysisInstructions(e.target.value)}
              placeholder={
                isAr
                  ? "مثال: ركز على الإيرادات الشهرية واستبعد الصفوف التجريبية"
                  : "e.g., Focus on monthly churn drivers and flag outliers"
              }
              data-testid="wizard-instructions-input"
              className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">
              {isAr ? "المتغير المستهدف (اختياري)" : "Target column (optional)"}
            </label>
            <select
              value={targetColumn}
              onChange={(e) => setTargetColumn(e.target.value)}
              data-testid="wizard-target-column-select"
              className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-xs"
            >
              <option value="">{isAr ? "بدون متغير مستهدف" : "None (unsupervised exploration)"}</option>
              {previewColumns.map((col) => (
                <option key={col.name} value={col.name}>
                  {col.name} ({col.semantic_kind})
                </option>
              ))}
            </select>
          </div>
          <div className="flex justify-between">
            <Button type="button" variant="ghost" size="sm" onClick={() => setStep(3)}>
              <ChevronLeft className="h-3.5 w-3.5" />
              {isAr ? "السابق" : "Back"}
            </Button>
            <Button type="button" size="sm" data-testid="wizard-to-review-btn" onClick={() => setStep(5)}>
              {isAr ? "مراجعة وحفظ" : "Review & Save"}
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      )}

      {step === 5 && uploadedDetail && (
        <div className="space-y-3" data-testid="wizard-step-5">
          <div className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 p-3 text-xs space-y-1.5">
            <div className="flex flex-wrap items-center gap-2 font-semibold">
              <Sparkles className="h-4 w-4 text-[var(--color-brand)]" />
              <span>{uploadedDetail.name}</span>
              <Badge tone="positive">v{uploadedDetail.current_version_number ?? 1}</Badge>
              <Badge tone="neutral">
                {targetDatasetId
                  ? isAr
                    ? "تحديث بإصدار جديد"
                    : "New Version on Existing Dataset"
                  : isAr
                    ? "إنشاء مجموعة بيانات جديدة"
                    : "Create New Dataset"}
              </Badge>
            </div>
            {selectedFile && (
              <p>
                <strong>{isAr ? "الملف المحدد:" : "Selected File:"}</strong> {selectedFile.name}{" "}
                ({detectedDescriptor?.sourceType?.toUpperCase() ?? uploadedDetail.source_type.toUpperCase()})
              </p>
            )}
            <p>
              <strong>{isAr ? "التحقق:" : "Validation:"}</strong>{" "}
              {isAr
                ? "تم التحقق من صيغة الملف وبصمة SHA-256 بنجاح."
                : "File format integrity and SHA-256 checksum verified."}
            </p>
            {selectedWorksheet && (
              <p>
                <strong>{isAr ? "ورقة العمل:" : "Worksheet:"}</strong> {selectedWorksheet}
              </p>
            )}
            {targetColumn && (
              <p>
                <strong>{isAr ? "المتغير المستهدف:" : "Target column:"}</strong> {targetColumn}
              </p>
            )}
            {description && (
              <p>
                <strong>{isAr ? "الوصف:" : "Description:"}</strong> {description}
              </p>
            )}
            {analysisInstructions && (
              <p>
                <strong>{isAr ? "تعليمات التحليل:" : "Instructions:"}</strong> {analysisInstructions}
              </p>
            )}
          </div>
          <div className="flex justify-between">
            <Button type="button" variant="ghost" size="sm" onClick={() => setStep(4)}>
              <ChevronLeft className="h-3.5 w-3.5" />
              {isAr ? "السابق" : "Back"}
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={isWorking}
              data-testid="wizard-save-finish-btn"
              onClick={() => void handleStep5Save()}
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              {isWorking
                ? isAr ? "جارٍ الحفظ..." : "Saving..."
                : isAr ? "حفظ وإنهاء" : "Save & Finish"}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
