import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Icon } from "../components/icons";
import { ProblemDisplay } from "../components/ProblemDisplay";
import { StateCard } from "../components/StateCard";
import { Tabs } from "../components/Tabs";
import { useToast } from "../components/Toasts";
import { Badge, Button, type Tone } from "../components/ui";
import { t } from "../i18n";
import { api, call, ProblemError, type NotificationOut } from "../lib/api/client";
import { NotifyChannelsTab, NotifyDeliveriesTab, NotifyEventsTab } from "./NotifySettings";
import { asProblem, LoadingSkeleton, PageTitle } from "./PageView";
import { getPage } from "./registry";

const TONE: Record<NotificationOut["severity"], Tone> = { INFO: "info", WARNING: "warn", CRITICAL: "danger" };

/** Notifications come 10 at a time; each group of 10 folds open and shut (owner, 2026-12-06). */
export const NOTIFICATIONS_PER_GROUP = 10;

const TABS = ["inbox", "channels", "events", "deliveries"] as const;
type Tab = (typeof TABS)[number];
const isTab = (v: string | null): v is Tab => TABS.includes(v as Tab);

/** Page 27 — Notification Center: the in-app inbox (Phase 4) and, since Phase 14, the channels
 * (Telegram, e-mail, SEMRS push), what goes where with quiet hours, and the delivery log. */
