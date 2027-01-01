import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { JobProgress } from "../../components/JobProgress";
import { StateCard } from "../../components/StateCard";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card, type Tone } from "../../components/ui";
import { hasKey, t } from "../../i18n";
import { api, call, idempotencyKey, type Schemas } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";
import { LoadingSkeleton, PageTitle } from "../PageView";
import { getPage } from "../registry";
import { OtherChannelNote, ProjectProblem, ProjectSwitcher, useRememberProject } from "./ProjectMissing";
import { StepGuide } from "./StepGuide";
import { GroupMenu } from "../../components/GroupMenu";

type ThumbnailOut = Schemas["ThumbnailOut"];
type CheckOut = Schemas["CheckOut"];
type Layout = Schemas["EditIn"]["layout"];

const LAYOUTS: NonNullable<Layout>[] = ["LEFT_TEXT", "RIGHT_TEXT", "CENTER", "SPLIT"];
const CHECK_TONE: Record<CheckOut["status"], Tone> = {
  PASS: "ok",
  WARN: "warn",
  FAIL: "danger",
  INFO: "info",
};
const MAX_UPLOAD = 50 * 1024 * 1024;

function label(prefix: string, value: string | null | undefined): string {
  if (!value) return "—";
  return hasKey(`${prefix}.${value}`) ? t(`${prefix}.${value}`) : value;
}

/** The checks of one variant: failures and warnings first, passes folded into one line. */
function Checks({ checks }: { checks: CheckOut[] }) {
  const notes = checks.filter((c) => c.status !== "PASS");
  const passed = checks.length - notes.length;
  return (
    <ul className="space-y-1 text-xs" aria-label={t("thumbnailsPage.checks")}>
      {notes.map((c) => (
        <li key={c.code} className="flex items-start gap-2">
          <Badge tone={CHECK_TONE[c.status]}>{label("thumbnailsPage.check", c.code)}</Badge>
          <span>{c.detail}</span>
        </li>
      ))}
      {passed > 0 && (
        <li>
          <Badge tone="ok">{t("thumbnailsPage.passed", { n: passed })}</Badge>
        </li>
      )}
    </ul>
  );
}

function EditForm({ thumb, onDone }: { thumb: ThumbnailOut; onDone: () => void }) {
  const toast = useToast();
  const [text, setText] = useState(thumb.overlay_text ?? "");
  const [layout, setLayout] = useState<NonNullable<Layout>>(
    (LAYOUTS as string[]).includes(thumb.layout ?? "") ? (thumb.layout as NonNullable<Layout>) : "LEFT_TEXT",
  );
  const save = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/thumbnails/{thumbnail_id}/edit", {
          params: { path: { thumbnail_id: thumb.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { overlay_text: text, layout },
        }),
      );
      toast(t("thumbnailsPage.edited"));
      onDone();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <div className="space-y-2 rounded-lg border border-line p-3 text-sm" data-testid={`edit-${thumb.id}`}>
      <label className="block">
        {t("thumbnailsPage.text")}
        <input
          className={inputCls}
          value={text}
          maxLength={40}
          dir="auto"
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <label className="block">
        {t("thumbnailsPage.layout")}
        <select
          className={inputCls}
          value={layout}
          onChange={(e) => setLayout(e.target.value as NonNullable<Layout>)}
        >
          {LAYOUTS.map((l) => (
            <option key={l} value={l}>
              {t(`thumbnailsPage.layouts.${l}`)}
            </option>
          ))}
        </select>
      </label>
      <p className="text-xs text-muted">{t("thumbnailsPage.editHint")}</p>
      <Button variant="primary" onClick={() => void save()}>
        {t("thumbnailsPage.makeVariant")}
      </Button>
    </div>
  );
}

