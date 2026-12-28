import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ProblemDisplay } from "../components/ProblemDisplay";
import { StateCard } from "../components/StateCard";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card } from "../components/ui";
import { t } from "../i18n";
import { api, call, idempotencyKey, type Schemas } from "../lib/api/client";
import { inputCls, problemText } from "./channels/common";
import { asProblem, LoadingSkeleton, PageTitle } from "./PageView";
import { getPage } from "./registry";
import { useFold } from "../components/Fold";
import { ChannelScopeNote, usePickedChannel } from "../components/ChannelScope";
import { GroupMenu } from "../components/GroupMenu";

type Detail = Schemas["ApprovalDetailOut"];
type Privacy = Schemas["UploadChoicesIn"]["privacy_status"];
type Decision = Schemas["ApprovalDecisionIn"]["decision"];
const TONE = { PASSED: "ok", WARNING: "warn", FAILED: "danger" } as const;

function fmt(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

function YesNo({
  name,
  label,
  value,
  onChange,
}: {
  name: string;
  label: string;
  value: boolean | null;
  onChange: (v: boolean) => void;
}) {
  return (
    <fieldset className="text-sm">
      <legend className="font-medium">{label}</legend>
      <div className="mt-1 flex gap-4">
        {([true, false] as const).map((v) => (
          <label key={String(v)} className="flex items-center gap-1">
            <input type="radio" name={name} checked={value === v} onChange={() => onChange(v)} />
            {v ? t("approvalsPage.yes") : t("approvalsPage.no")}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** The decision bar for an upload package: every choice explicit, nothing for made-for-kids pre-selected. */
function DecisionForm({ d, onDone }: { d: Detail; onDone: () => void }) {
  const toast = useToast();
  const pkg = d.package;
  const [privacy, setPrivacy] = useState<Privacy>("private");
  const [publishAt, setPublishAt] = useState("");
  const [kids, setKids] = useState<boolean | null>(null);
  const [ai, setAi] = useState<boolean | null>(pkg?.contains_synthetic_media ?? null);
  const [notify, setNotify] = useState(false);
  const [playlist, setPlaylist] = useState("");
  const channelId = d.approval.channel_id;
  // Playlists need the channel connection; if YouTube cannot be asked, the choice is simply not shown.
  const playlists = useQuery({
    queryKey: ["playlists", channelId],
    enabled: Boolean(channelId) && Boolean(pkg),
    retry: false,
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/channels/{channel_id}/playlists", {
          params: { path: { channel_id: channelId ?? "" } },
        }),
      ),
  });
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const scheduleAllowed = privacy === "private" && !d.private_only;
  const ready = kids !== null && ai !== null;

  const send = async (decision: Decision) => {
    if (decision !== "APPROVE" && !comment.trim()) {
      toast(t("approvalsPage.commentNeeded"), "danger");
      return;
    }
    setBusy(true);
    try {
      await call(() =>
        api.POST("/api/v1/approvals/{approval_id}/decision", {
          params: { path: { approval_id: d.approval.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: {
            decision,
            subject_sha256: d.subject_sha256,
            ...(comment.trim() ? { comment: comment.trim() } : {}),
            ...(decision === "APPROVE" && kids !== null && ai !== null
              ? {
                  upload_choices: {
                    privacy_status: privacy,
                    publish_at: scheduleAllowed && publishAt ? new Date(publishAt).toISOString() : null,
                    made_for_kids: kids,
                    contains_synthetic_media: ai,
                    notify_subscribers: notify,
                    playlist_id: playlist || null,
                  },
                }
              : {}),
          },
        }),
      );
      toast(t(`approvalsPage.done.${decision}`));
      onDone();
    } catch (e) {
      toast(problemText(e), "danger");
      onDone();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3 border-t border-line pt-3" data-testid="decision-form">
      <fieldset className="text-sm">
        <legend className="font-medium">{t("approvalsPage.privacy")}</legend>
        <div className="mt-1 flex flex-wrap gap-4">
          {(["private", "unlisted", "public"] as const).map((v) => (
            <label key={v} className="flex items-center gap-1">
              <input
                type="radio"
                name="privacy"
                checked={privacy === v}
                disabled={d.private_only && v !== "private"}
                onChange={() => setPrivacy(v)}
              />
              {t(`approvalsPage.privacyOption.${v}`)}
            </label>
          ))}
        </div>
        {d.private_only && <p className="text-xs text-muted">{t("approvalsPage.privateOnly")}</p>}
      </fieldset>
      <label className="block text-sm">
        <span className="font-medium">{t("approvalsPage.publishAt")}</span>
        <input
          type="datetime-local"
          className={`${inputCls} mt-1 block`}
          value={publishAt}
          disabled={!scheduleAllowed}
          onChange={(e) => setPublishAt(e.target.value)}
        />
        <span className="text-xs text-muted">{t("approvalsPage.publishAtHelp")}</span>
      </label>
      <YesNo name="kids" label={t("approvalsPage.madeForKids")} value={kids} onChange={setKids} />
      <YesNo name="ai" label={t("approvalsPage.aiLabel")} value={ai} onChange={setAi} />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} />
        {t("approvalsPage.notify")}
      </label>
      {(playlists.data ?? []).length > 0 && (
        <label className="block text-sm">
          <span className="font-medium">{t("approvalsPage.playlist")}</span>
          <select
            className={`${inputCls} mt-1 block`}
            value={playlist}
            onChange={(e) => setPlaylist(e.target.value)}
          >
            <option value="">{t("approvalsPage.noPlaylist")}</option>
            {(playlists.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
      )}
      <label className="block text-sm">
        <span className="font-medium">{t("approvalsPage.comment")}</span>
        <textarea
          className={`${inputCls} mt-1 min-h-16 w-full`}
          value={comment}
          maxLength={1000}
          onChange={(e) => setComment(e.target.value)}
        />
      </label>
      <p className="text-xs text-muted">{t("approvalsPage.approveNote")}</p>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="primary"
          disabled={!ready || busy}
          onClick={() => void send("APPROVE")}
          data-testid="approve"
        >
          {t("approvalsPage.approve")}
        </Button>
        <Button disabled={busy} onClick={() => void send("REQUEST_CHANGES")} data-testid="request-changes">
          {t("approvalsPage.requestChanges")}
        </Button>
        <Button disabled={busy} onClick={() => void send("REJECT")} data-testid="reject">
          {t("approvalsPage.reject")}
        </Button>
      </div>
    </div>
  );
}

function Review({ id, onDone }: { id: string; onDone: () => void }) {
  const detail = useQuery({
    queryKey: ["approvals", "detail", id],
    queryFn: () =>
      call(() => api.GET("/api/v1/approvals/{approval_id}", { params: { path: { approval_id: id } } })),
  });
  if (detail.isPending) return <LoadingSkeleton testId="approval-loading" />;
  if (detail.isError) return <ProblemDisplay problem={asProblem(detail.error)} />;
  const d = detail.data;
  const pkg = d.package;
  return (
    <Card title={`${d.approval.subject_label}: ${d.approval.title}`}>
      <div className="space-y-3 text-sm" data-testid="approval-review">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={d.approval.state === "PENDING" ? "info" : "neutral"}>
            {t(`approvalsPage.state.${d.approval.state}`)}
          </Badge>
          <span className="text-muted">{d.approval.channel_name}</span>
          <span className="text-muted">
            {t("approvalsPage.requested", { at: fmt(d.approval.requested_at) })}
          </span>
        </div>
        {d.stale && (
          <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-warn-text">
            {t("approvalsPage.stale")}
          </p>
        )}
        {pkg && (
          <div className="grid gap-3 md:grid-cols-2" data-testid="package">
            {pkg.final_url && (
              <video className="w-full rounded-lg" controls preload="metadata" src={pkg.final_url}>
                <track kind="captions" />
              </video>
            )}
            {pkg.thumbnail_url && (
              <img className="w-full rounded-lg" src={pkg.thumbnail_url} alt={t("approvalsPage.thumbnail")} />
            )}
            <div className="md:col-span-2 space-y-1">
              <p className="font-medium">{pkg.title}</p>
              <p className="whitespace-pre-line text-muted">{pkg.description}</p>
              <p>
                {t("approvalsPage.packageKids", {
                  v: pkg.made_for_kids ? t("approvalsPage.yes") : t("approvalsPage.no"),
                })}{" "}
                ·{" "}
                {t("approvalsPage.packageAi", {
                  v: pkg.contains_synthetic_media ? t("approvalsPage.yes") : t("approvalsPage.no"),
                })}
                {pkg.synthetic_reason && ` (${pkg.synthetic_reason})`}
              </p>
            </div>
          </div>
        )}
        {d.audits.length > 0 && (
          <div className="flex flex-wrap gap-2" data-testid="approval-audits">
            {d.audits.map((a) => (
              <Badge key={a.id} tone={a.overridden ? "neutral" : TONE[a.result]}>
                {t(`packaging.audit.${a.kind}`)}:{" "}
                {a.overridden ? t("packaging.accepted") : t(`packaging.result.${a.result}`)}
              </Badge>
            ))}
          </div>
        )}
        {d.choices && (
          <p data-testid="approval-choices">
            {t("approvalsPage.chosen", {
              privacy: t(`approvalsPage.privacyOption.${d.choices.privacy_status}`),
              when: d.choices.publish_at ? fmt(d.choices.publish_at) : t("approvalsPage.notScheduled"),
            })}
          </p>
        )}
        {d.approval.comment && <p className="text-muted">“{d.approval.comment}”</p>}
        {d.why_not && d.approval.state === "PENDING" && <p className="text-muted">{d.why_not}</p>}
        {d.decide_href && d.approval.state === "PENDING" && (
          <Link className="text-accent underline" to={d.decide_href}>
            {t("approvalsPage.openToDecide")}
          </Link>
        )}
        {d.can_decide && <DecisionForm key={d.subject_sha256} d={d} onDone={onDone} />}
      </div>
    </Card>
  );
}

/** Page 22 — Owner Approval Center (real since Phase 11 step F). */
export function ApprovalsPage() {
  const page = getPage("approvals");
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [all, setAll] = useState(false);
  const { channelId } = usePickedChannel();
  const list = useQuery({
    queryKey: ["approvals", "list", all, channelId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/approvals", {
          params: {
            query: {
              limit: 50,
              state: all ? "ALL" : "PENDING",
              ...(channelId ? { channel_id: channelId } : {}),
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
  const rows = list.data?.items ?? [];
  const fold = useFold(rows);
  const selected = params.get("approval") ?? rows[0]?.id ?? null;
  const select = (id: string) => {
    const next = new URLSearchParams(params);
    next.set("approval", id);
    setParams(next);
  };
  const done = () => {
    const next = new URLSearchParams(params);
    next.delete("approval"); // the next waiting item is selected
    setParams(next);
    void qc.invalidateQueries({ queryKey: ["approvals"] });
  };
  const empty = list.data !== undefined && rows.length === 0 && !all;

  return (
    <div className="space-y-4" data-testid="page-approvals">
      <GroupMenu page={page} />
      <PageTitle page={page}>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          {t("approvalsPage.showDecided")}
        </label>
      </PageTitle>
      <ChannelScopeNote />
      {list.isPending && <LoadingSkeleton />}
      {list.isError && <ProblemDisplay problem={asProblem(list.error)} onRetry={() => void list.refetch()} />}
      {empty && <StateCard message={t("pages.approvals.empty")} />}
      {list.data && !empty && (
        <div data-testid="state-success" className="grid gap-4 lg:grid-cols-[18rem_1fr]">
          <Card title={t("approvalsPage.queue", { n: list.data.pending })}>
            <ul className="space-y-1" data-testid="approval-queue">
              {fold.shown.map((r) => (
                <li key={r.id}>
                  <button
                    type="button"
                    onClick={() => select(r.id)}
                    aria-current={r.id === selected ? "true" : undefined}
                    className={`w-full rounded-lg px-2 py-1.5 text-left text-sm ${
                      r.id === selected ? "bg-accent-soft" : "hover:bg-surface-2"
                    }`}
                  >
                    <span className="block font-medium">{r.title}</span>
                    <span className="block text-xs text-muted">
                      {r.subject_label} · {r.channel_name} · {t(`approvalsPage.state.${r.state}`)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {fold.toggle}
          </Card>
          {selected ? <Review key={selected} id={selected} onDone={done} /> : <div />}
        </div>
      )}
    </div>
  );
}
