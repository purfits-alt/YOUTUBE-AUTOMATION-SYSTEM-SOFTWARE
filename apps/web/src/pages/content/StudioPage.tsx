import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { JobProgress } from "../../components/JobProgress";
import { StateCard } from "../../components/StateCard";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { hasKey, t } from "../../i18n";
import { api, call, idempotencyKey, type TimelineOut, type TimelineSceneOut } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";
import { LoadingSkeleton, PageTitle } from "../PageView";
import { getPage } from "../registry";
import { OtherChannelNote, ProjectProblem, ProjectSwitcher, useRememberProject } from "./ProjectMissing";
import { StepGuide } from "./StepGuide";
import { ExternalEditPanel } from "./ExternalEdit";
import { ACTIVE, RenderCard } from "./RenderCard";
import { GroupMenu } from "../../components/GroupMenu";

const TRANSITIONS = ["cut", "fade", "dissolve", "wipeleft", "slideleft"] as const;
const MOTIONS = ["none", "zoom_in", "zoom_out", "pan_left", "pan_right"] as const;
type Transition = (typeof TRANSITIONS)[number];
type Motion = (typeof MOTIONS)[number];
type ProjectCommand =
  | "approve-cut"
  | "request-cut-changes"
  | "redo-voice"
  | "retry"
  | "choose-fix-path"
  | "reopen-cut"
  | "start-upload";
const SHOWN: ProjectCommand[] = [
  "approve-cut",
  "request-cut-changes",
  "redo-voice",
  "retry",
  "choose-fix-path",
  "reopen-cut",
  "start-upload",
];

/** Captions drawn on the picture? (lane 4 of the Timeline JSON, gap G7) */
function burnedIn(timeline: TimelineOut["timeline"]): boolean {
  const tracks = (timeline?.tracks ?? []) as { burn_in?: boolean }[];
  return Boolean(tracks[4]?.burn_in);
}

function secs(s: number): string {
  return `${s.toFixed(1)} s`;
}

