import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ProblemDisplay } from "../components/ProblemDisplay";
import { StateCard } from "../components/StateCard";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card, type Tone } from "../components/ui";
import { t } from "../i18n";
import { api, call, idempotencyKey, type Schemas } from "../lib/api/client";
import { asProblem, LoadingSkeleton } from "./PageView";

type Item = Schemas["CommentSuggestionOut"];
type Action = NonNullable<Schemas["CommentDecisionIn"]["action"]>;
type Decision = Schemas["CommentDecisionIn"]["decision"];

const ACTIONS: readonly Action[] = ["REPLY", "HOLD_FOR_REVIEW", "MARK_SPAM"];
const REPLY_MAX = 1000;

const KIND_TONE: Record<NonNullable<Item["comment_kind"]>, Tone> = {
  QUESTION: "info",
  PRAISE: "ok",
  CRITICISM: "warn",
  SPAM: "danger",
  ABUSE: "danger",
  OTHER: "neutral",
};

const STATE_TONE: Record<Item["state"], Tone> = {
  NEW: "info",
  APPROVED: "ok",
  EXECUTED: "ok",
  REJECTED: "neutral",
};

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

type DecideArgs = { id: string; decision: Decision; action?: Action; reply?: string };

function CommentCard({
  item,
  busy,
  onDecide,
}: {
  item: Item;
  busy: boolean;
  onDecide: (args: DecideArgs) => void;
}) {
  const open = item.state === "NEW";
  const suggested: Action = item.suggestion_kind === "NONE" ? "REPLY" : item.suggestion_kind;
  const [action, setAction] = useState<Action>(suggested);
  const [reply, setReply] = useState(item.suggested_reply ?? "");
  const [confirm, setConfirm] = useState(false);
  const replyMissing = action === "REPLY" && reply.trim() === "";
  const approve = () =>
    onDecide({ id: item.id, decision: "APPROVE", action, ...(action === "REPLY" ? { reply } : {}) });
  return (
    <article
      className="space-y-3 rounded-xl border border-line bg-surface p-4"
      data-testid="comment-suggestion"
      aria-label={t("comments.from", { author: item.author })}
    >
      <div className="flex flex-wrap items-center gap-2">
        {item.comment_kind && (
          <Badge tone={KIND_TONE[item.comment_kind]}>{t(`comments.kind.${item.comment_kind}`)}</Badge>
        )}
        {!open && <Badge tone={STATE_TONE[item.state]}>{t(`comments.state.${item.state}`)}</Badge>}
        <span className="text-xs text-muted">
          {item.video_title ? t("comments.onVideo", { title: item.video_title }) : t("comments.onOtherVideo")}
        </span>
      </div>
      <div>
        <p className="text-sm font-medium">{item.author}</p>
        {/* The comment is untrusted text from YouTube: shown as plain text, never as HTML. */}
        <p className="whitespace-pre-wrap break-words text-sm" data-testid="comment-text">
          {item.text}
        </p>
      </div>
      <p className="text-sm">
        <span className="font-medium">{t("comments.suggestion")}</span>{" "}
        {t(`comments.suggest.${item.suggestion_kind}`)}
        {item.reason && <span className="text-muted"> — {item.reason}</span>}
      </p>
      {item.last_error && (
        <p className="text-sm text-danger-text" role="alert">
          {t("comments.lastError", { error: item.last_error })}
        </p>
      )}
      {open ? (
        <div className="space-y-2">
          <label className="block text-sm font-medium" htmlFor={`action-${item.id}`}>
            {t("comments.action")}
          </label>
          <select
            id={`action-${item.id}`}
            className="w-full rounded-md border border-line bg-bg px-3 py-2 text-sm"
            value={action}
            onChange={(e) => setAction(e.target.value as Action)}
          >
            {ACTIONS.map((a) => (
              <option key={a} value={a}>
                {t(`comments.actions.${a}`)}
              </option>
            ))}
          </select>
          {action === "REPLY" && (
            <>
              <label className="block text-sm font-medium" htmlFor={`reply-${item.id}`}>
                {t("comments.reply")}
              </label>
              <textarea
                id={`reply-${item.id}`}
                rows={3}
                maxLength={REPLY_MAX}
                value={reply}
                onChange={(e) => setReply(e.target.value)}
                className="w-full rounded-md border border-line bg-bg px-3 py-2 text-sm"
              />
              <p className="text-xs text-muted">
                {t("comments.replyHint", { n: reply.length, max: REPLY_MAX })}
              </p>
            </>
          )}
          <div className="flex flex-wrap gap-2">
            <Button
              variant={action === "MARK_SPAM" ? "danger" : "primary"}
              disabled={busy || replyMissing}
              onClick={() => (action === "MARK_SPAM" ? setConfirm(true) : approve())}
            >
              {t(`comments.approve.${action}`)}
            </Button>
            <Button disabled={busy} onClick={() => onDecide({ id: item.id, decision: "REJECT" })}>
              {t("comments.ignore")}
            </Button>
          </div>
          {confirm && (
            <ConfirmDialog
              open
              title={t("comments.spamTitle")}
              body={t("comments.spamBody")}
              confirmLabel={t("comments.approve.MARK_SPAM")}
              danger
              onConfirm={() => {
                setConfirm(false);
                approve();
              }}
              onClose={() => setConfirm(false)}
              testId="comment-spam-dialog"
            />
          )}
        </div>
      ) : (
        item.executed_reply && (
          <p className="text-sm">
            <span className="font-medium">{t("comments.yourReply")}</span> {item.executed_reply}
          </p>
        )
      )}
    </article>
  );
}

