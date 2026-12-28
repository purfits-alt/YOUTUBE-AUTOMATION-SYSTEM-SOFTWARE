import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card } from "../components/ui";
import { t } from "../i18n";
import { api, type BackupOut, type BackupsOut, call, type FoundOut, ProblemError } from "../lib/api/client";
import { useFold } from "../components/Fold";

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

/** A section that opens and closes (owner request 2026-12-26: "add the folding buttons"). */
function Fold({
  title,
  testId,
  open,
  count,
  children,
}: {
  title: string;
  testId: string;
  open: boolean;
  count?: number;
  children: ReactNode;
}) {
  return (
    <details className="group rounded-lg border border-line" open={open} data-testid={testId}>
      <summary className="flex cursor-pointer select-none items-center justify-between gap-2 px-3 py-2 font-medium">
        <span>
          {title}
          {count !== undefined && <span className="ml-1.5 text-xs text-muted">({count})</span>}
        </span>
        <span aria-hidden className="text-muted transition group-open:rotate-180">
          ▾
        </span>
      </summary>
      <div className="space-y-2 px-3 pb-3">{children}</div>
    </details>
  );
}

const keepSchema = z.object({ keep: z.string() });
type KeepFormValues = z.infer<typeof keepSchema>;

function KeepNewest({ data }: { data: BackupsOut }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const form = useForm<KeepFormValues>({
    resolver: zodResolver(keepSchema),
    values: { keep: data.keep == null ? "" : String(data.keep) },
  });
  const save = form.handleSubmit(async ({ keep }) => {
    setBusy(true);
    try {
      const out = await call(() =>
        api.PUT("/api/v1/system/backups/keep", { body: { keep: keep ? Number(keep) : null } }),
      );
      toast(out.message, "ok");
      await qc.invalidateQueries({ queryKey: KEY });
    } catch (e) {
      toast(e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : String(e), "danger");
    } finally {
      setBusy(false);
    }
  });
  return (
    <Fold title={t("backupsCard.keepTitle")} testId="backup-keep" open={false}>
      <p className="text-sm text-muted">{t("backupsCard.keepHelp")}</p>
      <form onSubmit={(e) => void save(e)} className="flex flex-wrap items-end gap-2" noValidate>
        <label className="text-sm">
          {t("backupsCard.keepLabel")}
          <select className={inputCls} data-testid="backup-keep-select" {...form.register("keep")}>
            <option value="">{t("backupsCard.keepAll")}</option>
            {data.keep_choices.map((n) => (
              <option key={n} value={String(n)}>
                {t("backupsCard.keepN", { n })}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" disabled={busy} data-testid="backup-keep-save">
          {t("backupsCard.keepSave")}
        </Button>
      </form>
    </Fold>
  );
}

const folderSchema = z.object({ folder: z.string().max(400), copy_folder: z.string().max(400) });
type FolderForm = z.infer<typeof folderSchema>;

function Command({ text, testId }: { text: string; testId: string }) {
  const toast = useToast();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      toast(t("backupsCard.copied"), "ok");
    } catch {
      toast(t("backupsCard.copyFailed"), "danger");
    }
  };
  return (
    <span className="flex flex-wrap items-center gap-2">
      <code className="min-w-0 break-all rounded bg-bg px-2 py-1 text-xs" data-testid={testId}>
        {text}
      </code>
      <Button onClick={() => void copy()}>{t("backupsCard.copy")}</Button>
    </span>
  );
}

function BackupRow({
  row,
  onTest,
  onDelete,
}: {
  row: BackupOut;
  onTest: (id: string, source: "main" | "copy") => void;
  onDelete: (row: BackupOut) => void;
}) {
  const failed = row.restore_checks.find((c) => !c.ok);
  const usable = row.kind === "DB" && row.status === "OK";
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
          {usable && (
            <Button onClick={() => onTest(row.id, "main")} data-testid="backup-test">
              {t("backupsCard.test")}
            </Button>
          )}
          {usable && row.copy_path && (
            <Button onClick={() => onTest(row.id, "copy")} data-testid="backup-test-copy">
              {t("backupsCard.testCopy")}
            </Button>
          )}
          {(usable || row.status === "FAILED") && (
            <Button variant="ghost" onClick={() => onDelete(row)} data-testid="backup-delete">
              {t("backupsCard.delete")}
            </Button>
          )}
        </span>
      </div>
      {usable && (
        <p className="text-xs text-muted" data-testid="backup-where">
          {t("backupsCard.savedIn", { path: row.path })}
          {row.copy_path && ` · ${t("backupsCard.copyIn", { path: row.copy_path })}`}
        </p>
      )}
      {row.copy_error && <p className="text-xs text-danger">{row.copy_error}</p>}
      {row.error && <p className="text-xs text-danger">{row.error}</p>}
      {failed && <p className="text-xs text-danger">{failed.detail}</p>}
      {row.restore_ok === true && (
        <p className="text-xs text-muted">
          {t("backupsCard.testedOn", { when: when(row.restore_tested_at) })}{" "}
          {row.restore_checks.map((c) => c.detail).join(" ")}
        </p>
      )}
      {row.restore_command && (
        <details className="text-xs" data-testid="backup-restore-how">
          <summary className="cursor-pointer text-muted">{t("backupsCard.howRestore")}</summary>
          <div className="mt-1 space-y-1.5">
            <p>{t("backupsCard.howRestoreHelp")}</p>
            <p className="font-medium">{t("backupsCard.fromMain")}</p>
            <Command text={row.restore_command} testId="backup-restore-command" />
            {row.copy_restore_command && (
              <>
                <p className="font-medium">{t("backupsCard.fromCopy")}</p>
                <Command text={row.copy_restore_command} testId="backup-restore-command-copy" />
              </>
            )}
            <p className="text-muted">{t("backupsCard.newPc")}</p>
          </div>
        </details>
      )}
    </li>
  );
}

