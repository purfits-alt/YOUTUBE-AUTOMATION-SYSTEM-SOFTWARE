import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Dialog } from "../components/Dialog";
import { useFold } from "../components/Fold";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card } from "../components/ui";
import { t } from "../i18n";
import { api, call, idempotencyKey, ProblemError } from "../lib/api/client";
import type { components } from "../lib/api/schema";

/**
 * Client portals and earnings (Phase 15T step T5, ADR-0055, TEAM_ROLES_PLAN §5).
 *
 * - Team member PC: Settings › Client portal. Send a connected channel to the Admin; only an approved
 *   channel uploads from this PC.
 * - Admin PC: Settings › Channels waiting for approval, and Users and roles › person › Client portal
 *   (their channels, numbers, estimated earnings, PC and work). Approve needs the channel connected here
 *   with the owner's own sign-in and the tick "I am an Owner of this channel".
 */
type MyChannel = components["schemas"]["MyChannelOut"];
type PortalChannel = components["schemas"]["PortalChannelOut"];

function problem(e: unknown): string {
  return e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : t("states.errorTitle");
}

const TONE = {
  NOT_SENT: "neutral",
  PENDING: "warn",
  APPROVED: "ok",
  REJECTED: "danger",
  REMOVED: "danger",
} as const;

function money(v: number | null | undefined): string {
  return v == null ? "—" : `$${v.toFixed(2)}`;
}

function num(v: number | null | undefined): string {
  return v == null ? "—" : v.toLocaleString();
}

