import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { AreaChart } from "../components/charts";
import { DataTable } from "../components/DataTable";
import { Meter } from "../components/Meter";
import { ProblemDisplay } from "../components/ProblemDisplay";
import { StatTile } from "../components/StatTile";
import { StateCard } from "../components/StateCard";
import { useToast } from "../components/Toasts";
import { Button, Card } from "../components/ui";
import { hasKey, t } from "../i18n";
import { api, call, idempotencyKey, type Schemas } from "../lib/api/client";
import { useSelectedChannel } from "../lib/channel";
import { useChannels } from "../lib/useBackend";
import { asProblem, LoadingSkeleton, PageTitle, SafetyNote } from "./PageView";
import { SectionMenu } from "../components/SectionMenu";
import { getPage } from "./registry";

type AnalyticsOut = Schemas["AnalyticsOut"];
type Totals = Schemas["AnalyticsTotalsOut"];
const PERIODS = [7, 28, 90] as const;
type Period = (typeof PERIODS)[number];

const num = (n: number) => n.toLocaleString("en-US");

function duration(s: number): string {
  const m = Math.floor(s / 60);
  return `${String(m)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
}

/** "+12%" against the previous period, or nothing when there is no previous period to compare. */
function change(now: number, before: number | null | undefined): { delta?: string; good?: boolean } {
  if (before === null || before === undefined || before === 0) return {};
  const pct = Math.round(((now - before) / before) * 100);
  return { delta: `${pct >= 0 ? "+" : ""}${String(pct)}%`, good: pct >= 0 };
}

function Tiles({ data }: { data: AnalyticsOut }) {
  const { totals: n, previous: p } = data;
  const net = (x: Totals) => x.subscribers_gained - x.subscribers_lost;
  const tiles: { key: string; value: string; hint?: string | undefined; delta?: string; good?: boolean }[] = [
    { key: "views", value: num(n.views ?? 0), ...change(n.views ?? 0, p?.views) },
    {
      key: "engagedViews",
      value: n.engaged_views === null || n.engaged_views === undefined ? "—" : num(n.engaged_views),
      hint:
        n.engaged_views === null || n.engaged_views === undefined ? t("analytics.notReported") : undefined,
      ...(n.engaged_views !== null && n.engaged_views !== undefined
        ? change(n.engaged_views, p?.engaged_views)
        : {}),
    },
    {
      key: "watchHours",
      value: (n.watch_hours ?? 0).toFixed(1),
      ...change(n.watch_hours ?? 0, p?.watch_hours),
    },
    { key: "avd", value: duration(n.average_view_duration_s ?? 0) },
    {
      key: "subscribers",
      value: `${net(n) >= 0 ? "+" : ""}${num(net(n))}`,
      hint: t("analytics.subscribersHint", {
        gained: num(n.subscribers_gained ?? 0),
        lost: num(n.subscribers_lost ?? 0),
      }),
    },
    { key: "likes", value: num(n.likes ?? 0), ...change(n.likes ?? 0, p?.likes) },
  ];
  return (
    <div
      className="tf-stagger flex gap-3 overflow-x-auto pb-1"
      role="group"
      aria-label={t("states.summary")}
      tabIndex={0}
    >
      {tiles.map((s) => (
        <StatTile
          key={s.key}
          label={t(`analytics.tiles.${s.key}`)}
          value={s.value}
          hint={s.hint}
          delta={s.delta}
          deltaGood={s.good}
          trend={s.key === "views" ? data.daily.map((d) => d.views) : undefined}
          icon="grow"
        />
      ))}
    </div>
  );
}

/** Asks Google for the extra "YouTube Analytics" permission (incremental consent, read only). */
function AllowAnalytics({ channelId }: { channelId: string }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const allow = async () => {
    setBusy(true);
    try {
      const r = await call(() =>
        api.POST("/api/v1/channels/{channel_id}/oauth/incremental", {
          params: { path: { channel_id: channelId } },
          body: { features: ["analytics"] },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      );
      window.location.assign(r.authorization_url); // Google's consent page; it returns to /oauth/callback
    } catch (e) {
      toast(asProblem(e).detail ?? asProblem(e).title, "danger");
      setBusy(false);
    }
  };
  return (
    <Card title={t("analytics.permissionTitle")}>
      <div data-testid="analytics-permission" className="space-y-3 text-sm">
        <p>{t("analytics.permissionBody")}</p>
        <ol className="list-decimal space-y-1 ps-5">
          <li>{t("analytics.permissionStep1")}</li>
          <li>{t("analytics.permissionStep2")}</li>
          <li>{t("analytics.permissionStep3")}</li>
        </ol>
        <Button variant="primary" onClick={() => void allow()} disabled={busy} data-testid="allow-analytics">
          {t("analytics.allow")}
        </Button>
      </div>
    </Card>
  );
}

function Dashboard({ data }: { data: AnalyticsOut }) {
  return (
    <div data-testid="state-success" className="space-y-4">
      <p className="text-sm text-muted" data-testid="analytics-range">
        {t("analytics.range", { start: data.start ?? "", end: data.end ?? "" })}
        {data.last_fetched_at &&
          ` · ${t("analytics.fetched", { when: new Date(data.last_fetched_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) })}`}
      </p>
      <Tiles data={data} />
      <p className="rounded-lg bg-info-soft px-3 py-2 text-sm text-info-text">{t("analytics.viewsNote")}</p>
      {/* Owner request 2026-12-28: the totals stay on top; each card opens from the header menu. */}
      <SectionMenu
        label={t("analytics.menu")}
        home="daily"
        sections={[
          {
            id: "daily",
            label: t("analytics.dailyViews"),
            icon: "chart",
            content: (
              <Card title={t("analytics.dailyViews")}>
                <AreaChart
                  label={t("analytics.dailyViews")}
                  data={data.daily.map((d) => ({ date: d.date, views: d.views }))}
                />
              </Card>
            ),
          },
          {
            id: "sources",
            label: t("analytics.sources"),
            icon: "globe",
            content: (
              <Card title={t("analytics.sources")}>
                {data.traffic_sources.length === 0 ? (
                  <p className="text-sm text-muted">{t("analytics.noSources")}</p>
                ) : (
                  <div className="space-y-3" data-testid="traffic-sources">
                    {data.traffic_sources.map((s) => (
                      <Meter
                        key={s.source}
                        label={`${hasKey(`analytics.source.${s.source}`) ? t(`analytics.source.${s.source}`) : s.source} · ${String(s.share_pct)}%`}
                        value={s.views}
                        max={data.totals.views ?? 0}
                      />
                    ))}
                  </div>
                )}
              </Card>
            ),
          },
          {
            id: "top-videos",
            label: t("analytics.topVideos"),
            icon: "video",
            content: (
              <Card title={t("analytics.topVideos")}>
                {data.top_videos.length === 0 ? (
                  <p className="text-sm text-muted">{t("analytics.noVideos")}</p>
                ) : (
                  <DataTable
                    caption={t("analytics.topVideos")}
                    columns={[
                      { key: "title", label: t("columns.title") },
                      { key: "views", label: t("columns.views") },
                      { key: "engagedViews", label: t("columns.engagedViews") },
                      { key: "watchTime", label: t("columns.watchTime") },
                      { key: "avd", label: t("columns.avd") },
                      { key: "viewed", label: t("analytics.viewedPct") },
                    ]}
                    rows={data.top_videos.map((v) => ({
                      id: v.youtube_video_id,
                      title: v.title ?? t("analytics.madeElsewhere", { id: v.youtube_video_id }),
                      views: num(v.views),
                      engagedViews: v.engaged_views === null ? "—" : num(v.engaged_views),
                      watchTime: (v.watch_minutes / 60).toFixed(1),
                      avd: duration(v.average_view_duration_s),
                      viewed: v.average_view_pct === null ? "—" : `${v.average_view_pct.toFixed(0)}%`,
                    }))}
                  />
                )}
              </Card>
            ),
          },
        ]}
      />
      <p className="text-xs text-muted" data-testid="no-ctr">
        {t("analytics.noCtr")}
      </p>
    </div>
  );
}

/** Page 23 — Analytics Dashboard (real since Phase 13 step B): the selected channel's own numbers. */
export function AnalyticsPage() {
  const page = getPage("analytics");
  const { channelId } = useSelectedChannel();
  const channels = useChannels();
  const toast = useToast();
  const qc = useQueryClient();
  const [days, setDays] = useState<Period>(28);
  const query = useQuery({
    queryKey: ["page", "analytics", channelId, days],
    enabled: channelId !== undefined,
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/channels/{channel_id}/analytics", {
          params: { path: { channel_id: channelId ?? "" }, query: { days } },
        }),
      ),
  });
  const refresh = useMutation({
    mutationFn: () =>
      call(() =>
        api.POST("/api/v1/channels/{channel_id}/analytics/refresh", {
          params: { path: { channel_id: channelId ?? "" } },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      ),
    onSuccess: (r) => {
      toast(r.job_id === null ? t("analytics.refreshWaiting") : t("analytics.refreshQueued"));
      void qc.invalidateQueries({ queryKey: ["page", "analytics"] });
    },
    onError: (e) => toast(asProblem(e).detail ?? asProblem(e).title, "danger"),
  });
  const data = query.data;
  const ready = data?.connected === true && data.permission;

  return (
    <div className="space-y-4" data-testid="page-analytics">
      <PageTitle page={page}>
        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label={t("analytics.period")}
            className="flex gap-1 rounded-xl border border-line bg-surface p-1"
          >
            {PERIODS.map((p) => (
              <button
                key={p}
                type="button"
                aria-pressed={days === p}
                onClick={() => setDays(p)}
                className={`rounded-lg px-3 py-1.5 text-sm font-medium ${days === p ? "bg-accent text-accent-fg" : "text-muted hover:text-fg"}`}
              >
                {t("analytics.days", { n: p })}
              </button>
            ))}
          </div>
          <Button
            variant="primary"
            onClick={() => refresh.mutate()}
            disabled={!ready || refresh.isPending}
            data-testid="refresh-analytics"
          >
            {t("actions.refreshAnalytics")}
          </Button>
        </div>
      </PageTitle>
      {page.safety && <SafetyNote />}
      {channels.isSuccess && channelId === undefined && <StateCard message={t("analytics.noChannel")} />}
      {(channels.isPending || (channelId !== undefined && query.isPending)) && <LoadingSkeleton />}
      {query.isError && (
        <ProblemDisplay problem={asProblem(query.error)} onRetry={() => void query.refetch()} />
      )}
      {data && !data.connected && (
        <div className="space-y-2">
          <StateCard message={t("analytics.notConnected")} />
          <p className="text-center text-sm">
            <Link className="text-accent underline" to={`/channels/${data.channel_id}/onboarding`}>
              {t("analytics.openSetup")}
            </Link>
          </p>
        </div>
      )}
      {data?.connected && !data.permission && <AllowAnalytics channelId={data.channel_id} />}
      {ready && data.daily.length === 0 && (
        <StateCard
          message={t("pages.analytics.empty")}
          actionLabel={t("actions.refreshAnalytics")}
          onAction={() => refresh.mutate()}
        />
      )}
      {ready && data.daily.length > 0 && <Dashboard data={data} />}
    </div>
  );
}
