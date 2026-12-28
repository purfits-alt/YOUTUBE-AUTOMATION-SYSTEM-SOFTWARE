import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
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
import { DisclosureConfirm, KidsDecision, PackagingChecklist } from "./PackagingCards";
import { OtherChannelNote, ProjectProblem, ProjectSwitcher, useRememberProject } from "./ProjectMissing";
import { StepGuide } from "./StepGuide";
import { GroupMenu } from "../../components/GroupMenu";

type SeoOut = Schemas["SeoOut"];
type PackageOut = Schemas["PackageOut"];
type IssueOut = Schemas["IssueOut"];
type DisclosureOut = Schemas["DisclosureOut"];

interface ChapterRow {
  at: string;
  title: string;
}

interface Draft {
  titles: string[];
  selected: string;
  description: string;
  tags: string;
  hashtags: string;
  chapters: ChapterRow[];
}

/** Bytes as YouTube counts the description (letters outside A–Z take 2–3). */
export function bytesOf(text: string): number {
  return new TextEncoder().encode(text).length;
}

/** YouTube's tag count: commas between tags, and quotes around a tag with a space. */
export function tagChars(tags: string[]): number {
  if (tags.length === 0) return 0;
  return tags.reduce((n, x) => n + x.length + (x.includes(" ") ? 2 : 0), 0) + tags.length - 1;
}

export function stamp(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  const ss = String(s).padStart(2, "0");
  return h > 0 ? `${String(h)}:${String(m).padStart(2, "0")}:${ss}` : `${String(m)}:${ss}`;
}

/** "1:05" or "1:02:05" → seconds; null when it is not a time. */
export function parseStamp(text: string): number | null {
  const parts = text.trim().split(":");
  if (parts.length < 2 || parts.length > 3 || parts.some((p) => !/^\d+$/.test(p))) return null;
  return parts.map(Number).reduce((total, n) => total * 60 + n, 0);
}

const splitTags = (text: string) =>
  text
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
const splitHashtags = (text: string) => text.split(/\s+/).filter(Boolean);

function toDraft(p: PackageOut): Draft {
  return {
    titles: [...p.title_options],
    selected: p.selected_title ?? "",
    description: p.description,
    tags: p.tags.join(", "),
    hashtags: p.hashtags.join(" "),
    chapters: p.chapters.map((c) => ({ at: stamp(c.start_s), title: c.title })),
  };
}

function Issues({ issues, field }: { issues: IssueOut[]; field: string }) {
  const mine = issues.filter((i) => i.field === field || i.field.startsWith(`${field}.`));
  if (mine.length === 0) return null;
  return (
    <ul className="mt-1 space-y-1 text-xs" data-testid={`issues-${field}`}>
      {mine.map((i) => (
        <li key={`${i.field}-${i.code}`} className="flex items-start gap-2">
          <Badge tone={i.level === "ERROR" ? "danger" : "warn"}>{t(`seoPage.level.${i.level}`)}</Badge>
          <span>{i.message}</span>
        </li>
      ))}
    </ul>
  );
}

function Counter({ value, max, good, unit }: { value: number; max: number; good?: number; unit: string }) {
  const over = value > max;
  const warn = !over && good !== undefined && value > good;
  return (
    <span className={`text-xs ${over ? "text-danger-text" : warn ? "text-warn-text" : "text-muted"}`}>
      {t("seoPage.counter", { n: value, max, unit })}
    </span>
  );
}