// ------------------------------------------------------------------------------- team member PC
export function MyPortalCard() {
  const qc = useQueryClient();
  const toast = useToast();
  const portal = useQuery({
    queryKey: ["my-portal"],
    queryFn: () => call(() => api.GET("/api/v1/team/portal")),
  });
  const [busy, setBusy] = useState<string | null>(null);
  const fold = useFold(portal.data?.channels ?? []);
  const send = async (c: MyChannel) => {
    setBusy(c.id);
    try {
      await call(() =>
        api.POST("/api/v1/team/portal/{channel_id}/send", { params: { path: { channel_id: c.id } } }),
      );
      toast(t("portal.sent", { name: c.name }));
    } catch (e) {
      toast(problem(e), "danger");
    } finally {
      setBusy(null);
      void qc.invalidateQueries({ queryKey: ["my-portal"] });
    }
  };
  const check = async () => {
    setBusy("check");
    try {
      await call(() => api.POST("/api/v1/team/hub-check"));
    } catch (e) {
      toast(problem(e), "danger");
    } finally {
      setBusy(null);
      void qc.invalidateQueries({ queryKey: ["my-portal"] });
    }
  };
  const data = portal.data;
  return (
    <Card title={t("portal.myTitle")}>
      <div className="space-y-3" data-testid="my-portal">
        <p className="text-muted">{t("portal.myIntro")}</p>
        {portal.isError && <p role="alert">{problem(portal.error)}</p>}
        {data && !data.linked && (
          <p className="text-sm" role="status" data-testid="portal-not-linked">
            {t("portal.notLinked")}
          </p>
        )}
        {data && data.channels.length === 0 && <p className="text-sm text-muted">{t("portal.none")}</p>}
        {data && data.channels.length > 0 && (
          <>
            <ul className="divide-y divide-line">
              {fold.shown.map((c) => (
                <li
                  key={c.id}
                  className="flex flex-wrap items-center gap-2 py-2"
                  data-testid={`my-channel-${c.id}`}
                >
                  <span className="min-w-48 flex-1">
                    <span className="font-medium">{c.name}</span>{" "}
                    {c.youtube_handle && <span className="text-sm text-muted">{c.youtube_handle}</span>}
                    <span className="block text-xs text-muted">
                      {c.can_upload ? t("portal.canUpload") : t("portal.cannotUpload")}
                    </span>
                    {c.problem && (
                      <span className="block text-xs text-danger" role="alert">
                        {c.problem}
                      </span>
                    )}
                  </span>
                  <Badge tone={TONE[c.status]}>{t(`portal.status.${c.status}`)}</Badge>
                  {["NOT_SENT", "REJECTED", "REMOVED"].includes(c.status) && (
                    <Button
                      variant="primary"
                      onClick={() => void send(c)}
                      disabled={!data.linked || !c.youtube_channel_id || busy !== null}
                      title={c.youtube_channel_id ? undefined : t("portal.connectFirst")}
                    >
                      {t("portal.send")}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
            {fold.toggle}
          </>
        )}
        {data?.linked && (
          <Button onClick={() => void check()} disabled={busy !== null}>
            {t("portal.checkNow")}
          </Button>
        )}
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">{t("portal.howTitle")}</summary>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-muted">
            <li>{t("portal.how1")}</li>
            <li>{t("portal.how2")}</li>
            <li>{t("portal.how3")}</li>
            <li>{t("portal.how4")}</li>
          </ol>
        </details>
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------------------------ Admin PC
function PortalRow({
  c,
  onChanged,
  showPerson,
}: {
  c: PortalChannel;
  onChanged: () => void;
  showPerson?: boolean;
}) {
  const toast = useToast();
  const [tick, setTick] = useState(false);
  const [busy, setBusy] = useState(false);
  const act = async (what: "approve" | "reject" | "remove") => {
    setBusy(true);
    try {
      const path = { params: { path: { request_id: c.id } } };
      if (what === "approve") {
        await call(() =>
          api.POST("/api/v1/team/channel-requests/{request_id}/approve", {
            ...path,
            body: { owner_confirmed: tick },
          }),
        );
      } else if (what === "reject") {
        await call(() => api.POST("/api/v1/team/channel-requests/{request_id}/reject", path));
      } else {
        await call(() => api.POST("/api/v1/team/channel-requests/{request_id}/remove", path));
      }
      toast(t(`portal.done.${what}`, { name: c.title }));
      onChanged();
    } catch (e) {
      toast(problem(e), "danger");
    } finally {
      setBusy(false);
    }
  };
  const allowEarnings = async () => {
    if (!c.channel_id) return;
    const channelId = c.channel_id;
    setBusy(true);
    try {
      const r = await call(() =>
        api.POST("/api/v1/channels/{channel_id}/oauth/incremental", {
          params: { path: { channel_id: channelId } },
          body: { features: ["analytics", "earnings"] },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      );
      window.location.assign(r.authorization_url); // Google's consent page; it returns to /oauth/callback
    } catch (e) {
      toast(problem(e), "danger");
      setBusy(false);
    }
  };
  return (
    <li className="space-y-2 py-3" data-testid={`portal-${c.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-48 flex-1">
          <span className="font-medium">{c.title}</span>{" "}
          {c.handle && <span className="text-sm text-muted">{c.handle}</span>}
          {showPerson && (
            <span className="block text-xs text-muted">{t("portal.from", { name: c.user_name })}</span>
          )}
        </span>
        <Badge tone={TONE[c.status]}>{t(`portal.status.${c.status}`)}</Badge>
        <Badge tone={c.connected_here ? "ok" : "warn"}>
          {t(c.connected_here ? "portal.connectedHere" : "portal.notConnectedHere")}
        </Badge>
      </div>
      {c.status === "APPROVED" && (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4" data-testid="portal-numbers">
          <div>
            <dt className="text-xs text-muted">{t("portal.views28")}</dt>
            <dd>{num(c.views_28d)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted">{t("portal.watch28")}</dt>
            <dd>{num(c.watch_minutes_28d)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted">{t("portal.subs28")}</dt>
            <dd>{num(c.subscribers_28d)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted">{t("portal.work")}</dt>
            <dd>
              {t("portal.workValue", {
                made: c.work.made,
                approved: c.work.approved,
                published: c.work.published,
              })}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted">
              {t("portal.lastDay", { day: c.earnings_last_day_date ?? "—" })}
            </dt>
            <dd data-testid="earn-day">{money(c.earnings_last_day)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted">{t("portal.month")}</dt>
            <dd data-testid="earn-month">{money(c.earnings_month)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted">{t("portal.lifetime")}</dt>
            <dd data-testid="earn-lifetime">{money(c.earnings_lifetime)}</dd>
          </div>
        </dl>
      )}
      {c.status === "APPROVED" && !c.earnings_allowed && (
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted">{t("portal.earningsOff")}</span>
          <Button onClick={() => void allowEarnings()} disabled={busy || !c.connected_here}>
            {t("portal.allowEarnings")}
          </Button>
        </p>
      )}
      {c.status === "APPROVED" && c.earnings_allowed && c.earnings_lifetime == null && (
        <p className="text-sm text-muted">{t("portal.notMonetised")}</p>
      )}
      {c.status !== "APPROVED" && (
        <div className="space-y-2 text-sm">
          {!c.connected_here && <p className="text-muted">{t("portal.connectHint", { name: c.title })}</p>}
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={tick}
              onChange={(e) => setTick(e.target.checked)}
              data-testid="owner-tick"
            />
            {t("portal.ownerTick")}
          </label>
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" onClick={() => void act("approve")} disabled={busy || !tick}>
              {t("portal.approve")}
            </Button>
            {c.status === "PENDING" && (
              <Button onClick={() => void act("reject")} disabled={busy}>
                {t("portal.reject")}
              </Button>
            )}
          </div>
        </div>
      )}
      {c.status === "APPROVED" && (
        <Button variant="danger" onClick={() => void act("remove")} disabled={busy}>
          {t("portal.remove")}
        </Button>
      )}
    </li>
  );
}

/** Settings › Channels waiting for approval (Admin PC): every member's channels. */
export function PortalQueueCard() {
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["channel-requests"],
    queryFn: () => call(() => api.GET("/api/v1/team/channel-requests")),
  });
  const fold = useFold(list.data?.items ?? []);
  const changed = () => void qc.invalidateQueries({ queryKey: ["channel-requests"] });
  return (
    <Card title={t("portal.queueTitle")}>
      <div className="space-y-3" data-testid="portal-queue">
        <p className="text-muted">{t("portal.queueIntro")}</p>
        {list.isError && <p role="alert">{problem(list.error)}</p>}
        {list.data && (
          <p className="text-sm" data-testid="portal-pending">
            {t("portal.pending", { n: list.data.pending })}
          </p>
        )}
        {list.data && list.data.items.length === 0 && (
          <p className="text-sm text-muted">{t("portal.queueEmpty")}</p>
        )}
        {list.data && list.data.items.length > 0 && (
          <>
            <ul className="divide-y divide-line">
              {fold.shown.map((c) => (
                <PortalRow key={c.id} c={c} onChanged={changed} showPerson />
              ))}
            </ul>
            {fold.toggle}
          </>
        )}
      </div>
    </Card>
  );
}

/** Users and roles › person › Client portal (Admin PC): their channels, numbers, earnings, PC, work. */
export function PersonPortal({
  userId,
  name,
  onClose,
}: {
  userId: string;
  name: string;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const person = useQuery({
    queryKey: ["person-portal", userId],
    queryFn: () =>
      call(() => api.GET("/api/v1/users/{user_id}/portal", { params: { path: { user_id: userId } } })),
  });
  const changed = () => {
    void qc.invalidateQueries({ queryKey: ["person-portal", userId] });
    void qc.invalidateQueries({ queryKey: ["channel-requests"] });
  };
  const data = person.data;
  const fold = useFold(data?.channels ?? []);
  return (
    <Dialog open title={t("portal.personTitle", { name })} onClose={onClose} testId="person-portal">
      <div className="space-y-3">
        {person.isError && <p role="alert">{problem(person.error)}</p>}
        {data && (
          <>
            <dl
              className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4"
              data-testid="person-totals"
            >
              <div>
                <dt className="text-xs text-muted">{t("portal.month")}</dt>
                <dd>{money(data.earnings_month)}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">{t("portal.lifetime")}</dt>
                <dd>{money(data.earnings_lifetime)}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">{t("portal.views28")}</dt>
                <dd>{num(data.views_28d)}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">{t("portal.pc")}</dt>
                <dd data-testid="person-pc">
                  {data.pc
                    ? t("portal.pcValue", {
                        code: data.pc.pc_code,
                        seen: data.pc.last_seen_at ? new Date(data.pc.last_seen_at).toLocaleString() : "—",
                        version: data.pc.last_version ?? "—",
                      })
                    : t("portal.noPc")}
                </dd>
              </div>
            </dl>
            {data.channels.length === 0 ? (
              <p className="text-sm text-muted">{t("portal.personNone")}</p>
            ) : (
              <>
                <ul className="divide-y divide-line">
                  {fold.shown.map((c) => (
                    <PortalRow key={c.id} c={c} onChanged={changed} />
                  ))}
                </ul>
                {fold.toggle}
              </>
            )}
            <p className="text-xs text-muted">{t("portal.earningsNote")}</p>
          </>
        )}
      </div>
    </Dialog>
  );
}
