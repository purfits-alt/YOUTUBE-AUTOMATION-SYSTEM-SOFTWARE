import { keepPreviousData, useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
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
import { SectionMenu } from "../components/SectionMenu";
import { ChannelScopeNote, usePickedChannel } from "../components/ChannelScope";

type Kind = Schemas["AuditRowOut"]["audit_type"];
type Result = Schemas["AuditRowOut"]["result"];
const KINDS: Kind[] = ["COPYRIGHT", "THUMBNAIL", "QUALITY", "CONTENT", "POLICY"];
const RESULTS: Result[] = ["FAILED", "WARNING", "PASSED"];
const TONE = { PASSED: "ok", WARNING: "warn", FAILED: "danger" } as const;
const SOURCES = [
  ["monetisation", "https://support.google.com/youtube/answer/1311392"],
  ["synthetic", "https://support.google.com/youtube/answer/14328491"],
  ["developer", "https://developers.google.com/youtube/terms/developer-policies"],
] as const;

function fmt(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

/** Accept a failed check with a reason (owner, ≥ 20 characters, password again: the API asks). */
function OverrideForm({ reportId, min, onDone }: { reportId: string; min: number; onDone: () => void }) {
  const toast = useToast();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const enough = reason.trim().length >= min;
  const send = async () => {
    setBusy(true);
    try {
      await call(() =>
        api.POST("/api/v1/audit-reports/{report_id}/override", {
          params: { path: { report_id: reportId } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { reason: reason.trim() },
        }),
      );
      toast(t("policyPage.accepted"));
      setReason("");
      onDone();
    } catch (e) {
      toast(problemText(e), "danger");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-2" data-testid="override-form">
      <p className="text-sm font-medium">{t("policyPage.acceptTitle")}</p>
      <p className="text-xs text-muted">{t("policyPage.acceptWhy", { n: min })}</p>
      <label className="block text-sm">
        <span className="sr-only">{t("policyPage.reason")}</span>
        <textarea
          className={`${inputCls} min-h-20 w-full`}
          aria-label={t("policyPage.reason")}
          value={reason}
          maxLength={500}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <p className="text-xs text-muted">{t("packaging.reasonCount", { n: reason.trim().length, min })}</p>
      <Button variant="primary" disabled={!enough || busy} onClick={() => void send()}>
        {t("policyPage.accept")}
      </Button>
    </div>
  );
}

function ReportDetail({ reportId, onClose }: { reportId: string; onClose: () => void }) {
  const qc = useQueryClient();
  const detail = useQuery({
    queryKey: ["policy", "report", reportId],
    queryFn: () =>
      call(() => api.GET("/api/v1/audit-reports/{report_id}", { params: { path: { report_id: reportId } } })),
  });
  if (detail.isPending) return <LoadingSkeleton />;
  if (detail.isError) return <ProblemDisplay problem={asProblem(detail.error)} />;
  const d = detail.data;
  const r = d.report;
  return (
    <Card
      title={t("policyPage.detailTitle", { kind: t(`packaging.audit.${r.kind}`) })}
      actions={
        <Button onClick={onClose} aria-label={t("policyPage.close")}>
          {t("policyPage.close")}
        </Button>
      }
    >
      <div className="space-y-3 text-sm" data-testid="report-detail">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={r.overridden ? "neutral" : TONE[r.result]}>
            {r.overridden ? t("packaging.accepted") : t(`packaging.result.${r.result}`)}
          </Badge>
          <span>{t("packaging.score", { n: Math.round(r.score) })}</span>
          {d.project_id && (
            <Link className="text-accent underline" to={`/projects/${d.project_id}/seo`}>
              {d.project_title}
            </Link>
          )}
          <span className="text-muted">{d.channel_name}</span>
        </div>
        {r.findings.length === 0 ? (
          <p className="text-muted">{t("policyPage.noFindings")}</p>
        ) : (
          <ul className="space-y-2">
            {r.findings.map((f, i) => (
              <li key={`${f.code}-${String(i)}`} className="rounded-lg border border-line p-2">
                <p className={f.severity === "CRITICAL" ? "text-danger-text" : "text-warn-text"}>
                  <span className="font-mono text-xs">{f.code}</span> {f.message}
                </p>
                {f.evidence && (
                  <p className="text-xs text-muted">{t("policyPage.evidence", { e: f.evidence })}</p>
                )}
                <p className="text-xs">
                  {f.remediation}
                  {!f.overridable && f.severity !== "INFO" && ` ${t("packaging.mustFix")}`}
                </p>
                {f.responsible_agent && (
                  <p className="text-xs text-muted">{t("policyPage.agent", { a: f.responsible_agent })}</p>
                )}
              </li>
            ))}
          </ul>
        )}
        {d.accepted && (
          <p className="rounded-lg bg-info-soft px-3 py-2 text-info-text" data-testid="accepted-note">
            {t(d.accepted.carried ? "policyPage.acceptedCarried" : "policyPage.acceptedBy", {
              by: d.accepted.by,
              when: fmt(d.accepted.created_at),
              reason: d.accepted.reason,
            })}
          </p>
        )}
        {r.can_override && (
          <OverrideForm
            reportId={r.id}
            min={d.min_reason ?? 20}
            onDone={() => void qc.invalidateQueries({ queryKey: ["policy"] })}
          />
        )}
        {r.why_not_override && <p className="text-xs text-muted">{r.why_not_override}</p>}
      </div>
    </Card>
  );
}

/** Page 29 — Copyright & Policy Center (real since Phase 11 step C). */
export function PolicyPage() {
  const page = getPage("policy");
  const [params, setParams] = useSearchParams();
  const [result, setResult] = useState<Result | "">("");
  const [kind, setKind] = useState<Kind | "">("");
  const selected = params.get("report");
  const { channelId } = usePickedChannel();
  const list = useInfiniteQuery({
    queryKey: ["policy", "list", result, kind, channelId],
    queryFn: ({ pageParam }) =>
      call(() =>
        api.GET("/api/v1/audits", {
          params: {
            query: {
              limit: 50,
              ...(pageParam ? { cursor: pageParam } : {}),
              ...(result ? { result } : {}),
              ...(kind ? { audit_type: kind } : {}),
              ...(channelId ? { channel_id: channelId } : {}),
            },
          },
        }),
      ),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: keepPreviousData,
  });
  const rows = list.data?.pages.flatMap((p) => p.items) ?? [];
  const fold = useFold(rows);
  const summary = list.data?.pages[0]?.summary;
  const filtered = result !== "" || kind !== "";
  const empty = list.data !== undefined && rows.length === 0 && !filtered;
  const open = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set("report", id);
    else next.delete("report");
    setParams(next);
  };

  return (
    <div className="space-y-4" data-testid="page-policy">
      <PageTitle page={page} />
      <ChannelScopeNote />
      {list.isPending && <LoadingSkeleton />}
      {list.isError && <ProblemDisplay problem={asProblem(list.error)} onRetry={() => void list.refetch()} />}
      {empty && <StateCard message={t("pages.policy.empty")} />}
      {list.data && !empty && (
        <div data-testid="state-success" className="space-y-4">
          {summary && (
            <div className="grid gap-3 sm:grid-cols-3" data-testid="policy-summary">
              {(
                [
                  ["blocked", summary.blocked],
                  ["warnings", summary.warnings_30d],
                  ["overrides", summary.overrides_30d],
                ] as const
              ).map(([key, n]) => (
                <Card key={key}>
                  <p className="text-2xl font-semibold">{n}</p>
                  <p className="text-sm text-muted">{t(`policyPage.tile.${key}`)}</p>
                </Card>
              ))}
            </div>
          )}
          {selected && <ReportDetail reportId={selected} onClose={() => open(null)} />}
          <SectionMenu
            label={t("policyPage.menu")}
            home="reports"
            sections={[
              {
                id: "reports",
                label: t("policyPage.reports"),
                icon: "shield",
                content: (
                  <Card title={t("policyPage.reports")}>
                    <div className="mb-3 flex flex-wrap gap-3 text-sm">
                      <label className="flex items-center gap-2">
                        {t("policyPage.filterResult")}
                        <select
                          className={inputCls}
                          value={result}
                          onChange={(e) => setResult(e.target.value as Result | "")}
                        >
                          <option value="">{t("policyPage.all")}</option>
                          {RESULTS.map((r) => (
                            <option key={r} value={r}>
                              {t(`packaging.result.${r}`)}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="flex items-center gap-2">
                        {t("policyPage.filterKind")}
                        <select
                          className={inputCls}
                          value={kind}
                          onChange={(e) => setKind(e.target.value as Kind | "")}
                        >
                          <option value="">{t("policyPage.all")}</option>
                          {KINDS.map((k) => (
                            <option key={k} value={k}>
                              {t(`packaging.audit.${k}`)}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    {rows.length === 0 ? (
                      <p className="text-sm text-muted">{t("policyPage.noMatch")}</p>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full text-sm">
                          <caption className="sr-only">{t("policyPage.reports")}</caption>
                          <thead>
                            <tr className="text-left text-xs text-muted">
                              <th className="py-1 pe-3">{t("columns.project")}</th>
                              <th className="py-1 pe-3">{t("columns.channel")}</th>
                              <th className="py-1 pe-3">{t("columns.auditType")}</th>
                              <th className="py-1 pe-3">{t("columns.result")}</th>
                              <th className="py-1 pe-3">{t("columns.score")}</th>
                              <th className="py-1 pe-3">{t("columns.date")}</th>
                              <th className="py-1">
                                <span className="sr-only">{t("policyPage.details")}</span>
                              </th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {fold.shown.map((r) => (
                              <tr key={r.id} data-testid={`audit-row-${r.audit_type}`}>
                                <td className="py-2 pe-3">{r.project_title}</td>
                                <td className="py-2 pe-3">{r.channel_name}</td>
                                <td className="py-2 pe-3">{t(`packaging.audit.${r.audit_type}`)}</td>
                                <td className="py-2 pe-3">
                                  <Badge tone={r.overridden ? "neutral" : TONE[r.result]}>
                                    {r.overridden
                                      ? t("packaging.accepted")
                                      : t(`packaging.result.${r.result}`)}
                                  </Badge>
                                </td>
                                <td className="py-2 pe-3">{Math.round(r.score)}</td>
                                <td className="py-2 pe-3">{fmt(r.created_at)}</td>
                                <td className="py-2">
                                  <Button onClick={() => open(r.id)}>{t("policyPage.details")}</Button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                        {fold.toggle}
                      </div>
                    )}
                    {list.hasNextPage && (
                      <Button
                        className="mt-3"
                        onClick={() => void list.fetchNextPage()}
                        disabled={list.isFetchingNextPage}
                      >
                        {t("security.loadMore")}
                      </Button>
                    )}
                  </Card>
                ),
              },
              {
                id: "sources",
                label: t("policyPage.sources"),
                icon: "globe",
                content: (
                  <Card title={t("policyPage.sources")}>
                    <ul className="list-disc space-y-1 ps-5 text-sm">
                      {SOURCES.map(([key, href]) => (
                        <li key={key}>
                          <a
                            className="text-accent underline"
                            href={href}
                            target="_blank"
                            rel="noreferrer noopener"
                          >
                            {t(`policyPage.source.${key}`)}
                          </a>
                        </li>
                      ))}
                    </ul>
                  </Card>
                ),
              },
            ]}
          />
        </div>
      )}
    </div>
  );
}