function Disclosure({ data, children }: { data: DisclosureOut; children?: ReactNode }) {
  return (
    <Card title={t("seoPage.disclosure")}>
      <div className="space-y-3 text-sm" data-testid="seo-disclosure">
        <p>
          <Badge tone={data.recommended_value ? "warn" : "ok"}>
            {data.recommended_value ? t("seoPage.labelYes") : t("seoPage.labelNo")}
          </Badge>{" "}
          {data.recommended_value ? t("seoPage.labelYesWhy") : t("seoPage.labelNoWhy")}
        </p>
        <ul className="divide-y divide-line">
          {data.reasons.map((r) => (
            <li key={r.element} className="flex flex-wrap items-start gap-2 py-2">
              <Badge tone={r.trigger ? "warn" : "neutral"}>
                {r.trigger ? t("seoPage.needsLabel") : t("seoPage.noLabel")}
              </Badge>
              <span className="min-w-48 flex-1">
                {r.element}
                <span className="block text-xs text-muted">{r.rule_ref}</span>
              </span>
            </li>
          ))}
        </ul>
        <p className="text-xs text-muted" data-testid="disclosure-status">
          {data.owner_confirmed_value === null || data.owner_confirmed_value === undefined
            ? t("seoPage.confirmLater")
            : t("seoPage.confirmed", {
                value: data.owner_confirmed_value ? t("seoPage.yes") : t("seoPage.no"),
              })}
        </p>
        {children}
      </div>
    </Card>
  );
}

