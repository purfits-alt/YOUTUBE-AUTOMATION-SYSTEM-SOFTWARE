import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router";
import { JobProgress } from "../../components/JobProgress";
import { hasKey, t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import { isProjectId } from "../../lib/lastProject";

const SAMPLE_DATA = import.meta.env.MODE === "test" || import.meta.env.VITE_DEMO === "on";

/** Owner report 2026-12-19: "there is no action button" on Voiceover, Thumbnails, SEO and Captions.
 * Each project page works at its own step of the production line, so every project page now shows
 * where the video is, whose turn it is, and a button to the page where the next action is. */
export function StepGuide({ id }: { id: string }) {
  const { pathname } = useLocation();
  const query = useQuery({
    queryKey: ["project", "where", id],
    // Only real project ids reach the API; the unit tests and the public demo serve sample ids
    // ("p-101") from their own sample data.
    enabled: isProjectId(id) || SAMPLE_DATA,
    retry: false, // a project the API does not know: the page itself says so; the guide stays hidden
    queryFn: () =>
      call(() => api.GET("/api/v1/projects/{project_id}/where", { params: { path: { project_id: id } } })),
    refetchInterval: (q) => (q.state.data?.who === "TUBEFORGE" ? 5000 : 20000),
  });
  const w = query.data;
  if (!w) return null;
  const index = w.steps.findIndex((s) => s.status === "current");
  const here = w.steps.filter((s) => s.page === pathname);
  const onCurrentPage = w.page === pathname;
  const firstHere = here[0];
  const hereIndex = firstHere ? w.steps.indexOf(firstHere) : -1;
  const turn = w.activity === "YOUR_TURN";
  const todo =
    turn && hasKey(`stepGuide.do.${w.station}`)
      ? t(`stepGuide.do.${w.station}`)
      : t(`stepGuide.activity.${w.activity}`);
  return (
    <section
      aria-label={t("stepGuide.title")}
      data-testid="step-guide"
      className="tf-card space-y-3 rounded-xl border border-line bg-surface p-4 text-sm"
    >
      <ol className="flex flex-wrap gap-1" aria-label={t("stepGuide.steps")}>
        {w.steps.map((s, i) => (
          <li
            key={s.key}
            data-status={s.status}
            className={`rounded-full px-2 py-0.5 text-xs ${
              s.status === "current"
                ? "bg-accent font-semibold text-accent-fg"
                : s.status === "done"
                  ? "bg-ok-soft text-ok-text"
                  : "bg-surface-2 text-muted"
            } ${here.includes(s) ? "ring-2 ring-accent/60" : ""}`}
          >
            {s.status === "done" ? "✓ " : `${i + 1}. `}
            {s.label}
          </li>
        ))}
      </ol>
      <p data-testid="step-guide-now">
        <span className="font-semibold">{t("stepGuide.now", { n: index + 1, step: w.station_label })}</span> ·{" "}
        {w.who === "OWNER" || turn ? t("stepGuide.yourTurn") : t("stepGuide.tubeforgeTurn")}
      </p>
      <p>{todo}</p>
      {w.progress && <JobProgress job={w.progress} compact />}
      {!onCurrentPage && firstHere && hereIndex > index && (
        <p className="rounded-lg bg-info-soft px-3 py-2 text-info-text" data-testid="step-guide-later">
          {t("stepGuide.later", { n: hereIndex + 1, step: firstHere.label })}
        </p>
      )}
      {!onCurrentPage && firstHere && hereIndex >= 0 && hereIndex < index && (
        <p className="text-muted" data-testid="step-guide-done">
          {t("stepGuide.done", { step: firstHere.label })}
        </p>
      )}
      {onCurrentPage ? (
        <p className="font-medium text-ok-text" data-testid="step-guide-here">
          {turn ? t("stepGuide.hereYou") : t("stepGuide.here")}
        </p>
      ) : (
        <Link
          to={w.page}
          data-testid="step-guide-go"
          className="inline-block rounded-lg bg-accent px-3 py-2 font-medium text-accent-fg"
        >
          {t("stepGuide.go", { step: w.station_label })}
        </Link>
      )}
    </section>
  );
}
