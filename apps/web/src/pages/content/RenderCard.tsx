import { useState } from "react";
import { Link } from "react-router";
import { Badge, Button, type Tone } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, idempotencyKey, type QualityOut, type RenderOut } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";
import { useToast } from "../../components/Toasts";
import { ConfirmDialog } from "../../components/ConfirmDialog";

export const RENDER_TONE: Record<string, Tone> = {
  QUEUED: "info",
  WAITING_RESOURCES: "warn",
  RUNNING: "info",
  SEGMENT_DONE: "info",
  CONCATENATING: "info",
  QC_CHECK: "info",
  RETRYING: "warn",
  SUCCEEDED: "ok",
  QC_FAILED: "danger",
  FAILED: "danger",
  CANCELLED: "neutral",
};
const SEVERITY_TONE: Record<string, Tone> = { INFO: "info", WARNING: "warn", CRITICAL: "danger" };
export const ACTIVE = [
  "QUEUED",
  "WAITING_RESOURCES",
  "RUNNING",
  "SEGMENT_DONE",
  "CONCATENATING",
  "QC_CHECK",
  "RETRYING",
];
const MIN_REASON = 20;

type Command = RenderOut["allowed_commands"][number];

/** A23's quality report: what was found, how to fix it, and (for warnings) accept it with a reason. */
export function QualityReport({
  render,
  quality,
  onChanged,
}: {
  render: RenderOut;
  quality: QualityOut;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const shown = quality.findings.filter((f) => f.severity !== "INFO");
  const accept = async () => {
    setBusy(true);
    try {
      await call(() =>
        api.POST("/api/v1/renders/{render_id}/override", {
          params: { path: { render_id: render.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { reason: reason.trim() },
        }),
      );
      toast(t("renders.accepted"));
      setReason("");
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-3 space-y-2 text-sm" data-testid={`quality-${render.id}`}>
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{t("renders.quality")}</span>
        <Badge tone={quality.result === "PASSED" ? "ok" : quality.result === "WARNING" ? "warn" : "danger"}>
          {t(`renders.result.${quality.result}`)}
        </Badge>
        <span className="text-muted">{t("renders.score", { score: quality.score.toFixed(0) })}</span>
      </p>
      {shown.length === 0 ? (
        <p className="text-muted">{t("renders.noFindings")}</p>
      ) : (
        <ul className="space-y-2">
          {shown.map((f) => (
            <li key={f.code} className="rounded-lg border border-line p-2" data-testid={`finding-${f.code}`}>
              <p className="flex flex-wrap items-center gap-2">
                <Badge tone={SEVERITY_TONE[f.severity] ?? "neutral"}>
                  {t(`renders.severity.${f.severity}`)}
                </Badge>
                <span className="font-medium">{f.message}</span>
              </p>
              <p className="mt-1 text-xs text-muted">{f.evidence}</p>
              <p className="mt-1 text-xs">
                {t("renders.fix")}: {f.remediation}
              </p>
            </li>
          ))}
        </ul>
      )}
      {quality.overrides.map((o) => (
        <p key={o.id} className="text-xs">
          <Badge tone="info">{t("renders.overridden")}</Badge> <span dir="auto">{o.reason}</span>
        </p>
      ))}
      {render.state === "QC_FAILED" && !quality.can_override && quality.override_blocked && (
        <p className="text-xs text-muted">{quality.override_blocked}</p>
      )}
      {quality.can_override && (
        <div className="rounded-lg border border-line p-3">
          <label className="block text-sm font-medium" htmlFor={`reason-${render.id}`}>
            {t("renders.acceptLabel")}
          </label>
          <textarea
            id={`reason-${render.id}`}
            className={inputCls}
            rows={2}
            maxLength={1000}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder={t("renders.acceptPlaceholder")}
          />
          <p className="mt-1 text-xs text-muted">
            {t("renders.acceptHint", {
              n: String(MIN_REASON - reason.trim().length > 0 ? MIN_REASON - reason.trim().length : 0),
            })}
          </p>
          <Button
            className="mt-2"
            variant="primary"
            disabled={busy || reason.trim().length < MIN_REASON}
            onClick={() => void accept()}
          >
            {t("renders.accept")}
          </Button>
        </div>
      )}
    </div>
  );
}

/** One render: kind, state, scene progress, the video, actions and (final videos) the quality report. */
export function RenderCard({
  render,
  onChanged,
  showProject = false,
}: {
  render: RenderOut;
  onChanged: () => void;
  showProject?: boolean;
}) {
  const toast = useToast();
  const command = async (cmd: Command) => {
    try {
      await call(() =>
        api.POST("/api/v1/renders/{render_id}/commands/{cmd}", {
          params: { path: { render_id: render.id, cmd } },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      );
      toast(t(`renders.done.${cmd}`));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const [confirming, setConfirming] = useState(false);
  const remove = async () => {
    try {
      const out = await call(() =>
        api.DELETE("/api/v1/renders/{render_id}", { params: { path: { render_id: render.id } } }),
      );
      toast(t("renders.deleted", { mb: (out.freed_bytes / 1e6).toFixed(0) }));
      setConfirming(false);
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const active = ACTIVE.includes(render.state);
  const pct = render.segments_total ? Math.round((100 * render.segments_done) / render.segments_total) : 0;
  return (
    <article
      className="tf-card rounded-xl border border-line bg-surface p-4"
      data-testid={`render-${render.id}`}
      aria-label={t(`renders.kind.${render.kind}`)}
    >
      <header className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-semibold">{t(`renders.kind.${render.kind}`)}</span>
        <Badge tone={RENDER_TONE[render.state] ?? "neutral"}>{t(`renders.state.${render.state}`)}</Badge>
        {render.timeline_version !== null && (
          <span className="text-muted">{t("renders.cut", { n: String(render.timeline_version) })}</span>
        )}
        <span className="text-muted">
          {render.width}×{render.height}
        </span>
        {render.editor_name && (
          <Badge tone="info">{t("renders.editedIn", { app: render.editor_name })}</Badge>
        )}
        {render.is_master && <Badge tone="ok">{t("renders.master")}</Badge>}
        {showProject && (
          <Link className="text-accent underline" to={`/projects/${render.project_id}/studio`} dir="auto">
            {render.project_title}
          </Link>
        )}
        <span className="ms-auto flex flex-wrap gap-2">
          {render.allowed_commands.map((c) => (
            <Button
              key={c}
              variant={c === "start-now" ? "primary" : "secondary"}
              onClick={() => void command(c)}
            >
              {t(`renders.cmd.${c}`)}
            </Button>
          ))}
          {render.can_delete && (
            <Button variant="danger" onClick={() => setConfirming(true)} data-testid={`delete-${render.id}`}>
              {t("renders.delete")}
            </Button>
          )}
        </span>
      </header>
      {active && (
        <div className="mt-2">
          <div
            className="h-2 w-full overflow-hidden rounded bg-surface-2"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
            aria-label={t("renders.progress")}
          >
            <div className="h-full bg-accent" style={{ width: `${String(pct)}%` }} />
          </div>
          <p className="mt-1 text-xs text-muted">
            {t("renders.scenes", {
              done: String(render.segments_done),
              total: String(render.segments_total),
            })}
          </p>
        </div>
      )}
      {render.error_detail && (
        <p
          className={`mt-2 text-sm ${render.state === "WAITING_RESOURCES" ? "text-warn-text" : "text-danger-text"}`}
        >
          {render.error_detail}
        </p>
      )}
      {render.video_url && (
        <video
          className="mt-3 w-full max-w-2xl rounded-lg bg-black"
          controls
          preload="metadata"
          src={render.video_url}
          aria-label={t(`renders.player.${render.kind}`)}
        />
      )}
      {render.quality && <QualityReport render={render} quality={render.quality} onChanged={onChanged} />}
      <ConfirmDialog
        open={confirming}
        title={t("renders.deleteTitle")}
        body={t("renders.deleteBody")}
        confirmLabel={t("renders.delete")}
        danger
        onConfirm={remove}
        onClose={() => setConfirming(false)}
        testId={`confirm-delete-${render.id}`}
      />
    </article>
  );
}
