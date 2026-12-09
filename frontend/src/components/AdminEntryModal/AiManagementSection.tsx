import { Cpu, KeyRound, Plus } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  addAdminAiKey,
  type AdminAiModelEntry,
  type AdminAiStatusPayload,
  type AdminAiUsageSummary,
  type AdminGroqKeyStatus,
  deleteAdminAiKey,
  fetchAdminAiKeys,
  fetchAdminAiModels,
  fetchAdminAiStatus,
  fetchAdminAiUsage,
  replaceAdminAiKey,
  testAdminAiKey,
  toggleAdminAiKey,
  updateAdminAiModel,
  updateAdminAiRouting,
} from "@/services/authClient";

export function AiManagementSection({
  csrfToken,
  view = "all",
}: {
  csrfToken: string;
  view?: "all" | "keys" | "models" | "routing";
}) {
  const { t } = useTranslation("common");
  const [status, setStatus] = useState<AdminAiStatusPayload | null>(null);
  const [keys, setKeys] = useState<AdminGroqKeyStatus[]>([]);
  const [models, setModels] = useState<AdminAiModelEntry[]>([]);
  const [usage, setUsage] = useState<AdminAiUsageSummary | null>(null);
  const [newKeyInput, setNewKeyInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [keyActionMsg, setKeyActionMsg] = useState<string | null>(null);
  const [fallbackModelId, setFallbackModelId] = useState<string>("");
  const [timeoutSecs, setTimeoutSecs] = useState<number>(60);
  const [maxRetries, setMaxRetries] = useState<number>(2);

  const loadAll = useCallback(async () => {
    const [st, ks, ms, us] = await Promise.all([
      fetchAdminAiStatus(),
      fetchAdminAiKeys(),
      fetchAdminAiModels(),
      fetchAdminAiUsage(),
    ]);
    setStatus(st);
    setKeys(ks);
    setModels(ms);
    setUsage(us);
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleAddKey = async (e: FormEvent) => {
    e.preventDefault();
    const raw = newKeyInput.trim();
    if (!raw) return;
    setBusy(true);
    setNewKeyInput(""); // Immediately clear secret from component state
    try {
      await addAdminAiKey(raw, csrfToken);
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  if (!status) return null;

  return (
    <div className="mt-4 space-y-3 border-t border-[var(--color-border)] pt-3 text-xs" data-testid="admin-ai-management">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-[var(--color-foreground-heading)]">
          <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{t("adminEntry.aiHeading")}</span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Badge tone={status.connection_status === "configured" ? "positive" : "warning"}>
            {status.active_provider.toUpperCase()} — {status.connection_status}
          </Badge>
          <Badge tone="neutral">{status.routing_mode}</Badge>
        </div>
      </div>

      {usage && (
        <div className="grid grid-cols-2 gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-2 sm:grid-cols-4">
          <div>
            <div className="text-[var(--color-muted-foreground)]">{t("adminEntry.aiRequests")}</div>
            <div className="tabular-figures font-semibold">{usage.total_requests}</div>
          </div>
          <div>
            <div className="text-[var(--color-muted-foreground)]">{t("adminEntry.aiFallbacks")}</div>
            <div className="tabular-figures font-semibold">{usage.fallback_count}</div>
          </div>
          <div>
            <div className="text-[var(--color-muted-foreground)]">{t("adminEntry.aiTokens")}</div>
            <div className="tabular-figures font-semibold">{usage.total_tokens}</div>
          </div>
          <div>
            <div className="text-[var(--color-muted-foreground)]">{t("adminEntry.aiLatency")}</div>
            <div className="tabular-figures font-semibold">{usage.avg_latency_ms} ms</div>
          </div>
        </div>
      )}

      {/* Masked API Key Management */}
      {(view === "all" || view === "keys") && (
      <div className="space-y-1.5">
        <div className="flex items-center gap-1.5 font-semibold">
          <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{t("adminEntry.aiKeysHeading")} ({keys.length})</span>
        </div>
        <form onSubmit={(e) => void handleAddKey(e)} className="flex gap-2">
          <input
            type="password"
            value={newKeyInput}
            onChange={(e) => setNewKeyInput(e.target.value)}
            placeholder={t("adminEntry.aiKeyPlaceholder")}
            className="min-w-0 flex-1 rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
            autoComplete="off"
          />
          <Button type="submit" size="sm" variant="secondary" disabled={busy}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t("adminEntry.aiAddKey")}</span>
          </Button>
        </form>
        {keys.map((k) => (
          <div key={k.key_id} className="flex items-center justify-between rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2 py-1">
            <span>
              <strong>{k.key_id}</strong> ({k.masked_hint})
            </span>
            <div className="flex items-center gap-1.5">
              <Badge tone={k.healthy ? "positive" : "warning"}>
                {k.healthy ? "healthy" : `cooldown ${k.cooldown_remaining_seconds}s`}
              </Badge>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  void testAdminAiKey(k.key_id, csrfToken)
                    .then((res) => {
                      setKeyActionMsg(`${k.key_id}: ${res.detail}`);
                      return loadAll();
                    })
                    .finally(() => setBusy(false));
                }}
              >
                Test
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => {
                  const replacement = newKeyInput.trim();
                  if (!replacement) {
                    setKeyActionMsg("Enter the new API key in the input box above, then click Replace.");
                    return;
                  }
                  setNewKeyInput("");
                  setBusy(true);
                  void replaceAdminAiKey(k.key_id, replacement, csrfToken)
                    .then(() => {
                      setKeyActionMsg(`${k.key_id} replaced.`);
                      return loadAll();
                    })
                    .finally(() => setBusy(false));
                }}
              >
                Replace
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => void toggleAdminAiKey(k.key_id, !k.active, csrfToken).then(loadAll)}
              >
                {k.active ? t("adminEntry.lockAction") : t("adminEntry.activateAction")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="danger"
                disabled={busy}
                onClick={() => void deleteAdminAiKey(k.key_id, csrfToken).then(loadAll)}
              >
                Delete
              </Button>
            </div>
          </div>
        ))}
        {keyActionMsg && (
          <div className="rounded bg-[var(--color-surface-muted)] px-2 py-1 text-[11px] text-[var(--color-text-secondary)]">
            {keyActionMsg}
          </div>
        )}
      </div>
      )}

      {/* Routing & Fallback Policy Controls */}
      {(view === "all" || view === "routing") && (
      <div className="space-y-1.5 border-t border-[var(--color-border)] pt-2">
        <div className="font-semibold">Routing & Fallback Policy</div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={fallbackModelId}
            onChange={(e) => setFallbackModelId(e.target.value)}
            aria-label="Fallback model"
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
          >
            <option value="">Select fallback model...</option>
            {models.map((m) => (
              <option key={m.model_id} value={m.model_id}>
                {m.display_name}
              </option>
            ))}
          </select>
          <input
            type="number"
            min={5}
            max={300}
            value={timeoutSecs}
            onChange={(e) => setTimeoutSecs(Number(e.target.value))}
            aria-label="Timeout seconds"
            className="w-20 rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
          />
          <input
            type="number"
            min={0}
            max={5}
            value={maxRetries}
            onChange={(e) => setMaxRetries(Number(e.target.value))}
            aria-label="Max retries"
            className="w-16 rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
          />
          <Button
            type="button"
            size="sm"
            variant="secondary"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              void updateAdminAiRouting(
                {
                  fallback_model_id: fallbackModelId || undefined,
                  request_timeout_seconds: timeoutSecs,
                  max_retries: maxRetries,
                },
                csrfToken,
              )
                .then(() => setKeyActionMsg("Routing policy updated."))
                .finally(() => setBusy(false));
            }}
          >
            Save Routing
          </Button>
        </div>
      </div>
      )}

      {/* Model Catalog */}
      {(view === "all" || view === "models") && (
      <div className="space-y-1.5">
        <div className="font-semibold">{t("adminEntry.aiModelsHeading")} ({models.length})</div>
        {models.map((m) => (
          <div key={m.model_id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2 py-1">
            <div>
              <span className="font-medium">{m.display_name}</span>{" "}
              {status.default_model === m.model_id && <Badge tone="positive">Default</Badge>}
            </div>
            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() =>
                  void updateAdminAiModel(m.model_id, { enabled: !m.enabled }, csrfToken).then(loadAll)
                }
              >
                {m.enabled ? "Disable" : "Enable"}
              </Button>
              {status.default_model !== m.model_id && m.enabled && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={busy}
                  onClick={() =>
                    void updateAdminAiModel(m.model_id, { set_as_default: true }, csrfToken).then(loadAll)
                  }
                >
                  Set Default
                </Button>
              )}
            </div>
          </div>
        ))}
      </div>
      )}
    </div>
  );
}