function ThumbCard({
  thumb,
  canChoose,
  onChanged,
}: {
  thumb: ThumbnailOut;
  canChoose: boolean;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const choose = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/thumbnails/{thumbnail_id}/select", {
          params: { path: { thumbnail_id: thumb.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      );
      toast(t("thumbnailsPage.chosen"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const tall = thumb.aspect === "9:16";
  return (
    <Card
      title={thumb.overlay_text ? `“${thumb.overlay_text}”` : t("thumbnailsPage.noText")}
      actions={
        thumb.selected ? (
          <Badge tone="ok">{t("thumbnailsPage.isChosen")}</Badge>
        ) : (
          <Badge tone="neutral">{label("thumbnailsPage.source", thumb.source)}</Badge>
        )
      }
    >
      <div className="space-y-3 text-sm" data-testid={`thumb-${thumb.id}`}>
        <img
          src={thumb.image_url}
          alt={t("thumbnailsPage.alt", { text: thumb.overlay_text ?? "" })}
          className={`w-full rounded-lg border border-line object-cover ${tall ? "mx-auto aspect-[9/16] max-w-56" : "aspect-video"}`}
          loading="lazy"
        />
        <p className="text-xs text-muted">
          {[
            label("thumbnailsPage.layouts", thumb.layout),
            label("thumbnailsPage.base", thumb.base),
            thumb.width && thumb.height ? `${String(thumb.width)}×${String(thumb.height)}` : null,
            thumb.frame_time_s !== null && thumb.frame_time_s !== undefined
              ? t("thumbnailsPage.at", { s: thumb.frame_time_s.toFixed(1) })
              : null,
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {thumb.concept && <p dir="auto">{thumb.concept}</p>}
        {thumb.honesty_check && (
          <p className="text-xs text-muted" dir="auto">
            {t("thumbnailsPage.honesty", { text: thumb.honesty_check })}
          </p>
        )}
        {thumb.promise_change && (
          <p className="rounded-lg bg-warn-soft px-3 py-2 text-xs text-warn-text">
            {t("thumbnailsPage.promiseChange")}
          </p>
        )}
        <Checks checks={thumb.checks} />
        <div className="flex flex-wrap gap-2">
          {!thumb.selected && canChoose && (
            <Button
              variant="primary"
              disabled={!thumb.passed_checks}
              title={thumb.passed_checks ? undefined : t("thumbnailsPage.cannotChoose")}
              onClick={() => void choose()}
            >
              {t("thumbnailsPage.choose")}
            </Button>
          )}
          {thumb.can_edit && (
            <Button onClick={() => setEditing((v) => !v)} aria-expanded={editing}>
              {t("thumbnailsPage.changeText")}
            </Button>
          )}
          <a
            className="self-center text-accent underline"
            href={thumb.image_url}
            target="_blank"
            rel="noreferrer"
          >
            {t("thumbnailsPage.full")}
          </a>
        </div>
        {editing && (
          <EditForm
            thumb={thumb}
            onDone={() => {
              setEditing(false);
              onChanged();
            }}
          />
        )}
      </div>
    </Card>
  );
}

/** How the variants look where viewers decide: the home page (320×180) and the phone list (168×94),
 * on a light and a dark page (THUMBNAIL_SEO_SPEC §1, compare view). */
function Compare({ thumbs }: { thumbs: ThumbnailOut[] }) {
  const sizes = thumbs[0]?.aspect === "9:16" ? [[180, 320], [94, 168]] : [[320, 180], [168, 94]]; // prettier-ignore
  return (
    <Card title={t("thumbnailsPage.compare")}>
      <div className="space-y-3" data-testid="thumb-compare">
        <p className="text-xs text-muted">{t("thumbnailsPage.compareHint")}</p>
        {(["light", "dark"] as const).map((bg) => (
          <div
            key={bg}
            role="region"
            tabIndex={0}
            aria-label={t(`thumbnailsPage.${bg}`)}
            className={`overflow-x-auto rounded-lg p-3 ${bg === "light" ? "bg-white text-black" : "bg-[#0f0f0f] text-white"}`}
          >
            <p className="mb-2 text-xs font-medium">{t(`thumbnailsPage.${bg}`)}</p>
            {sizes.map(([w = 0, h = 0]) => (
              <div key={w} className="mb-2 flex items-start gap-3">
                {thumbs.map((x) => (
                  <figure key={x.id} className="shrink-0" style={{ width: w }}>
                    <img
                      src={x.image_url}
                      alt={x.overlay_text ?? ""}
                      width={w}
                      height={h}
                      className="rounded-md object-cover"
                      style={{ width: w, height: h }}
                    />
                    <figcaption className="mt-1 truncate text-[11px]">{x.overlay_text ?? "—"}</figcaption>
                  </figure>
                ))}
              </div>
            ))}
          </div>
        ))}
      </div>
    </Card>
  );
}

function UploadOwn({ projectId, onDone }: { projectId: string; onDone: () => void }) {
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [owned, setOwned] = useState(false);
  const upload = async () => {
    if (!file) return;
    if (file.size > MAX_UPLOAD) {
      toast(t("thumbnailsPage.tooLarge"), "danger");
      return;
    }
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/thumbnails", {
          params: { path: { project_id: projectId }, query: { confirm_owned: owned, overlay_text: text } },
          headers: { "Idempotency-Key": idempotencyKey(), "Content-Type": file.type || "image/jpeg" },
          body: file as unknown as never,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t("thumbnailsPage.uploaded"));
      setFile(null);
      setOwned(false);
      onDone();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <div className="space-y-2 text-sm" data-testid="thumb-upload">
      <label className="block">
        {t("thumbnailsPage.file")}
        <input
          type="file"
          accept="image/jpeg,image/png"
          className={inputCls}
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
      </label>
      <label className="block">
        {t("thumbnailsPage.itsText")}
        <input
          className={inputCls}
          value={text}
          maxLength={40}
          dir="auto"
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <label className="flex items-start gap-2">
        <input type="checkbox" checked={owned} onChange={(e) => setOwned(e.target.checked)} />
        <span>{t("thumbnailsPage.confirmOwned")}</span>
      </label>
      <Button disabled={!file || !owned} onClick={() => void upload()}>
        {t("thumbnailsPage.upload")}
      </Button>
    </div>
  );
}

/** Page 16 — Thumbnail Creator (Phase 10 step A): A18 designs 3–5 variants from your promise and stills
 * of your video; each is checked (size, contrast, phone size, words, fake buttons, numbers). You
 * compare them and choose one; you can change a text or upload your own. */
export function ThumbnailsPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const qc = useQueryClient();
  const [wish, setWish] = useState("");
  const query = useQuery({
    queryKey: ["thumbnails", id],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects/{project_id}/thumbnails", { params: { path: { project_id: id } } }),
      ),
    refetchInterval: (q) =>
      q.state.data?.job && ["QUEUED", "RUNNING"].includes(q.state.data.job.status) ? 3000 : false,
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["thumbnails", id] });
  const generate = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/thumbnails/generate", {
          params: { path: { project_id: id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { instruction: wish.trim() },
        }),
      );
      toast(t("thumbnailsPage.queued"));
      setWish("");
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const data = query.data;
  const projectChannel = useRememberProject(id, Boolean(data));
  const thumbs = data?.thumbnails ?? [];
  const latest = thumbs.length > 0 ? Math.max(...thumbs.map((x) => x.batch)) : 0;
  const latestBatch = thumbs.filter((x) => x.batch === latest);
  const running = data?.job && ["QUEUED", "RUNNING"].includes(data.job.status);
  return (
    <div className="space-y-4" data-testid="page-thumbnails">
      <GroupMenu page={getPage("thumbnails")} projectId={id} />
      <PageTitle page={getPage("thumbnails")} />
      <ProjectSwitcher id={id} page="thumbnails" />
      <StepGuide id={id} />
      <OtherChannelNote projectChannel={projectChannel} />
      {query.isPending && <LoadingSkeleton />}
      {query.isError && (
        <ProjectProblem page="thumbnails" id={id} error={query.error} onRetry={() => void query.refetch()} />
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
            <Badge tone="neutral">{label("content.projectState", data.project_state)}</Badge>
            {data.thumbnail_text && (
              <span dir="auto">{t("thumbnailsPage.promise", { text: data.thumbnail_text })}</span>
            )}
            <span className="ms-auto flex gap-3">
              <Link className="text-accent underline" to={`/projects/${id}/studio`}>
                {t("thumbnailsPage.toStudio")}
              </Link>
              <Link className="text-accent underline" to={`/projects/${id}/seo`} data-testid="to-seo">
                {t("thumbnailsPage.toSeo")}
              </Link>
            </span>
          </section>
          {data.job && <JobProgress job={data.job} />}
          {data.selected_id && data.project_state === "PACKAGING" && (
            <div
              role="status"
              data-testid="thumb-next-step"
              className="flex flex-wrap items-center gap-3 rounded-lg bg-ok-soft px-3 py-2 text-sm text-ok-text"
            >
              <span>{t("thumbnailsPage.nextStep")}</span>
              <Link
                to={`/projects/${id}/seo`}
                className="tf-btn-3d tf-btn-accent ms-auto inline-flex min-h-9 items-center rounded-lg bg-accent px-3.5 py-1.5 font-medium text-accent-fg hover:brightness-110"
              >
                {t("thumbnailsPage.nextStepGo")}
              </Link>
            </div>
          )}
          {data.why_not && (
            <p className="rounded-lg bg-info-soft px-3 py-2 text-sm text-info-text">{data.why_not}</p>
          )}
          {data.can_generate && (
            <Card title={t("thumbnailsPage.make")}>
              <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-2 text-sm">
                  <label className="block">
                    {t("thumbnailsPage.wish")}
                    <input
                      className={inputCls}
                      value={wish}
                      maxLength={300}
                      placeholder={t("thumbnailsPage.wishExample")}
                      onChange={(e) => setWish(e.target.value)}
                    />
                  </label>
                  <Button variant="primary" disabled={Boolean(running)} onClick={() => void generate()}>
                    {thumbs.length ? t("thumbnailsPage.again") : t("thumbnailsPage.generate")}
                  </Button>
                </div>
                <UploadOwn projectId={id} onDone={refresh} />
              </div>
            </Card>
          )}
          {thumbs.length === 0 ? (
            <StateCard message={running ? t("thumbnailsPage.making") : t("pages.thumbnails.empty")} />
          ) : (
            <>
              <p className="text-sm text-muted">{t("thumbnailsPage.hint")}</p>
              {latestBatch.length > 1 && <Compare thumbs={latestBatch} />}
              <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="state-success">
                {thumbs.map((x) => (
                  <li key={x.id}>
                    <ThumbCard thumb={x} canChoose={data.can_generate} onChanged={refresh} />
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </div>
  );
}
