import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { ProblemDisplay } from "../components/ProblemDisplay";
import { StateCard } from "../components/StateCard";
import { Tabs } from "../components/Tabs";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card, type Tone } from "../components/ui";
import { t } from "../i18n";
import { api, call, idempotencyKey, type Schemas } from "../lib/api/client";
import { useSelectedChannel } from "../lib/channel";
import { useChannels } from "../lib/useBackend";
import { CommentsTab } from "./CommentsTab";
import { asProblem, LoadingSkeleton, PageTitle, SafetyNote } from "./PageView";
import { getPage } from "./registry";

type Suggestion = Schemas["GrowthSuggestionOut"];
type Decision = Schemas["GrowthDecisionIn"]["decision"];
type Tab = "suggestions" | "comments";
const TABS: readonly Tab[] = ["suggestions", "comments"];

const STATE_TONE: Record<Suggestion["state"], Tone> = {
  NEW: "info",
  ACCEPTED: "ok",
  REJECTED: "neutral",
  APPLIED: "ok",
};

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

function kindLabel(kind: string): string {
  const key = `growth.kind.${kind}`;
  const label = t(key);
  return label === key ? kind : label;
}

function SuggestionCard({
  item,
  channelId,
  busy,
  onDecide,
}: {
  item: Suggestion;
  channelId: string;
  busy: boolean;
  onDecide: (decision: Decision) => void;
}) {
  const open = item.state === "NEW";
  return (
    <article
      className="space-y-3 rounded-xl border border-line bg-surface p-4"
      data-testid="growth-suggestion"
      aria-label={kindLabel(item.kind)}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="info">{kindLabel(item.kind)}</Badge>
        {!open && <Badge tone={STATE_TONE[item.state]}>{t(`growth.state.${item.state}`)}</Badge>}
      </div>
      <p className="text-sm font-medium">{item.suggestion}</p>
      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t("growth.basedOn")}</p>
        <ul className="mt-1 space-y-1 text-sm" data-testid="growth-evidence">
          {item.evidence.map((e) => (
            <li key={e.fact_id}>
              <span className="font-medium">{e.metric}:</span> {e.value}
              {e.comparison && (
                <span className="text-muted">
                  {" "}
                  — {t("growth.comparedWith", { comparison: e.comparison })}
                </span>
              )}
            </li>
          ))}
        </ul>
      </div>
      {item.experiment && (
        <p className="text-sm">
          <span className="font-medium">{t("growth.experiment")}</span> {item.experiment}
        </p>
      )}
      {item.idea && (
        <div className="rounded-lg border border-line p-3 text-sm" data-testid="growth-idea">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t("growth.idea")}</p>
          <p className="font-medium">{item.idea.title}</p>
          <p className="text-muted">
            {t(`growth.ideaFormat.${item.idea.format}`)} · {item.idea.angle}
          </p>
        </div>
      )}
      {open ? (
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" disabled={busy} onClick={() => onDecide("ACCEPT")}>
            {item.idea ? t("growth.acceptIdea") : t("actions.accept")}
          </Button>
          <Button disabled={busy} onClick={() => onDecide("REJECT")}>
            {t("actions.reject")}
          </Button>
        </div>
      ) : (
        item.idea_id && (
          <Link className="text-sm text-accent underline" to={`/channels/${channelId}/ideas`}>
            {t("growth.openIdeas")}
          </Link>
        )
      )}
    </article>
  );
}

/** Page 24 — Growth & Optimization Center: A27's evidence-backed suggestions (Phase 13 step C) and
 * the A28 comment assistant (step D, `?tab=comments`). */
