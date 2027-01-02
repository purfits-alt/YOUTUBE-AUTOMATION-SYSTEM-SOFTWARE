import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useNavigate } from "react-router";
import { ProblemDisplay } from "../../components/ProblemDisplay";
import { StateCard } from "../../components/StateCard";
import { hasKey, t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import { useSelectedChannel } from "../../lib/channel";
import { isProjectId, rememberProject } from "../../lib/lastProject";
import { inputCls } from "../channels/common";
import { asProblem } from "../PageView";
import { getPage } from "../registry";
import type { PageId } from "../types";

type ProjectPage = Extract<
  PageId,
  "script" | "storyboard" | "visuals" | "voice" | "studio" | "thumbnails" | "seo" | "captions"
>;

/** The chosen channel's video projects, newest first. Cancelled ones are listed last, so they can be
 * opened and reopened (owner report 2027-01-02: the Script Studio menu opens the last video, not the
 * list, so a cancelled video could not be found). */
function useChannelProjects(channelId: string | undefined) {
  return useQuery({
    queryKey: ["projects", "switcher", channelId],
    enabled: Boolean(channelId),
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects", { params: { query: { limit: 100, channel_id: channelId ?? "" } } }),
      ),
    select: (d) => [
      ...d.items.filter((p) => p.state !== "CANCELLED"),
      ...d.items.filter((p) => p.state === "CANCELLED"),
    ],
  });
}

/** Switch between the video projects of the chosen channel on a project page (owner request
 * 2026-12-01: several videos of one channel at a time). */
export function ProjectSwitcher({ id, page }: { id: string; page: ProjectPage }) {
  const navigate = useNavigate();
  const { channelId } = useSelectedChannel();
  const projects = useChannelProjects(channelId);
  const items = projects.data ?? [];
  if (items.length === 0) return null;
  const known = items.some((p) => p.id === id);
  return (
    <label className="flex flex-wrap items-center gap-2 text-sm" data-testid="project-switcher">
      <span className="font-medium">{t("projectSwitcher.label")}</span>
      <select
        className={`${inputCls} max-w-md`}
        value={known ? id : ""}
        onChange={(e) => void navigate(getPage(page).path.replace(":id", e.target.value))}
      >
        {!known && <option value="">{t("projectSwitcher.choose")}</option>}
        {items.map((p) => (
          <option key={p.id} value={p.id}>
            {p.working_title} ·{" "}
            {hasKey(`projectSwitcher.state.${p.state}`) ? t(`projectSwitcher.state.${p.state}`) : p.state}
          </option>
        ))}
      </select>
      <span className="text-xs text-muted">{t("projectSwitcher.count", { n: items.length })}</span>
    </label>
  );
}

/** A project page's main request failed: a project the API does not know (a sample id from the menu,
 * or a deleted project) gets "choose a project" instead of a technical error (owner report 2026-11-29). */
export function ProjectProblem({
  id,
  error,
  onRetry,
  page,
}: {
  id: string;
  error: unknown;
  onRetry: () => void;
  page?: ProjectPage;
}) {
  const navigate = useNavigate();
  const problem = asProblem(error);
  // 404: no such project. A validation error on a value that is not a project id (the API answers 400).
  if (problem.status === 404 || (problem.code === "VALIDATION_ERROR" && !isProjectId(id))) {
    return (
      <div data-testid="project-missing" className="space-y-3">
        <StateCard
          message={t("projectMissing.message")}
          actionLabel={t("projectMissing.action")}
          onAction={() => void navigate("/projects")}
        />
        {page && <ProjectSwitcher id={id} page={page} />}
      </div>
    );
  }
  return <ProblemDisplay problem={problem} onRetry={onRetry} />;
}

/** Remember the project once its page loaded, for its own channel, so the menu opens it next time.
 * When it belongs to another channel than the one chosen in the top bar, say so. */
export function useRememberProject(id: string, loaded: boolean): string | undefined {
  const meta = useQuery({
    queryKey: ["project", "meta", id],
    enabled: loaded && isProjectId(id),
    queryFn: () =>
      call(() => api.GET("/api/v1/projects/{project_id}", { params: { path: { project_id: id } } })),
    staleTime: 5 * 60 * 1000,
  });
  const channelId = meta.data?.channel_id;
  useEffect(() => {
    if (loaded && channelId) rememberProject(id, channelId);
  }, [id, loaded, channelId]);
  return channelId;
}

/** Shown when the open project belongs to another channel than the one chosen in the top bar. */
export function OtherChannelNote({ projectChannel }: { projectChannel: string | undefined }) {
  const { channelId } = useSelectedChannel();
  if (!projectChannel || !channelId || projectChannel === channelId) return null;
  return (
    <p className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn-text" data-testid="other-channel">
      {t("projectSwitcher.otherChannel")}{" "}
      <Link className="underline" to="/projects">
        {t("projectMissing.action")}
      </Link>
    </p>
  );
}
