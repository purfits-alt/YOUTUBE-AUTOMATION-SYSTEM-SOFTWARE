import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ProblemDisplay } from "../../components/ProblemDisplay";
import { StateCard } from "../../components/StateCard";
import { t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import { asProblem, LoadingSkeleton, PageTitle } from "../PageView";
import { getPage } from "../registry";
import { ACTIVE, RenderCard } from "./RenderCard";
import { ChannelScopeNote, usePickedChannel } from "../../components/ChannelScope";
import { GroupMenu } from "../../components/GroupMenu";

/** Page 19 — Render Manager (Phase 9 step D): every preview and final video, its progress, waits
 * (memory, night window), quality report and actions. */
export function RendersPage() {
  const qc = useQueryClient();
  const [activeOnly, setActiveOnly] = useState(false);
  const { channelId } = usePickedChannel();
  const query = useQuery({
    queryKey: ["renders-all", activeOnly, channelId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/renders", {
          params: { query: { active: activeOnly, ...(channelId ? { channel_id: channelId } : {}) } },
        }),
      ),
    refetchInterval: (q) => ((q.state.data ?? []).some((r) => ACTIVE.includes(r.state)) ? 4000 : false),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["renders-all"] });
  const rows = query.data ?? [];
  return (
    <div className="space-y-4" data-testid="page-renders">
      <GroupMenu page={getPage("renders")} />
      <PageTitle page={getPage("renders")} />
      <p className="text-sm text-muted">{t("rendersPage.hint")}</p>
      <ChannelScopeNote />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={activeOnly} onChange={(e) => setActiveOnly(e.target.checked)} />
        {t("rendersPage.activeOnly")}
      </label>
      {query.isPending && <LoadingSkeleton />}
      {query.isError && (
        <ProblemDisplay problem={asProblem(query.error)} onRetry={() => void query.refetch()} />
      )}
      {query.isSuccess && rows.length === 0 && (
        <StateCard message={activeOnly ? t("rendersPage.noneActive") : t("pages.renders.empty")} />
      )}
      {rows.length > 0 && (
        <ul className="space-y-3" data-testid="state-success">
          {rows.map((r) => (
            <li key={r.id}>
              <RenderCard render={r} onChanged={refresh} showProject />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
