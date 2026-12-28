import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { JobProgress } from "../../components/JobProgress";
import { StateCard } from "../../components/StateCard";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { hasKey, t } from "../../i18n";
import { api, call, idempotencyKey, ProblemError, type Schemas } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";
import { LoadingSkeleton, PageTitle } from "../PageView";
import { getPage } from "../registry";
import { OtherChannelNote, ProjectProblem, ProjectSwitcher, useRememberProject } from "./ProjectMissing";
import { StepGuide } from "./StepGuide";
import { GroupMenu } from "../../components/GroupMenu";

type CaptionsOut = Schemas["CaptionsOut"];
type CaptionTrackOut = Schemas["CaptionTrackOut"];
type CaptionIssueOut = Schemas["CaptionIssueOut"];

interface Row {
  start: string;
  end: string;
  text: string;
}

/** 3.1 → "0:03.100"; 3725.5 → "1:02:05.500". */
export function cueStamp(seconds: number): string {
  const ms = Math.max(0, Math.round(seconds * 1000));
  const h = Math.floor(ms / 3_600_000);
  const m = Math.floor((ms % 3_600_000) / 60_000);
  const s = Math.floor((ms % 60_000) / 1000);
  const rest = `${String(s).padStart(2, "0")}.${String(ms % 1000).padStart(3, "0")}`;
  return h > 0 ? `${String(h)}:${String(m).padStart(2, "0")}:${rest}` : `${String(m)}:${rest}`;
}

/** "0:03.1", "1:02:05.500" or "3.25" → seconds; null when it is not a time. */
export function parseCueStamp(text: string): number | null {
  const parts = text.trim().replace(",", ".").split(":");
  if (parts.length > 3 || parts.some((p) => p === "")) return null;
  const last = parts.pop() ?? "";
  if (!/^\d+(\.\d{1,3})?$/.test(last) || parts.some((p) => !/^\d+$/.test(p))) return null;
  return parts.reduce((total, n) => total * 60 + Number(n), 0) * 60 + Number(last);
}

const toRows = (track: CaptionTrackOut): Row[] =>
  track.cues.map((c) => ({ start: cueStamp(c.start_s), end: cueStamp(c.end_s), text: c.text }));

function SyncBadge({ track }: { track: CaptionTrackOut }) {
  const status = track.sync?.status ?? "NOT_MEASURED";
  const tone = status === "PASS" ? "ok" : status === "FAIL" ? "danger" : "neutral";
  return (
    <Badge tone={tone}>{t(`captionsPage.sync.${status}`, { ms: track.sync?.max_offset_ms ?? 0 })}</Badge>
  );
}