export function NotificationsPage() {
  const page = getPage("notifications");
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab");
  const tab: Tab = isTab(raw) ? raw : "inbox";
  const setTab = (next: Tab) => setParams(next === "inbox" ? {} : { tab: next }, { replace: true });
  const qc = useQueryClient();
  const toast = useToast();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [folded, setFolded] = useState<ReadonlySet<number>>(new Set());
  const [confirmDeleteRead, setConfirmDeleteRead] = useState(false);
  const list = useInfiniteQuery({
    queryKey: ["notifications", "list", unreadOnly],
    queryFn: ({ pageParam }) =>
      call(() =>
        api.GET("/api/v1/notifications", {
          params: {
            query: {
              limit: NOTIFICATIONS_PER_GROUP,
              ...(unreadOnly ? { unread: true } : {}),
              ...(pageParam ? { cursor: pageParam } : {}),
            },
          },
        }),
      ),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["notifications"] });
  const failed = (e: unknown) => {
    if (e instanceof ProblemError) toast(e.problem.detail ?? e.problem.title, "danger");
  };
  const read = async (id: string) => {
    await call(() =>
      api.POST("/api/v1/notifications/{notification_id}/read", { params: { path: { notification_id: id } } }),
    );
    await refresh();
  };
  const readAll = async () => {
    await call(() => api.POST("/api/v1/notifications/read-all"));
    await refresh();
  };
  const remove = async (id: string) => {
    try {
      await call(() =>
        api.POST("/api/v1/notifications/{notification_id}/delete", {
          params: { path: { notification_id: id } },
        }),
      );
      toast(t("notificationsPage.deleted"), "ok");
    } catch (e) {
      failed(e);
    }
    await refresh();
  };
  const removeRead = async () => {
    try {
      const out = await call(() => api.POST("/api/v1/notifications/delete-read"));
      toast(t("notificationsPage.deletedMany", { count: out.deleted }), "ok");
    } catch (e) {
      failed(e);
    }
    setConfirmDeleteRead(false);
    await refresh();
  };
  const toggle = (group: number) =>
    setFolded((prev) => {
      const next = new Set(prev);
      if (next.has(group)) next.delete(group);
      else next.add(group);
      return next;
    });

  const groups = (list.data?.pages ?? []).map((p) => p.items).filter((items) => items.length > 0);
  const empty = list.data !== undefined && groups.length === 0;
  return (
    <div className="space-y-4" data-testid="page-notifications">
      <PageTitle page={page}>
        {tab === "inbox" && (
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} />
              {t("notificationsPage.unreadOnly")}
            </label>
            <Button onClick={() => void readAll()}>{t("actions.markAllRead")}</Button>
            <Button variant="danger" data-testid="delete-read" onClick={() => setConfirmDeleteRead(true)}>
              {t("notificationsPage.deleteRead")}
            </Button>
          </div>
        )}
      </PageTitle>
      <Tabs
        tabs={TABS}
        value={tab}
        onChange={setTab}
        label={t("notifyCenter.tabs")}
        labelOf={(x) => t(`notifyCenter.tab.${x}`)}
        header={{
          iconOf: (x) =>
            (({ inbox: "bell", channels: "mail", events: "spark", deliveries: "check" }) as const)[x],
        }}
      >
        {tab === "channels" && <NotifyChannelsTab />}
        {tab === "events" && <NotifyEventsTab />}
        {tab === "deliveries" && <NotifyDeliveriesTab />}
        {tab === "inbox" && (
          <>
            {list.isPending && <LoadingSkeleton />}
            {list.isError && (
              <ProblemDisplay problem={asProblem(list.error)} onRetry={() => void list.refetch()} />
            )}
            {empty && (
              <StateCard
                message={t("pages.notifications.empty")}
                actionLabel={t("pages.notifications.emptyAction")}
                onAction={() => void list.refetch()}
              />
            )}
            {groups.length > 0 && (
              <div data-testid="state-success" className="space-y-3">
                {groups.map((items, g) => {
                  const first = g * NOTIFICATIONS_PER_GROUP + 1;
                  const last = first + items.length - 1;
                  const open = !folded.has(g);
                  const panel = `notification-group-${g}`;
                  return (
                    <section key={g} data-testid="notification-group" className="space-y-2">
                      <button
                        type="button"
                        aria-expanded={open}
                        aria-controls={panel}
                        data-testid="notification-fold"
                        onClick={() => toggle(g)}
                        className="tf-btn-3d flex w-full items-center justify-between gap-2 rounded-lg border border-line bg-surface px-3.5 py-2 text-sm font-semibold"
                      >
                        <span>
                          {t("notificationsPage.group", { page: g + 1, first, last })}
                          {!open && (
                            <span className="ms-2 font-normal text-muted">
                              {t("notificationsPage.unreadInGroup", {
                                count: items.filter((n) => !n.read_at).length,
                              })}
                            </span>
                          )}
                        </span>
                        <span className="inline-flex items-center gap-1 font-normal text-muted">
                          {open ? t("notificationsPage.fold") : t("notificationsPage.unfold")}
                          <Icon
                            name="chevron"
                            className={`size-4 transition-transform ${open ? "rotate-180" : ""}`}
                          />
                        </span>
                      </button>
                      {open && (
                        <ul
                          id={panel}
                          className="space-y-2"
                          aria-label={t("notificationsPage.group", { page: g + 1, first, last })}
                        >
                          {items.map((n) => (
                            <li
                              key={n.id}
                              data-testid="notification"
                              className={`tf-card flex flex-wrap items-start gap-3 rounded-xl border border-line p-4 ${
                                n.read_at ? "bg-surface" : "bg-surface-2"
                              }`}
                            >
                              <Badge tone={TONE[n.severity]}>
                                {t(`notificationsPage.severity.${n.severity}`)}
                              </Badge>
                              <div className="min-w-0 flex-1">
                                <p className="font-semibold">{n.title}</p>
                                <p className="text-sm text-muted">{n.body}</p>
                                <p className="mt-1 text-xs text-muted">
                                  <time dateTime={n.created_at}>
                                    {new Date(n.created_at).toLocaleString()}
                                  </time>
                                  {n.link && (
                                    <>
                                      {" · "}
                                      <Link className="text-accent underline" to={n.link}>
                                        {t("notificationsPage.open")}
                                      </Link>
                                    </>
                                  )}
                                </p>
                              </div>
                              {n.read_at ? (
                                <Button
                                  variant="ghost"
                                  aria-label={t("notificationsPage.deleteOne", { title: n.title })}
                                  onClick={() => void remove(n.id)}
                                >
                                  {t("notificationsPage.delete")}
                                </Button>
                              ) : (
                                <Button onClick={() => void read(n.id)}>{t("actions.markRead")}</Button>
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                    </section>
                  );
                })}
                {list.hasNextPage && (
                  <div className="flex justify-center pt-1">
                    <Button
                      variant="primary"
                      data-testid="notifications-next"
                      disabled={list.isFetchingNextPage}
                      onClick={() => void list.fetchNextPage()}
                    >
                      {t("notificationsPage.next", { count: NOTIFICATIONS_PER_GROUP })}
                    </Button>
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </Tabs>
      <ConfirmDialog
        open={confirmDeleteRead}
        title={t("notificationsPage.deleteReadTitle")}
        body={t("notificationsPage.deleteReadBody")}
        confirmLabel={t("notificationsPage.deleteRead")}
        danger
        onConfirm={removeRead}
        onClose={() => setConfirmDeleteRead(false)}
        testId="delete-read-dialog"
      />
    </div>
  );
}