function Editor({ data, pkg, onSaved }: { data: SeoOut; pkg: PackageOut; onSaved: () => void }) {
  const toast = useToast();
  const [draft, setDraft] = useState<Draft>(() => toDraft(pkg));
  const [errors, setErrors] = useState<IssueOut[]>([]);
  useEffect(() => {
    setDraft(toDraft(pkg));
    setErrors([]);
  }, [pkg]);
  const set = (patch: Partial<Draft>) => setDraft((d) => ({ ...d, ...patch }));
  const limits = data.limits;
  const tags = splitTags(draft.tags);
  const hashtags = splitHashtags(draft.hashtags);
  const issues = [...errors, ...pkg.issues.filter((i) => i.level === "WARN")];
  const save = async () => {
    const chapters = draft.chapters
      .filter((c) => c.at.trim() || c.title.trim())
      .map((c) => ({ start_s: parseStamp(c.at) ?? -1, title: c.title.trim() }));
    if (chapters.some((c) => c.start_s < 0)) {
      setErrors([{ field: "chapters", level: "ERROR", code: "TIME", message: t("seoPage.badTime") }]);
      return;
    }
    try {
      await call(() =>
        api.PUT("/api/v1/projects/{project_id}/seo", {
          params: { path: { project_id: data.project_id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: {
            base_version: pkg.version,
            title_options: draft.titles.map((x) => x.trim()).filter(Boolean),
            selected_title: draft.selected.trim() || null,
            description: draft.description,
            tags,
            hashtags,
            chapters,
          },
        }),
      );
      setErrors([]);
      toast(t("seoPage.saved"));
      onSaved();
    } catch (e) {
      if (e instanceof ProblemError && e.problem.code === "SEO_RULES") {
        setErrors(
          (e.problem.errors ?? []).map((x) => ({
            field: x.field,
            level: "ERROR",
            code: "RULE",
            message: x.message,
          })),
        );
      }
      toast(problemText(e), "danger");
    }
  };
  const editable = data.editable;
  return (
    <div className="space-y-4" data-testid="state-success">
      <Card title={t("seoPage.titles")}>
        <fieldset className="space-y-2 text-sm" disabled={!editable}>
          <legend className="sr-only">{t("seoPage.titles")}</legend>
          {draft.titles.map((title, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2" data-testid={`title-${String(i + 1)}`}>
              <input
                type="radio"
                name="seo-title"
                aria-label={t("seoPage.useTitle", { n: i + 1 })}
                checked={draft.selected !== "" && draft.selected === title}
                onChange={() => set({ selected: title })}
              />
              <input
                className={`${inputCls} mt-0 min-w-0 flex-1`}
                value={title}
                dir="auto"
                maxLength={150}
                aria-label={t("seoPage.titleN", { n: i + 1 })}
                onChange={(e) => {
                  const titles = [...draft.titles];
                  const was = titles[i];
                  titles[i] = e.target.value;
                  set({ titles, selected: draft.selected === was ? e.target.value : draft.selected });
                }}
              />
              <Counter
                value={title.length}
                max={limits.title_max}
                good={limits.title_good}
                unit={t("seoPage.chars")}
              />
            </div>
          ))}
          {draft.titles.length < 5 && (
            <Button onClick={() => set({ titles: [...draft.titles, ""] })}>{t("seoPage.addTitle")}</Button>
          )}
          <Issues issues={issues} field="title" />
          <p className="text-xs text-muted">{t("seoPage.titleHint")}</p>
        </fieldset>
      </Card>

      <Card title={t("seoPage.description")}>
        <div className="space-y-2 text-sm">
          <label className="block">
            <span className="flex flex-wrap items-center justify-between gap-2">
              {t("seoPage.descriptionLabel")}
              <Counter
                value={bytesOf(draft.description)}
                max={limits.description_max_bytes}
                unit={t("seoPage.bytes")}
              />
            </span>
            <textarea
              className={`${inputCls} min-h-64 font-mono`}
              value={draft.description}
              dir="auto"
              disabled={!editable}
              onChange={(e) => set({ description: e.target.value })}
            />
          </label>
          <Issues issues={issues} field="description" />
          <p className="text-xs text-muted">{t("seoPage.descriptionHint")}</p>
        </div>
      </Card>

      <Card title={t("seoPage.tagsTitle")}>
        <div className="grid gap-4 text-sm md:grid-cols-2">
          <div>
            <label className="block">
              <span className="flex flex-wrap items-center justify-between gap-2">
                {t("seoPage.tags")}
                <Counter value={tagChars(tags)} max={limits.tags_max_chars} unit={t("seoPage.chars")} />
              </span>
              <input
                className={inputCls}
                value={draft.tags}
                disabled={!editable}
                onChange={(e) => set({ tags: e.target.value })}
              />
            </label>
            <Issues issues={issues} field="tags" />
          </div>
          <div>
            <label className="block">
              <span className="flex flex-wrap items-center justify-between gap-2">
                {t("seoPage.hashtags")}
                <Counter
                  value={hashtags.length}
                  max={limits.hashtags_max}
                  good={limits.hashtags_good}
                  unit=""
                />
              </span>
              <input
                className={inputCls}
                value={draft.hashtags}
                disabled={!editable}
                onChange={(e) => set({ hashtags: e.target.value })}
              />
            </label>
            <Issues issues={issues} field="hashtags" />
          </div>
        </div>
      </Card>

      {data.format === "LONG" && (
        <Card title={t("seoPage.chapters")}>
          <div className="space-y-2 text-sm" data-testid="seo-chapters">
            <p className="text-xs text-muted">
              {t("seoPage.chaptersHint", {
                n: limits.chapters_min,
                s: limits.chapter_min_s,
                end: data.duration_s ? stamp(Math.floor(data.duration_s)) : "—",
              })}
            </p>
            {draft.chapters.map((c, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2">
                <input
                  className={`${inputCls} mt-0 w-24`}
                  value={c.at}
                  disabled={!editable}
                  aria-label={t("seoPage.chapterTime", { n: i + 1 })}
                  onChange={(e) => {
                    const chapters = [...draft.chapters];
                    chapters[i] = { ...c, at: e.target.value };
                    set({ chapters });
                  }}
                />
                <input
                  className={`${inputCls} mt-0 min-w-0 flex-1`}
                  value={c.title}
                  dir="auto"
                  disabled={!editable}
                  aria-label={t("seoPage.chapterTitle", { n: i + 1 })}
                  onChange={(e) => {
                    const chapters = [...draft.chapters];
                    chapters[i] = { ...c, title: e.target.value };
                    set({ chapters });
                  }}
                />
                {editable && (
                  <Button onClick={() => set({ chapters: draft.chapters.filter((_x, j) => j !== i) })}>
                    {t("seoPage.remove")}
                  </Button>
                )}
              </div>
            ))}
            {editable && (
              <Button onClick={() => set({ chapters: [...draft.chapters, { at: "", title: "" }] })}>
                {t("seoPage.addChapter")}
              </Button>
            )}
            <Issues issues={issues} field="chapters" />
          </div>
        </Card>
      )}

      {editable && (
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" onClick={() => void save()}>
            {t("seoPage.save")}
          </Button>
          <span className="text-xs text-muted">{t("seoPage.saveHint", { v: pkg.version })}</span>
        </div>
      )}
    </div>
  );
}

/** Page 17 — YouTube SEO Studio (Phase 10 step B): A19's titles, description, tags, hashtags and chapters,
 * checked against YouTube's limits and TubeForge's honesty rules; the AI-content label assessment. */
export function SeoPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const qc = useQueryClient();
  const [wish, setWish] = useState("");
  const query = useQuery({
    queryKey: ["seo", id],
    queryFn: () =>
      call(() => api.GET("/api/v1/projects/{project_id}/seo", { params: { path: { project_id: id } } })),
    refetchInterval: (q) =>
      q.state.data?.job && ["QUEUED", "RUNNING"].includes(q.state.data.job.status) ? 3000 : false,
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["seo", id] });
  const generate = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/seo/generate", {
          params: { path: { project_id: id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { instruction: wish.trim() },
        }),
      );
      toast(t("seoPage.queued"));
      setWish("");
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const data = query.data;
  const projectChannel = useRememberProject(id, Boolean(data));
  const pkg = data?.package;
  const running = Boolean(data?.job && ["QUEUED", "RUNNING"].includes(data.job.status));
  const decidable = data?.project_state === "PACKAGING" || data?.project_state === "BLOCKED";
  return (
    <div className="space-y-4" data-testid="page-seo">
      <GroupMenu page={getPage("seo")} projectId={id} />
      <PageTitle page={getPage("seo")} />
      <ProjectSwitcher id={id} page="seo" />
      <StepGuide id={id} />
      <OtherChannelNote projectChannel={projectChannel} />
      {query.isPending && <LoadingSkeleton />}
      {query.isError && (
        <ProjectProblem page="seo" id={id} error={query.error} onRetry={() => void query.refetch()} />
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
            {pkg && (
              <span>{t("seoPage.version", { v: pkg.version, by: t(`seoPage.by.${pkg.made_by}`) })}</span>
            )}
            <span className="ms-auto flex flex-wrap gap-3">
              <Link className="text-accent underline" to={`/projects/${id}/thumbnails`}>
                {t("seoPage.toThumbnails")}
              </Link>
              <Link
                className="text-accent underline"
                to={`/projects/${id}/captions`}
                data-testid="to-captions"
              >
                {t("seoPage.toCaptions")}
              </Link>
            </span>
          </section>
          {data.job && <JobProgress job={data.job} />}
          {data.why_not && (
            <p className="rounded-lg bg-info-soft px-3 py-2 text-sm text-info-text">{data.why_not}</p>
          )}
          {data.can_generate && (
            <Card title={t("seoPage.make")}>
              <div className="flex flex-wrap items-end gap-2 text-sm">
                <label className="block min-w-64 flex-1">
                  {t("seoPage.wish")}
                  <input
                    className={inputCls}
                    value={wish}
                    maxLength={300}
                    placeholder={t("seoPage.wishExample")}
                    onChange={(e) => setWish(e.target.value)}
                  />
                </label>
                <Button variant="primary" disabled={running} onClick={() => void generate()}>
                  {pkg ? t("seoPage.again") : t("seoPage.generate")}
                </Button>
              </div>
            </Card>
          )}
          {pkg && pkg.dropped.length > 0 && (
            <div
              className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn-text"
              data-testid="seo-dropped"
            >
              <p className="font-medium">{t("seoPage.dropped")}</p>
              <ul className="list-disc ps-5">
                {pkg.dropped.map((d) => (
                  <li key={d}>{d}</li>
                ))}
              </ul>
            </div>
          )}
          {pkg?.category_hint && (
            <p className="text-sm text-muted" data-testid="seo-hints">
              {t("seoPage.category", { c: pkg.category_hint })}
            </p>
          )}
          {pkg ? (
            <Editor data={data} pkg={pkg} onSaved={refresh} />
          ) : (
            <StateCard message={running ? t("seoPage.making") : t("pages.seo.empty")} />
          )}
          <KidsDecision data={data} decidable={decidable} />
          {data.disclosure && (
            <Disclosure data={data.disclosure}>
              <DisclosureConfirm projectId={id} data={data.disclosure} decidable={decidable} />
            </Disclosure>
          )}
          {pkg && <PackagingChecklist projectId={id} />}
        </>
      )}
    </div>
  );
}