/** One scene of the cut: what is shown and said, and the simple edits (transition, motion, text). */
function SceneRow({
  scene,
  base,
  editable,
  projectId,
  onChanged,
}: {
  scene: TimelineSceneOut;
  base: number;
  editable: boolean;
  projectId: string;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [transition, setTransition] = useState(scene.transition as Transition);
  const [motion, setMotion] = useState(scene.motion as Motion);
  const [text, setText] = useState(scene.overlay_text);
  useEffect(() => {
    setTransition(scene.transition as Transition);
    setMotion(scene.motion as Motion);
    setText(scene.overlay_text);
  }, [scene.transition, scene.motion, scene.overlay_text]);
  const ops: Record<string, unknown>[] = [];
  if (transition !== scene.transition)
    ops.push({
      op: "set_transition",
      clip_id: scene.clip_id,
      type: transition,
      duration_s: transition === "cut" ? 0 : 0.4,
    });
  if (scene.kind === "picture" && motion !== scene.motion)
    ops.push({ op: "set_motion", clip_id: scene.clip_id, motion });
  if (text.trim() !== scene.overlay_text)
    ops.push({ op: "set_overlay_text", clip_id: scene.clip_id, text: text.trim() });
  const save = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/timeline/edits", {
          params: { path: { project_id: projectId } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { base_version: base, ops, note: t("studioPage.sceneNote", { n: String(scene.position) }) },
        }),
      );
      toast(t("studioPage.saved"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const id = `scene-${String(scene.position)}`;
  return (
    <Card
      title={t("storyboardPage.scene", { n: scene.position })}
      actions={
        <span className="flex gap-2 text-xs text-muted">
          <Badge tone="neutral">{t(`studioPage.kind.${scene.kind}`)}</Badge>
          {scene.shots > 1 && (
            <span data-testid={`${id}-shots`}>{t("studioPage.shots", { n: String(scene.shots) })}</span>
          )}
          {secs(scene.duration_s)}
        </span>
      }
    >
      <p className="text-sm whitespace-pre-line" dir="auto">
        {scene.narration || t("studioPage.noNarration")}
      </p>
      <div className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
        <label htmlFor={`${id}-transition`}>
          {t("studioPage.transition")}
          <select
            id={`${id}-transition`}
            className={inputCls}
            value={transition}
            disabled={!editable}
            onChange={(e) => setTransition(e.target.value as Transition)}
          >
            {TRANSITIONS.map((x) => (
              <option key={x} value={x}>
                {t(`studioPage.transitions.${x}`)}
              </option>
            ))}
          </select>
        </label>
        {scene.kind === "picture" && (
          <label htmlFor={`${id}-motion`}>
            {t("studioPage.motion")}
            <select
              id={`${id}-motion`}
              className={inputCls}
              value={motion}
              disabled={!editable}
              onChange={(e) => setMotion(e.target.value as Motion)}
            >
              {MOTIONS.map((x) => (
                <option key={x} value={x}>
                  {t(`studioPage.motions.${x}`)}
                </option>
              ))}
            </select>
          </label>
        )}
        <label htmlFor={`${id}-text`}>
          {t("studioPage.text")}
          <input
            id={`${id}-text`}
            className={inputCls}
            maxLength={80}
            value={text}
            disabled={!editable}
            dir="auto"
            onChange={(e) => setText(e.target.value)}
          />
        </label>
      </div>
      {editable && ops.length > 0 && (
        <Button className="mt-3" variant="primary" onClick={() => void save()}>
          {t("studioPage.saveScene")}
        </Button>
      )}
    </Card>
  );
}

/** "Tell the editor": A17 turns a plain-language instruction into checked edits (a job). */
function Instruction({ data, onChanged }: { data: TimelineOut; onChanged: () => void }) {
  const toast = useToast();
  const [text, setText] = useState("");
  const send = async () => {
    const current = data.current;
    if (!current) return;
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/timeline/instruction", {
          params: { path: { project_id: data.project_id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { base_version: current.version, instruction: text.trim() },
        }),
      );
      toast(t("studioPage.instructionQueued"));
      setText("");
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <Card title={t("studioPage.instructionTitle")}>
      <label className="sr-only" htmlFor="studio-instruction">
        {t("studioPage.instructionTitle")}
      </label>
      <textarea
        id="studio-instruction"
        className={inputCls}
        rows={2}
        maxLength={1000}
        value={text}
        placeholder={t("studioPage.instructionPlaceholder")}
        onChange={(e) => setText(e.target.value)}
      />
      <Button className="mt-2" disabled={text.trim().length < 3} onClick={() => void send()}>
        {t("studioPage.instructionSend")}
      </Button>
    </Card>
  );
}

/** Page 13 — Video Studio (Phase 9 step D): the cut, its preview, simple edits, approve, the final
 * video and its quality check. */
/** Stages with nothing left for the workers to make: no "Do this video first" (API NOT_FIRST). */
const NOT_FIRST = [
  "READY_FOR_APPROVAL",
  "APPROVED",
  "UPLOADING",
  "PROCESSING",
  "SCHEDULED",
  "PRIVATE_DONE",
  "PUBLISHED",
  "ANALYZING",
  "ARCHIVED",
  "CANCELLED",
];