function TrackCard({
  data,
  track,
  onSaved,
}: {
  data: CaptionsOut;
  track: CaptionTrackOut;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [rows, setRows] = useState<Row[]>(() => toRows(track));
  const [errors, setErrors] = useState<CaptionIssueOut[]>([]);
  useEffect(() => {
    setRows(toRows(track));
    setErrors([]);
  }, [track]);
  const editable = data.editable;
  const issues = [...errors, ...track.issues];
  const late = new Map((track.sync?.failed ?? []).filter((f) => f.cue > 0).map((f) => [f.cue, f.message]));
  const set = (i: number, patch: Partial<Row>) =>
    setRows((all) => all.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const save = async () => {
    const cues = rows.map((r) => ({
      start_s: parseCueStamp(r.start) ?? -1,
      end_s: parseCueStamp(r.end) ?? -1,
      text: r.text,
    }));
    const bad = cues.findIndex((c) => c.start_s < 0 || c.end_s < 0);
    if (bad >= 0) {
      setErrors([{ cue: bad + 1, level: "ERROR", code: "TIME", message: t("captionsPage.badTime") }]);
      return;
    }
    try {
      await call(() =>
        api.PUT("/api/v1/captions/{caption_id}", {
          params: { path: { caption_id: track.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { base_version: track.version, cues },
        }),
      );
      setErrors([]);
      toast(t("captionsPage.saved"));
      onSaved();
    } catch (e) {
      if (e instanceof ProblemError && e.problem.code === "CAPTION_RULES") {
        setErrors(
          (e.problem.errors ?? []).map((x) => ({
            cue: Number(x.field.replace("cue.", "")) || 0,
            level: "ERROR",
            code: "RULE",
            message: x.message,
          })),
        );
      }
      toast(problemText(e), "danger");
    }
  };
  const review = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/captions/{caption_id}/review", {
          params: { path: { caption_id: track.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { base_version: track.version },
        }),
      );
      toast(t("captionsPage.reviewedToast"));
      onSaved();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const language = hasKey(`captionsPage.language.${track.language}`)
    ? t(`captionsPage.language.${track.language}`)
    : track.language;
  return (
    <Card title={t("captionsPage.trackTitle", { language })}>
      <div className="space-y-3 text-sm" data-testid={`track-${track.language}`}>
        <div className="flex flex-wrap items-center gap-2">
          <SyncBadge track={track} />
          <Badge tone={track.owner_reviewed ? "ok" : track.needs_review ? "warn" : "neutral"}>
            {track.owner_reviewed
              ? t("captionsPage.reviewed")
              : track.needs_review
                ? t("captionsPage.mustReview")
                : t("captionsPage.notReviewed")}
          </Badge>
          {track.stale && <Badge tone="warn">{t("captionsPage.stale")}</Badge>}
          <span className="text-xs text-muted">
            {t("captionsPage.version", { v: track.version, by: t(`captionsPage.method.${track.method}`) })}
          </span>
          <span className="ms-auto flex gap-3">
            <a className="text-accent underline" href={track.srt_url} download>
              {t("captionsPage.downloadSrt")}
            </a>
            <a className="text-accent underline" href={track.vtt_url} download>
              {t("captionsPage.downloadVtt")}
            </a>
          </span>
        </div>
        {track.sync && track.sync.failed.length > 0 && (
          <div className="rounded-lg bg-danger-soft px-3 py-2 text-danger-text" data-testid="sync-failed">
            <p className="font-medium">{t("captionsPage.syncFailed", { ms: track.sync.tolerance_ms })}</p>
            <ul className="list-disc ps-5">
              {track.sync.failed.map((f) => (
                <li key={`${String(f.cue)}-${f.code}-${String(f.scene)}`}>
                  {f.cue > 0 ? t("captionsPage.cueN", { n: f.cue }) + ": " : ""}
                  {f.message}
                </li>
              ))}
            </ul>
          </div>
        )}
        {track.sync?.status === "NOT_MEASURED" && (
          <p className="text-xs text-muted">{t("captionsPage.notMeasured")}</p>
        )}
        <p className="text-xs text-muted">
          {t("captionsPage.rules", {
            line: data.limits.line_max,
            lines: data.limits.lines_max,
            ms: data.limits.sync_tolerance_ms,
          })}
        </p>
        <ol className="space-y-2" data-testid="cue-list">
          {rows.map((r, i) => {
            const n = i + 1;
            const mine = issues.filter((x) => x.cue === n);
            const flagged = late.has(n) || mine.some((x) => x.level === "ERROR");
            return (
              <li
                key={i}
                data-testid={`cue-${String(n)}`}
                className={`rounded-lg border p-2 ${flagged ? "border-danger bg-danger-soft" : "border-line"}`}
              >
                <div className="flex flex-wrap items-start gap-2">
                  <span className="w-8 pt-2 text-xs text-muted">{n}</span>
                  <input
                    className={`${inputCls} mt-0 w-28 font-mono`}
                    value={r.start}
                    disabled={!editable}
                    aria-label={t("captionsPage.start", { n })}
                    onChange={(e) => set(i, { start: e.target.value })}
                  />
                  <input
                    className={`${inputCls} mt-0 w-28 font-mono`}
                    value={r.end}
                    disabled={!editable}
                    aria-label={t("captionsPage.end", { n })}
                    onChange={(e) => set(i, { end: e.target.value })}
                  />
                  <textarea
                    className={`${inputCls} mt-0 min-h-14 min-w-48 flex-1`}
                    value={r.text}
                    dir={track.rtl ? "rtl" : "auto"}
                    rows={2}
                    disabled={!editable}
                    aria-label={t("captionsPage.text", { n })}
                    onChange={(e) => set(i, { text: e.target.value })}
                  />
                  {editable && (
                    <span className="flex gap-1">
                      <Button
                        onClick={() =>
                          setRows((all) => [
                            ...all.slice(0, i + 1),
                            { start: r.end, end: r.end, text: "" },
                            ...all.slice(i + 1),
                          ])
                        }
                      >
                        {t("captionsPage.addAfter")}
                      </Button>
                      <Button onClick={() => setRows((all) => all.filter((_x, j) => j !== i))}>
                        {t("captionsPage.remove")}
                      </Button>
                    </span>
                  )}
                </div>
                {(mine.length > 0 || late.has(n)) && (
                  <ul className="mt-1 space-y-1 ps-10 text-xs">
                    {late.has(n) && (
                      <li className="flex items-start gap-2">
                        <Badge tone="danger">{t("captionsPage.timing")}</Badge>
                        <span>{late.get(n)}</span>
                      </li>
                    )}
                    {mine.map((x) => (
                      <li key={x.code} className="flex items-start gap-2">
                        <Badge tone={x.level === "ERROR" ? "danger" : "warn"}>
                          {t(`seoPage.level.${x.level}`)}
                        </Badge>
                        <span>{x.message}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            );
          })}
        </ol>
        {issues
          .filter((x) => x.cue === 0)
          .map((x) => (
            <p key={x.code} className="text-xs text-danger-text">
              {x.message}
            </p>
          ))}
        {editable && (
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" onClick={() => void save()}>
              {t("captionsPage.save")}
            </Button>
            {!track.owner_reviewed && (
              <Button onClick={() => void review()} data-testid="mark-reviewed">
                {t("captionsPage.markReviewed")}
              </Button>
            )}
            <span className="text-xs text-muted">{t("captionsPage.saveHint")}</span>
          </div>
        )}
      </div>
    </Card>
  );
}

/** Page 18 — Caption & Subtitle Manager (Phase 10 step C): A20 captions from the script, timed on the
 * voice, checked against it (200 ms); the owner edits, reads and downloads them. */
export function CaptionsPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: ["captions", id],
    queryFn: () =>
      call(() => api.GET("/api/v1/projects/{project_id}/captions", { params: { path: { project_id: id } } })),
    refetchInterval: (q) =>
      q.state.data?.job && ["QUEUED", "RUNNING"].includes(q.state.data.job.status) ? 3000 : false,
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["captions", id] });
  const generate = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/captions/generate", {
          params: { path: { project_id: id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { languages: [] },
        }),
      );
      toast(t("captionsPage.queued"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const data = query.data;
  const projectChannel = useRememberProject(id, Boolean(data));
  const running = Boolean(data?.job && ["QUEUED", "RUNNING"].includes(data.job.status));
  return (
    <div className="space-y-4" data-testid="page-captions">
      <GroupMenu page={getPage("captions")} projectId={id} />
      <PageTitle page={getPage("captions")} />
      <ProjectSwitcher id={id} page="captions" />
      <StepGuide id={id} />
      <OtherChannelNote projectChannel={projectChannel} />
      {query.isPending && <LoadingSkeleton />}
      {query.isError && (
        <ProjectProblem page="captions" id={id} error={query.error} onRetry={() => void query.refetch()} />
      )}
      {data && (
        <>
          <section
            aria-label={t("storyboardPage.summary")}
            data-testid="project-header"
            className="tf-card flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface p-4 text-sm"
          >
            <span className="font-semibold" dir="auto">
              {data.working_title}
            </span>
            <Badge tone="neutral">
              {hasKey(`content.projectState.${data.project_state}`)
                ? t(`content.projectState.${data.project_state}`)
                : data.project_state}
            </Badge>
            <span className="ms-auto flex flex-wrap gap-3">
              <Link className="text-accent underline" to={`/projects/${id}/thumbnails`}>
                {t("seoPage.toThumbnails")}
              </Link>
              <Link className="text-accent underline" to={`/projects/${id}/seo`}>
                {t("thumbnailsPage.toSeo")}
              </Link>
            </span>
          </section>
          {data.job && <JobProgress job={data.job} />}
          {data.why_not && (
            <p className="rounded-lg bg-info-soft px-3 py-2 text-sm text-info-text">{data.why_not}</p>
          )}
          {data.can_generate && (
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <Button variant="primary" disabled={running} onClick={() => void generate()}>
                {data.tracks.length > 0 ? t("captionsPage.again") : t("captionsPage.generate")}
              </Button>
              <span className="text-xs text-muted">{t("captionsPage.generateHint")}</span>
            </div>
          )}
          {data.tracks.length > 0 ? (
            <div className="space-y-4" data-testid="state-success">
              {data.tracks.map((track) => (
                <TrackCard key={track.id} data={data} track={track} onSaved={refresh} />
              ))}
            </div>
          ) : (
            <StateCard message={running ? t("captionsPage.making") : t("pages.captions.empty")} />
          )}
        </>
      )}
    </div>
  );
}