function Folders({ data }: { data: BackupsOut }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const form = useForm<FolderForm>({
    resolver: zodResolver(folderSchema),
    values: { folder: data.folder_is_default ? "" : data.folder, copy_folder: data.copy_folder ?? "" },
  });
  const save = form.handleSubmit(async (v) => {
    setBusy(true);
    try {
      const out = await call(() =>
        api.PUT("/api/v1/system/backups/folders", {
          body: { folder: v.folder.trim() || null, copy_folder: v.copy_folder.trim() || null },
        }),
      );
      toast(out.message, "ok");
      await qc.invalidateQueries({ queryKey: KEY });
    } catch (e) {
      toast(e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : String(e), "danger");
    } finally {
      setBusy(false);
    }
  });
  return (
    <Fold title={t("backupsCard.foldersTitle")} testId="backup-folders" open={false}>
      <p className="text-sm text-muted">{t("backupsCard.foldersHelp")}</p>
      <p className="text-sm">
        {t("backupsCard.folderNow", { folder: data.folder })}{" "}
        {!data.folder_connected && <Badge tone="danger">{t("backupsCard.notConnected")}</Badge>}
      </p>
      <p className="text-sm">
        {data.copy_folder ? t("backupsCard.copyNow", { folder: data.copy_folder }) : t("backupsCard.copyOff")}{" "}
        {data.copy_folder_connected === false && <Badge tone="danger">{t("backupsCard.notConnected")}</Badge>}
      </p>
      <form onSubmit={(e) => void save(e)} className="grid gap-2 sm:grid-cols-2" noValidate>
        <label className="text-sm">
          {t("backupsCard.mainLabel")}
          <input
            className={inputCls}
            placeholder={data.default_folder}
            data-testid="backup-folder-input"
            {...form.register("folder")}
          />
          <span className="text-xs text-muted">{t("backupsCard.mainHint")}</span>
        </label>
        <label className="text-sm">
          {t("backupsCard.copyLabel")}
          <input
            className={inputCls}
            placeholder="E:\\TubeForge backups"
            data-testid="backup-copy-input"
            {...form.register("copy_folder")}
          />
          <span className="text-xs text-muted">{t("backupsCard.copyHint")}</span>
        </label>
        <div className="sm:col-span-2">
          <Button type="submit" disabled={busy} data-testid="backup-folders-save">
            {t("backupsCard.foldersSave")}
          </Button>
        </div>
      </form>
    </Fold>
  );
}

