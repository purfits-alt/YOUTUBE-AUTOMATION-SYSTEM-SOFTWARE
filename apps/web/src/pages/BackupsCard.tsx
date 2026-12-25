import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card } from "../components/ui";
import { t } from "../i18n";
import { api, type BackupOut, call, ProblemError } from "../lib/api/client";

const inputCls = "mt-1 w-full rounded-lg border border-line bg-bg px-3 py-2";
const KEY = ["page", "settings", "backups"] as const;

const keySchema = z
  .object({
    passphrase: z.string().min(12, t("backupsCard.passphraseShort")),
    repeat: z.string(),
  })
  .refine((v) => v.passphrase === v.repeat, { message: t("backupsCard.passphraseDiffer"), path: ["repeat"] });
type KeyForm = z.infer<typeof keySchema>;

const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString("en-GB") : "—");
const mb = (bytes: number | null) => (bytes == null ? "" : `${(bytes / 1_048_576).toFixed(1)} MB`);

function statusTone(status: string): "ok" | "danger" | "info" | "neutral" {
  if (status === "OK") return "ok";
  if (status === "FAILED") return "danger";
  if (status === "RUNNING") return "info";
  return "neutral";
}

function BackupRow({ row, onTest }: { row: BackupOut; onTest: (id: string) => void }) {
  const failed = row.restore_checks.find((c) => !c.ok);
  return (
    <li className="space-y-1 py-2.5 text-sm" data-testid="backup-row">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="min-w-0">
          <span className="block truncate font-medium">{row.file_name}</span>
          <span className="text-xs text-muted">
            {when(row.started_at)} · {t(`backupsCard.label.${row.label}`)} {mb(row.size_bytes)}
          </span>
        </span>
        <span className="flex flex-wrap items-center gap-2">
          <Badge tone={statusTone(row.status)}>{t(`backupsCard.status.${row.status}`)}</Badge>
          {row.restore_ok === true && <Badge tone="ok">{t("backupsCard.testPassed")}</Badge>}
          {row.restore_ok === false && <Badge tone="danger">{t("backupsCard.testFailed")}</Badge>}
          {row.kind === "DB" && row.status === "OK" && (
            <Button onClick={() => onTest(row.id)} data-testid="backup-test">
              {t("backupsCard.test")}
            </Button>
          )}
        </span>
      </div>
      {row.error && <p className="text-xs text-danger">{row.error}</p>}
      {failed && <p className="text-xs text-danger">{failed.detail}</p>}
      {row.restore_ok === true && (
        <p className="text-xs text-muted">
          {t("backupsCard.testedOn", { when: when(row.restore_tested_at) })}{" "}
          {row.restore_checks.map((c) => c.detail).join(" ")}
        </p>
      )}
    </li>
  );
}

function KeyFile({ fingerprint, exportedAt }: { fingerprint: string | null; exportedAt: string | null }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const form = useForm<KeyForm>({
    resolver: zodResolver(keySchema),
    defaultValues: { passphrase: "", repeat: "" },
  });
  const save = form.handleSubmit(async ({ passphrase }) => {
    setBusy(true);
    try {
      const blob = await call(() =>
        api.POST("/api/v1/system/backups/key-export", { body: { passphrase }, parseAs: "blob" }),
      );
      const url = URL.createObjectURL(blob as Blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `tubeforge-key-${new Date().toISOString().slice(0, 10).replaceAll("-", "")}.tfkey`;
      a.click();
      URL.revokeObjectURL(url);
      form.reset();
      toast(t("backupsCard.keySaved"), "ok");
      await qc.invalidateQueries({ queryKey: KEY });
    } catch (e) {
      toast(e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : String(e), "danger");
    } finally {
      setBusy(false);
    }
  });
  return (
    <div className="space-y-2 rounded-lg border border-line p-3" data-testid="backup-key">
      <p className="font-medium">{t("backupsCard.keyTitle")}</p>
      <p className="text-sm text-muted">{t("backupsCard.keyHelp")}</p>
      <p className="text-sm">
        {exportedAt ? t("backupsCard.keyLast", { when: when(exportedAt) }) : t("backupsCard.keyNever")}
        {fingerprint && (
          <span className="ml-1 text-xs text-muted">({t("backupsCard.keyId", { id: fingerprint })})</span>
        )}
      </p>
      <form onSubmit={(e) => void save(e)} className="grid gap-2 sm:grid-cols-2" noValidate>
        <label className="text-sm">
          {t("backupsCard.passphrase")}
          <input
            type="password"
            autoComplete="new-password"
            className={inputCls}
            {...form.register("passphrase")}
          />
          {form.formState.errors.passphrase && (
            <span className="text-xs text-danger">{form.formState.errors.passphrase.message}</span>
          )}
        </label>
        <label className="text-sm">
          {t("backupsCard.repeat")}
          <input
            type="password"
            autoComplete="new-password"
            className={inputCls}
            {...form.register("repeat")}
          />
          {form.formState.errors.repeat && (
            <span className="text-xs text-danger">{form.formState.errors.repeat.message}</span>
          )}
        </label>
        <div className="sm:col-span-2">
          <Button type="submit" disabled={busy} data-testid="backup-key-save">
            {t("backupsCard.keySave")}
          </Button>
        </div>
      </form>
    </div>
  );
}

/** Settings › Backups (Phase 15 step A, ADR-0054): daily database backup, restore test, key file. */
export function BackupsCard() {
  const toast = useToast();
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: KEY,
    queryFn: () => call(() => api.GET("/api/v1/system/backups")),
    refetchInterval: (q) => (q.state.data?.items.some((r) => r.status === "RUNNING") ? 5000 : false),
  });
  const queued = async (run: () => Promise<{ message: string }>) => {
    try {
      const out = await run();
      toast(out.message, "ok");
      setTimeout(() => void qc.invalidateQueries({ queryKey: KEY }), 3000);
    } catch (e) {
      toast(e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : String(e), "danger");
    }
  };
  const backUp = () => void queued(() => call(() => api.POST("/api/v1/system/backups")));
  const test = (id: string) =>
    void queued(() =>
      call(() =>
        api.POST("/api/v1/system/backups/{backup_id}/restore-test", { params: { path: { backup_id: id } } }),
      ),
    );
  const data = query.data;
  return (
    <Card title={t("backupsCard.title")}>
      <div id="backups" className="space-y-3" data-testid="settings-backups">
        <p className="text-sm text-muted">{t("backupsCard.intro")}</p>
        {data && (
          <>
            <p className="text-sm" data-testid="backup-summary">
              {data.last_ok_at
                ? t("backupsCard.last", { when: when(data.last_ok_at) })
                : t("backupsCard.none")}{" "}
              {t("backupsCard.next", { when: when(data.next_daily_at) })}
            </p>
            <p className="text-xs text-muted">
              {t("backupsCard.folder", { folder: data.folder })} ·{" "}
              {t("backupsCard.keeps", { keeps: data.keeps })}
            </p>
            <Button onClick={backUp} data-testid="backup-now">
              {t("backupsCard.now")}
            </Button>
            <ul className="divide-y divide-line">
              {data.items
                .filter((r) => r.kind === "DB")
                .slice(0, 10)
                .map((r) => (
                  <BackupRow key={r.id} row={r} onTest={test} />
                ))}
            </ul>
            <KeyFile fingerprint={data.key_fingerprint} exportedAt={data.key_exported_at} />
          </>
        )}
      </div>
    </Card>
  );
}