export function GrowthPage() {
  const page = getPage("growth");
  const { channelId } = useSelectedChannel();
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get("tab") === "comments" ? "comments" : "suggestions";
  const setTab = (next: Tab) => setParams(next === "comments" ? { tab: "comments" } : {}, { replace: true });
  const channels = useChannels();
  const toast = useToast();
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: ["page", "growth", channelId],
    enabled: channelId !== undefined,
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/growth/suggestions", { params: { query: { channel_id: channelId ?? "" } } }),
      ),
  });
  const run = useMutation({
    mutationFn: () =>
      call(() =>
        api.POST("/api/v1/channels/{channel_id}/growth/run", {
          params: { path: { channel_id: channelId ?? "" } },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      ),
    onSuccess: (r) => toast(r.job_id === null ? t("growth.runWaiting") : t("growth.runQueued")),
    onError: (e) => toast(asProblem(e).detail ?? asProblem(e).title, "danger"),
  });
  const decide = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: Decision }) =>
      call(() =>
        api.POST("/api/v1/growth/suggestions/{suggestion_id}/decision", {
          params: { path: { suggestion_id: id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { decision },
        }),
      ),
    onSuccess: (r) => {
      toast(
        r.state === "REJECTED"
          ? t("growth.rejected")
          : r.idea_id
            ? t("growth.acceptedIdea")
            : t("growth.accepted"),
      );
      void qc.invalidateQueries({ queryKey: ["page", "growth"] });
    },
    onError: (e) => {
      toast(asProblem(e).detail ?? asProblem(e).title, "danger");
      void qc.invalidateQueries({ queryKey: ["page", "growth"] });
    },
  });
  const data = query.data;
  const open = data?.items.filter((i) => i.state === "NEW") ?? [];
  const done = data?.items.filter((i) => i.state !== "NEW") ?? [];
  const canRun = data !== undefined && data.permission && data.ready;
  const card = (item: Suggestion) => (
    <SuggestionCard
      key={item.id}
      item={item}
      channelId={data?.channel_id ?? ""}
      busy={decide.isPending}
      onDecide={(decision) => decide.mutate({ id: item.id, decision })}
    />
  );

  return (
    <div className="space-y-4" data-testid="page-growth">
      <PageTitle page={page}>
        {tab === "suggestions" && (
          <Button
            variant="primary"
            onClick={() => run.mutate()}
            disabled={!canRun || run.isPending}
            data-testid="run-growth"
          >
            {t("actions.getSuggestions")}
          </Button>
        )}
      </PageTitle>
      {page.safety && <SafetyNote />}
      {channels.isSuccess && channelId === undefined && <StateCard message={t("growth.noChannel")} />}
      {channelId !== undefined && (
        <Tabs
          tabs={TABS}
          value={tab}
          onChange={setTab}
          label={t("growth.tabs")}
          labelOf={(x) => t(`growth.tab.${x}`)}
          header={{ hash: false, iconOf: (x) => (({ suggestions: "chart", comments: "mail" }) as const)[x] }}
        >
          {tab === "comments" ? (
            <CommentsTab channelId={channelId} />
          ) : (
            <>
              <p className="text-sm text-muted">{t("growth.howItWorks")}</p>
              {query.isPending && <LoadingSkeleton />}
              {query.isError && (
                <ProblemDisplay problem={asProblem(query.error)} onRetry={() => void query.refetch()} />
              )}
              {data && !data.permission && data.items.length === 0 && (
                <div className="space-y-2" data-testid="growth-permission">
                  <StateCard message={t("growth.permission")} />
                  <p className="text-center text-sm">
                    <Link className="text-accent underline" to="/analytics">
                      {t("growth.openAnalytics")}
                    </Link>
                  </p>
                </div>
              )}
              {data?.permission && data.items.length === 0 && (
                <StateCard
                  message={
                    data.ready ? t("pages.growth.empty") : t("growth.notReady", { reason: data.reason ?? "" })
                  }
                  actionLabel={data.ready ? t("actions.getSuggestions") : undefined}
                  onAction={data.ready ? () => run.mutate() : undefined}
                />
              )}
              {data && data.items.length > 0 && (
                <div data-testid="state-success" className="space-y-4">
                  {data.last_run_at && (
                    <p className="text-xs text-muted">
                      {t("growth.lastRun", { when: when(data.last_run_at) })}
                    </p>
                  )}
                  {!data.ready && data.reason && (
                    <p className="text-sm text-muted">{t("growth.notReady", { reason: data.reason })}</p>
                  )}
                  {open.length > 0 && (
                    <Card title={t("growth.waiting", { n: open.length })}>
                      <div className="grid gap-3 lg:grid-cols-2">{open.map(card)}</div>
                    </Card>
                  )}
                  {done.length > 0 && (
                    <Card title={t("growth.decided")}>
                      <div className="grid gap-3 lg:grid-cols-2">{done.map(card)}</div>
                    </Card>
                  )}
                </div>
              )}
            </>
          )}
        </Tabs>
      )}
      {channels.isPending && <LoadingSkeleton />}
    </div>
  );
}