function FoundFiles({ found, onAdd }: { found: FoundOut[]; onAdd: (f: FoundOut) => void }) {
  if (found.length === 0) return null;
  return (
    <Fold title={t("backupsCard.foundTitle")} testId="backup-found" open={false} count={found.length}>
      <p className="text-sm text-muted">{t("backupsCard.foundHelp")}</p>
      <ul className="divide-y divide-line">
        {found.map((f) => (
          <li key={f.path} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span className="min-w-0">
              <span className="block truncate font-medium">{f.file_name}</span>
              <span className="text-xs text-muted">
                {t(f.source === "copy" ? "backupsCard.inCopy" : "backupsCard.inMain")} · {when(f.modified_at)}{" "}
                · {mb(f.size_bytes)}
              </span>
            </span>
            <Button onClick={() => onAdd(f)} data-testid="backup-found-test">
              {t("backupsCard.foundTest")}
            </Button>
          </li>
        ))}
      </ul>
    </Fold>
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
    <Fold title={t("backupsCard.keyTitle")} testId="backup-key" open={!exportedAt}>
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
    </Fold>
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
  const test = (id: string, source: "main" | "copy") =>
    void queued(() =>
      call(() =>
        api.POST("/api/v1/system/backups/{backup_id}/restore-test", {
          params: { path: { backup_id: id }, query: { source } },
        }),
      ),
    );
  const addFound = (f: FoundOut) =>
    void queued(() =>
      call(() =>
        api.POST("/api/v1/system/backups/found", { body: { source: f.source, file_name: f.file_name } }),
      ),
    );
  const [deleting, setDeleting] = useState<BackupOut | null>(null);
  const remove = async () => {
    if (!deleting) return;
    try {
      const out = await call(() =>
        api.DELETE("/api/v1/system/backups/{backup_id}", { params: { path: { backup_id: deleting.id } } }),
      );
      toast(out.message, "ok");
      await qc.invalidateQueries({ queryKey: KEY });
    } catch (e) {
      toast(e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : String(e), "danger");
    } finally {
      setDeleting(null);
    }
  };
  const data = query.data;
  const rows = data?.items.filter((r) => r.kind === "DB") ?? [];
  const fold = useFold(rows);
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
              {data.keep
                ? t("backupsCard.keepsNewest", { n: data.keep })
                : t("backupsCard.keeps", { keeps: data.keeps })}
            </p>
            <Button onClick={backUp} data-testid="backup-now">
              {t("backupsCard.now")}
            </Button>
            <Fold title={t("backupsCard.listTitle")} testId="backup-list" open count={rows.length}>
              <ul className="divide-y divide-line">
                {fold.shown.map((r) => (
                  <BackupRow key={r.id} row={r} onTest={test} onDelete={setDeleting} />
                ))}
              </ul>
              {fold.toggle}
            </Fold>
            <FoundFiles found={data.found} onAdd={addFound} />
            <KeepNewest data={data} />
            <Folders data={data} />
            <KeyFile fingerprint={data.key_fingerprint} exportedAt={data.key_exported_at} />
          </>
        )}
      </div>
      <ConfirmDialog
        open={deleting !== null}
        title={t("backupsCard.deleteTitle")}
        body={t("backupsCard.deleteBody", { file: deleting?.file_name ?? "" })}
        confirmLabel={t("backupsCard.delete")}
        danger
        onConfirm={remove}
        onClose={() => setDeleting(null)}
        testId="backup-delete-dialog"
      />
    </Card>
  );
}
