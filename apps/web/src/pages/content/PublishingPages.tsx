import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PublishingSwitch } from "../../components/PublishingSwitch";
import { useState } from "react";
import { Link } from "react-router";
import { ProblemDisplay } from "../../components/ProblemDisplay";
import { StateCard } from "../../components/StateCard";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { hasKey, t } from "../../i18n";
import { api, call, idempotencyKey, type Schemas } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";
import { asProblem, LoadingSkeleton, PageTitle } from "../PageView";
import { getPage } from "../registry";
import { ChannelScopeNote, usePickedChannel } from "../../components/ChannelScope";
import { GroupMenu } from "../../components/GroupMenu";

type Upload = Schemas["UploadJobOut"];
type Row = Schemas["ScheduleRowOut"];
const MOVING = ["PREFLIGHT", "SESSION_STARTED", "TRANSFERRING", "RESUMING", "WAITING_QUOTA"];
const AFTER = ["UPLOADED", "SETTING_THUMBNAIL", "SETTING_CAPTIONS", "SETTING_PLAYLIST", "POLLING_PROCESSING"];
const STEP_TONE: Record<string, "ok" | "warn" | "danger" | "neutral" | "info"> = {
  DONE: "ok",
  SKIPPED: "neutral",
  LATER: "info",
  TODO: "neutral",
  RUNNING: "info",
  RETRY: "info",
  FAILED: "danger",
  WAITING_CONSENT: "warn",
};