function AllowComments({ channelId }: { channelId: string }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const allow = async () => {
    setBusy(true);
    try {
      const r = await call(() =>
        api.POST("/api/v1/channels/{channel_id}/oauth/incremental", {
          params: { path: { channel_id: channelId } },
          body: { features: ["comments"] },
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
    <div data-testid="comments-permission" className="space-y-3 text-sm">
      <p>{t("comments.permissionBody")}</p>
      <Button variant="primary" onClick={() => void allow()} disabled={busy} data-testid="allow-comments">
        {t("comments.allow")}
      </Button>
    </div>
  );
}

/** Growth & Optimization Center, Comments tab (Phase 13 step D, ADR-0049): A28 suggests a reply, a
 * hold or a spam removal for new comments on the owner's own channel; nothing happens on YouTube
 * until the owner approves that one comment. */
export function CommentsTab({ channelId }: { channelId: string }) {
  const toast = useToast();
  const qc = useQueryClient();
  const key = ["page", "growth", "comments", channelId];
  const query = useQuery({
    queryKey: key,
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/channels/{channel_id}/comment-suggestions", {
          params: { path: { channel_id: channelId } },
        }),
      ),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["page", "growth", "comments"] });
  const fail = (e: unknown) => {
    toast(asProblem(e).detail ?? asProblem(e).title, "danger");
    refresh();
  };
  const assistant = useMutation({
    mutationFn: (enabled: boolean) =>
      call(() =>
        api.PUT("/api/v1/channels/{channel_id}/comment-assistant", {
          params: { path: { channel_id: channelId } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { enabled },
        }),
      ),
    onSuccess: (r) => {
      toast(r.enabled ? t("comments.turnedOn") : t("comments.turnedOff"));
      refresh();
    },
    onError: fail,
  });
  const run = useMutation({
    mutationFn: () =>
      call(() =>
        api.POST("/api/v1/channels/{channel_id}/comments/run", {
          params: { path: { channel_id: channelId } },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      ),
    onSuccess: (r) => toast(r.job_id === null ? t("comments.runWaiting") : t("comments.runQueued")),
    onError: fail,
  });
  const decide = useMutation({
    mutationFn: ({ id, ...body }: DecideArgs) =>
      call(() =>
        api.POST("/api/v1/comment-suggestions/{suggestion_id}/decision", {
          params: { path: { suggestion_id: id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body,
        }),
      ),
    onSuccess: (r) => {
      toast(
        r.state === "REJECTED" ? t("comments.ignored") : t(`comments.done.${r.executed_action ?? "REPLY"}`),
      );
      refresh();
    },
    onError: fail,
  });

  if (query.isPending) return <LoadingSkeleton />;
  if (query.isError)
    return <ProblemDisplay problem={asProblem(query.error)} onRetry={() => void query.refetch()} />;
  const data = query.data;
  const open = data.items.filter((i) => i.state === "NEW");
  const done = data.items.filter((i) => i.state !== "NEW");
  const card = (item: Item) => (
    <CommentCard key={item.id} item={item} busy={decide.isPending} onDecide={(args) => decide.mutate(args)} />
  );
  return (
    <div className="space-y-4" data-testid="comments-tab">
      <p className="text-sm text-muted">{t("comments.howItWorks")}</p>
      <Card title={t("comments.assistantTitle")}>
        <div className="space-y-3 text-sm">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={data.enabled}
              disabled={assistant.isPending || !data.connected}
              onChange={(e) => assistant.mutate(e.target.checked)}
              data-testid="comments-enabled"
            />
            <span>{t("comments.enable")}</span>
          </label>
          {!data.connected && <p className="text-muted">{t("comments.notConnected")}</p>}
          {data.connected && !data.permission && <AllowComments channelId={channelId} />}
          {data.enabled && data.permission && (
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={() => run.mutate()} disabled={run.isPending} data-testid="run-comments">
                {t("comments.checkNow")}
              </Button>
              {data.last_fetched_at && (
                <span className="text-xs text-muted">
                  {t("comments.lastFetched", { when: when(data.last_fetched_at) })}
                </span>
              )}
            </div>
          )}
        </div>
      </Card>
      {data.items.length === 0 && data.enabled && data.permission && (
        <StateCard message={t("comments.empty")} />
      )}
      {open.length > 0 && (
        <Card title={t("comments.waiting", { n: open.length })}>
          <div className="grid gap-3 lg:grid-cols-2">{open.map(card)}</div>
        </Card>
      )}
      {done.length > 0 && (
        <Card title={t("comments.decided")}>
          <div className="grid gap-3 lg:grid-cols-2">{done.map(card)}</div>
        </Card>
      )}
    </div>
  );
}