export function StudioPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const qc = useQueryClient();
  const timeline = useQuery({
    queryKey: ["timeline", id],
    queryFn: () =>
      call(() => api.GET("/api/v1/projects/{project_id}/timeline", { params: { path: { project_id: id } } })),
    refetchInterval: (q) =>
      q.state.data?.job && ["QUEUED", "RUNNING"].includes(q.state.data.job.status) ? 3000 : false,
  });
  const renders = useQuery({
    queryKey: ["renders", id],
    queryFn: () =>
      call(() => api.GET("/api/v1/projects/{project_id}/renders", { params: { path: { project_id: id } } })),
    enabled: timeline.isSuccess,
    refetchInterval: (q) => ((q.state.data ?? []).some((r) => ACTIVE.includes(r.state)) ? 4000 : false),
  });
  const project = useQuery({
    queryKey: ["project", id],
    queryFn: () =>
      call(() => api.GET("/api/v1/projects/{project_id}", { params: { path: { project_id: id } } })),
    enabled: timeline.isSuccess,
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["timeline", id] });
    void qc.invalidateQueries({ queryKey: ["renders", id] });
    void qc.invalidateQueries({ queryKey: ["project", id] });
  };
  const command = async (cmd: ProjectCommand) => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/commands/{cmd}", {
          params: { path: { project_id: id, cmd } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: cmd === "choose-fix-path" ? { target: "cut" } : {},
        }),
      );
      toast(t(`studioPage.done.${cmd}`));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  // Owner request 2027-01-02: a video the owner waits for goes to the front of the workers' line.
  const goFirst = async (first: boolean) => {
    try {
      const out = await call(() =>
        api.POST("/api/v1/projects/{project_id}/first", {
          params: { path: { project_id: id } },
          body: { first },
        }),
      );
      toast(first ? t("studioPage.first.done", { n: String(out.jobs_first) }) : t("studioPage.first.off"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const preview = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/renders", {
          params: { path: { project_id: id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { kind: "PROXY", start_now: false },
        }),
      );
      toast(t("studioPage.previewQueued"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const shots = async () => {
    if (!timeline.data?.current) return;
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/timeline/shots", {
          params: { path: { project_id: id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { base_version: timeline.data.current?.version ?? 1 },
        }),
      );
      toast(t("studioPage.shotsQueued"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const captions = async (burnIn: boolean) => {
    if (!timeline.data?.current) return;
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/timeline/edits", {
          params: { path: { project_id: id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: {
            base_version: timeline.data.current?.version ?? 1,
            ops: [{ op: "set_captions", burn_in: burnIn }],
            note: t(burnIn ? "studioPage.captionsOnNote" : "studioPage.captionsOffNote"),
          },
        }),
      );
      toast(t("studioPage.saved"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const data = timeline.data;
  const projectChannel = useRememberProject(id, Boolean(data));
  const allowed = (project.data?.allowed_commands ?? []) as string[];
  const commands = SHOWN.filter((c) => allowed.includes(c));
  const list = renders.data ?? [];
  const finals = list.filter((r) => r.kind === "FINAL");
  const latestProxy = list.find((r) => r.kind === "PROXY");
  return (
    <div className="space-y-4" data-testid="page-studio">
      <GroupMenu page={getPage("studio")} projectId={id} />
      <PageTitle page={getPage("studio")} />
      <ProjectSwitcher id={id} page="studio" />
      <StepGuide id={id} />
      <OtherChannelNote projectChannel={projectChannel} />
      {timeline.isPending && <LoadingSkeleton />}
      {timeline.isError && (
        <ProjectProblem
          page="studio"
          id={id}
          error={timeline.error}
          onRetry={() => void timeline.refetch()}
        />
      )}
      {data && (
        <>
          <section
            aria-label={t("storyboardPage.summary")}
            data-testid="project-header"
            className="tf-card flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface p-4 text-sm"
          >
            <span className="font-semibold" dir="auto">
              {project.data?.working_title ?? ""}
            </span>
            <Badge tone="neutral">
              {hasKey(`content.projectState.${data.project_state}`)
                ? t(`content.projectState.${data.project_state}`)
                : data.project_state}
            </Badge>
            {project.data?.first && (
              <span data-testid="goes-first">
                <Badge tone="info">{t("studioPage.first.badge")}</Badge>
              </span>
            )}
            {data.current && (
              <span>
                {t("studioPage.summary", {
                  n: String(data.current.version),
                  scenes: String(data.scenes.length),
                  total: secs(data.current.duration_s),
                })}
              </span>
            )}
            <span className="ms-auto flex flex-wrap gap-2">
              {data.editable && data.current && (
                <Button onClick={() => void preview()}>{t("studioPage.preview")}</Button>
              )}
              {commands.map((c) => (
                <Button
                  key={c}
                  variant={c === "approve-cut" ? "primary" : "secondary"}
                  onClick={() => void command(c)}
                >
                  {t(`studioPage.cmd.${c}`)}
                </Button>
              ))}
              {project.data && !NOT_FIRST.includes(project.data.state) && (
                <Button
                  variant="secondary"
                  onClick={() => void goFirst(!project.data.first)}
                  data-testid="do-first"
                >
                  {project.data.first ? t("studioPage.first.stop") : t("studioPage.first.start")}
                </Button>
              )}
              <Link className="text-accent underline" to={`/projects/${id}/voice`}>
                {t("studioPage.toVoice")}
              </Link>
            </span>
          </section>
          <p className="text-sm text-muted">
            {t(`studioPage.hint.${hintFor(data.project_state)}`)}
            {(data.project_state === "PACKAGING" || data.project_state === "QC_AUDIT") && (
              <>
                {" "}
                <Link
                  className="text-accent underline"
                  to={`/projects/${id}/thumbnails`}
                  data-testid="to-thumbnails"
                >
                  {t("studioPage.toThumbnails")}
                </Link>{" "}
                ·{" "}
                <Link
                  className="text-accent underline"
                  to={`/projects/${id}/seo`}
                  data-testid="studio-to-seo"
                >
                  {t("studioPage.toSeo")}
                </Link>
              </>
            )}
          </p>
          {data.job && <JobProgress job={data.job} />}
          {data.problems.length > 0 && (
            <Card title={t("studioPage.problems")}>
              <ul
                className="list-disc space-y-1 ps-5 text-sm text-danger-text"
                data-testid="timeline-problems"
              >
                {data.problems.map((p) => (
                  <li key={`${p.code}-${p.clip_id ?? ""}`}>{p.message}</li>
                ))}
              </ul>
            </Card>
          )}
          <ExternalEditPanel
            projectId={id}
            projectState={data.project_state}
            finals={finals}
            onChanged={refresh}
          />
          {finals.length > 0 && (
            <section aria-label={t("studioPage.finalTitle")} className="space-y-3">
              <h2 className="text-base font-semibold">{t("studioPage.finalTitle")}</h2>
              {finals.slice(0, 2).map((r) => (
                <RenderCard key={r.id} render={r} onChanged={refresh} />
              ))}
            </section>
          )}
          {latestProxy && (
            <section aria-label={t("studioPage.previewTitle")} className="space-y-3">
              <h2 className="text-base font-semibold">{t("studioPage.previewTitle")}</h2>
              <RenderCard render={latestProxy} onChanged={refresh} />
            </section>
          )}
          {data.scenes.length === 0 ? (
            <StateCard message={t("pages.studio.empty")} />
          ) : (
            <>
              {data.editable && <Instruction data={data} onChanged={refresh} />}
              {data.editable && data.current && (
                <Card title={t("studioPage.lookTitle")}>
                  <p className="text-sm text-muted">{t("studioPage.lookIntro")}</p>
                  <div className="mt-3 flex flex-wrap items-center gap-4 text-sm">
                    <Button onClick={() => void shots()}>{t("studioPage.moreShots")}</Button>
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={burnedIn(data.timeline)}
                        onChange={(e) => void captions(e.target.checked)}
                      />
                      {t("studioPage.captionsOn")}
                    </label>
                  </div>
                </Card>
              )}
              <ol className="space-y-3" data-testid="state-success">
                {data.scenes.map((s) => (
                  <li key={s.clip_id} data-testid={`studio-scene-${String(s.position)}`}>
                    <SceneRow
                      scene={s}
                      base={data.current?.version ?? 1}
                      editable={data.editable}
                      projectId={id}
                      onChanged={refresh}
                    />
                  </li>
                ))}
              </ol>
            </>
          )}
        </>
      )}
    </div>
  );
}

function hintFor(state: string): string {
  if (state === "ASSEMBLY" || state === "ROUGH_CUT_REVIEW") return state;
  if (["RENDERING", "FAILED", "PACKAGING", "QC_AUDIT", "EXTERNAL_EDITING"].includes(state)) return state;
  return "other";
}
