import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "../../components/Toasts";
import { Link, useNavigate } from "react-router";
import { JobProgress } from "../../components/JobProgress";
import { ProblemDisplay } from "../../components/ProblemDisplay";
import { StateCard } from "../../components/StateCard";
import { Badge, Button, Card } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, idempotencyKey } from "../../lib/api/client";
import { useChannels } from "../../lib/useBackend";
import { problemText } from "../channels/common";
import { useSelectedChannel } from "../../lib/channel";
import { asProblem, LoadingSkeleton, PageTitle } from "../PageView";
import { getPage } from "../registry";

/** /projects — the menu link of Script Studio: the selected channel's video projects. */
export function ProjectsIndexPage() {
  const { channelId } = useSelectedChannel();
  const navigate = useNavigate();
  const projects = useQuery({
    queryKey: ["projects", channelId ?? "all"],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects", {
          params: { query: { limit: 100, ...(channelId ? { channel_id: channelId } : {}) } },
        }),
      ),
    refetchInterval: (q) =>
      q.state.data?.items.some((p) => p.progress && ["QUEUED", "RUNNING"].includes(p.progress.status))
        ? 3000
        : false,
  });
  // Cancelled videos are listed on their own, from every channel (owner report 2027-01-02).
  const list = (projects.data?.items ?? []).filter((p) => p.state !== "CANCELLED");
  return (
    <div className="space-y-4" data-testid="page-projects">
      <PageTitle page={getPage("script")} />
      <p className="text-sm text-muted">
        {t("projectsPage.hint")}{" "}
        <Link className="text-accent underline" to="/pipeline">
          {t("projectsPage.pipeline")}
        </Link>
      </p>
      {projects.isPending && <LoadingSkeleton />}
      {projects.isError && (
        <ProblemDisplay problem={asProblem(projects.error)} onRetry={() => void projects.refetch()} />
      )}
      {projects.data && list.length === 0 && !projects.data.items.some((p) => p.state === "CANCELLED") && (
        <StateCard
          message={t("projectsPage.empty")}
          actionLabel={t("projectsPage.emptyAction")}
          onAction={() => {
            if (channelId) void navigate(`/channels/${channelId}/ideas`);
          }}
        />
      )}
      {list.length > 0 && (
        <Card>
          <ul className="divide-y divide-line" data-testid="project-list">
            {list.map((p) => (
              <li key={p.id} className="space-y-1.5 py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Link
                    className="font-medium text-accent underline"
                    to={`/projects/${p.id}/script`}
                    dir="auto"
                  >
                    {p.working_title}
                  </Link>
                  <span className="flex items-center gap-2 text-sm">
                    <Badge tone="neutral">{t(`content.format.${p.format}`)}</Badge>
                    <Badge tone="info">{t(`content.projectState.${p.state}`)}</Badge>
                  </span>
                </div>
                {p.progress && (
                  <div className="max-w-md">
                    <JobProgress job={p.progress} compact />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
      <CancelledVideos />
    </div>
  );
}

/** The chosen channel's cancelled videos, each with "Reopen this video" (owner report 2027-01-02,
 * ADR-0056; work stays channel by channel). It comes back paused; Resume continues. Cancelled videos of
 * other channels are only named, with their channel, so the owner knows which channel to choose. */
export function CancelledVideos() {
  const { channelId } = useSelectedChannel();
  const toast = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const channels = useChannels();
  const cancelled = useQuery({
    queryKey: ["projects", "cancelled"],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects", {
          params: { query: { limit: 100, state: "CANCELLED", include_tests: true } },
        }),
      ),
  });
  const all = cancelled.data?.items ?? [];
  const items = all.filter((p) => !channelId || p.channel_id === channelId);
  const elsewhere = all.filter((p) => channelId && p.channel_id !== channelId);
  if (all.length === 0) return null;
  const channelName = (id: string) => channels.data?.items.find((c) => c.id === id)?.name ?? "";
  const reopen = async (id: string) => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/commands/{cmd}", {
          params: { path: { project_id: id, cmd: "reopen" } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: {},
        }),
      );
      toast(t("scriptPage.done.reopen"));
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      void navigate(`/projects/${id}/script`);
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <Card title={t("projectsPage.cancelledTitle")}>
      <p className="mb-2 text-sm text-muted">
        {items.length > 0 ? t("projectsPage.cancelledHint") : t("projectsPage.cancelledNone")}
      </p>
      {elsewhere.length > 0 && (
        <p className="mb-2 text-sm" data-testid="cancelled-elsewhere">
          {t("projectsPage.cancelledElsewhere", {
            list: elsewhere
              .map((p) => `“${p.working_title}” (${channelName(p.channel_id) || "?"})`)
              .join(", "),
          })}
        </p>
      )}
      <ul className="divide-y divide-line" data-testid="cancelled-list">
        {items.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span className="min-w-0">
              <span className="font-medium" dir="auto">
                {p.working_title}
              </span>
            </span>
            <Button variant="secondary" onClick={() => void reopen(p.id)}>
              {t("scriptPage.cmd.reopen")}
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}