function fmt(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

function stateLabel(state: string): string {
  return hasKey(`uploadsPage.state.${state}`) ? t(`uploadsPage.state.${state}`) : state;
}

function studioLink(videoId: string): string {
  return `https://studio.youtube.com/video/${videoId}/edit`;
}

/** One upload: transfer progress, then the steps after it (thumbnail, captions, playlist). */
function UploadCard({ job, onChanged }: { job: Upload; onChanged: () => void }) {
  const toast = useToast();
  const pct = job.bytes_total ? Math.round((100 * job.bytes_confirmed) / job.bytes_total) : 0;
  const retry = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/uploads/{upload_id}/retry-steps", {
          params: { path: { upload_id: job.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      );
      toast(t("uploadsPage.retried"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const steps = job.steps ?? [];
  const bad = ["FAILED", "REJECTED", "PROCESSING_FAILED"].includes(job.state);
  return (
    <Card
      title={job.is_test ? t("uploadsPage.testUpload") : job.project_title || t("uploadsPage.untitled")}
      actions={
        <Badge tone={bad ? "danger" : job.state === "COMPLETED" ? "ok" : "info"}>
          {stateLabel(job.state)}
        </Badge>
      }
    >
      <div className="space-y-2 text-sm">
        <p className="text-muted">
          {t("uploadsPage.summary", {
            privacy: t(`approvalsPage.privacyOption.${job.privacy_status}`),
            when: job.publish_at ? fmt(job.publish_at) : t("approvalsPage.notScheduled"),
          })}
        </p>
        {MOVING.includes(job.state) && (
          <div>
            <div
              className="h-2 w-full overflow-hidden rounded bg-line"
              role="progressbar"
              aria-valuenow={pct}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label={t("uploadsPage.progress")}
            >
              <div className="h-full bg-accent" style={{ width: `${String(pct)}%` }} />
            </div>
            <span className="text-xs text-muted">{t("uploadsPage.percent", { n: String(pct) })}</span>
          </div>
        )}
        {AFTER.includes(job.state) && <p>{t("uploadsPage.after")}</p>}
        {steps.length > 0 && (
          <ul className="flex flex-wrap gap-2" aria-label={t("uploadsPage.steps")}>
            {steps.map((s) => (
              <li key={s.name} title={s.error ?? undefined} data-testid={`step-${s.name}`}>
                <Badge tone={STEP_TONE[s.state] ?? "neutral"}>
                  {t(`uploadsPage.step.${s.name}`)}: {t(`uploadsPage.stepState.${s.state}`)}
                </Badge>
              </li>
            ))}
          </ul>
        )}
        {steps.some((s) => s.state === "WAITING_CONSENT") && (
          <p className="text-warn-text">
            {t("uploadsPage.consent")}{" "}
            <Link className="text-accent underline" to="/channels">
              {t("uploadsPage.toChannels")}
            </Link>
          </p>
        )}
        {job.error_detail && <p className="text-danger-text">{job.error_detail}</p>}
        <div className="flex flex-wrap items-center gap-3">
          {job.youtube_video_id && (
            <a
              className="text-accent underline"
              href={studioLink(job.youtube_video_id)}
              target="_blank"
              rel="noreferrer"
            >
              {t("uploadsPage.openStudio")}
            </a>
          )}
          {!job.is_test && (
            <Link className="text-accent underline" to={`/projects/${job.project_id}/studio`}>
              {t("uploadsPage.openProject")}
            </Link>
          )}
          {job.can_retry_steps && <Button onClick={() => void retry()}>{t("uploadsPage.retry")}</Button>}
        </div>
      </div>
    </Card>
  );
}

/** Page 20 — Upload Manager (Phase 12): every upload, its transfer, and the steps after it. */
export function UploadsPage() {
  const qc = useQueryClient();
  const { channelId } = usePickedChannel();
  const query = useQuery({
    queryKey: ["uploads", channelId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/uploads", { params: { query: channelId ? { channel_id: channelId } : {} } }),
      ),
    refetchInterval: (q) =>
      (q.state.data?.items ?? []).some((u) => [...MOVING, ...AFTER].includes(u.state)) ? 4000 : false,
  });
  const rows = query.data?.items ?? [];
  return (
    <div className="space-y-4" data-testid="page-uploads">
      <GroupMenu page={getPage("uploads")} />
      <PageTitle page={getPage("uploads")}>
        <PublishingSwitch />
      </PageTitle>
      <p className="text-sm text-muted">{t("uploadsPage.hint")}</p>
      <ChannelScopeNote />
      {query.isPending && <LoadingSkeleton />}
      {query.isError && (
        <ProblemDisplay problem={asProblem(query.error)} onRetry={() => void query.refetch()} />
      )}
      {query.isSuccess && rows.length === 0 && <StateCard message={t("pages.uploads.empty")} />}
      {rows.length > 0 && (
        <ul className="space-y-3" data-testid="state-success">
          {rows.map((u) => (
            <li key={u.id} data-testid={`upload-${u.id}`}>
              <UploadCard job={u} onChanged={() => void qc.invalidateQueries({ queryKey: ["uploads"] })} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Reschedule({ row, onDone }: { row: Row; onDone: () => void }) {
  const toast = useToast();
  const [when, setWhen] = useState("");
  const id = `when-${row.upload_id}`;
  const save = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/uploads/{upload_id}/reschedule", {
          params: { path: { upload_id: row.upload_id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { publish_at: new Date(when).toISOString() },
        }),
      );
      toast(t("schedulePage.moved"));
      setWhen("");
      onDone();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label htmlFor={id} className="text-sm">
        {t("schedulePage.newTime")}
        <input
          id={id}
          type="datetime-local"
          className={`${inputCls} mt-1 block`}
          value={when}
          onChange={(e) => setWhen(e.target.value)}
        />
      </label>
      <Button disabled={!when} onClick={() => void save()}>
        {t("schedulePage.move")}
      </Button>
    </div>
  );
}

/** Page 21 — Publishing Scheduler (Phase 12 step C): scheduled, private and published videos. */
export function SchedulePage() {
  const qc = useQueryClient();
  const { channelId } = usePickedChannel();
  const query = useQuery({
    queryKey: ["schedule", channelId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/schedule", { params: { query: channelId ? { channel_id: channelId } : {} } }),
      ),
  });
  const rows = query.data ?? [];
  return (
    <div className="space-y-4" data-testid="page-schedule">
      <GroupMenu page={getPage("schedule")} />
      <PageTitle page={getPage("schedule")} />
      <p className="text-sm text-muted">{t("schedulePage.hint")}</p>
      <ChannelScopeNote />
      {query.isPending && <LoadingSkeleton />}
      {query.isError && (
        <ProblemDisplay problem={asProblem(query.error)} onRetry={() => void query.refetch()} />
      )}
      {query.isSuccess && rows.length === 0 && <StateCard message={t("pages.schedule.empty")} />}
      {rows.length > 0 && (
        <ul className="space-y-3" data-testid="state-success">
          {rows.map((r) => (
            <li key={r.upload_id} data-testid={`schedule-${r.upload_id}`}>
              <Card
                title={r.title}
                actions={
                  <Badge tone={r.project_state === "PUBLISHED" ? "ok" : "info"}>
                    {hasKey(`content.projectState.${r.project_state}`)
                      ? t(`content.projectState.${r.project_state}`)
                      : r.project_state}
                  </Badge>
                }
              >
                <div className="space-y-2 text-sm">
                  <p>
                    {t("uploadsPage.summary", {
                      privacy: t(`approvalsPage.privacyOption.${r.privacy_status}`),
                      when: r.publish_at ? fmt(r.publish_at) : t("approvalsPage.notScheduled"),
                    })}
                  </p>
                  {r.can_reschedule && (
                    <Reschedule
                      row={r}
                      onDone={() => void qc.invalidateQueries({ queryKey: ["schedule"] })}
                    />
                  )}
                  {r.youtube_video_id && (
                    <a
                      className="text-accent underline"
                      href={studioLink(r.youtube_video_id)}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {t("uploadsPage.openStudio")}
                    </a>
                  )}
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
