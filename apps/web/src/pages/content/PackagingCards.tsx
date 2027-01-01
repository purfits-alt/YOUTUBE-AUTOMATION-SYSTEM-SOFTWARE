import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, idempotencyKey, type Schemas } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";

type SeoOut = Schemas["SeoOut"];
type DisclosureOut = Schemas["DisclosureOut"];
type AuditOut = Schemas["AuditOut"];

const RESULT_TONE = { PASSED: "ok", WARNING: "warn", FAILED: "danger" } as const;

/** The final checks' results (Phase 11): one row per check, what was found and how to fix it. */
function Audits({
  audits,
  originality,
  minimum,
}: {
  audits: AuditOut[];
  originality: number | null;
  minimum: number;
}) {
  if (audits.length === 0) return null;
  return (
    <section className="space-y-2" data-testid="packaging-audits" aria-label={t("packaging.auditsTitle")}>
      <p className="font-medium">{t("packaging.auditsTitle")}</p>
      {originality != null && (
        <p
          className={`text-sm ${originality < minimum ? "text-danger-text" : "text-muted"}`}
          data-testid="packaging-originality"
        >
          {t("packaging.originality", { n: Math.round(originality), min: Math.round(minimum) })}
        </p>
      )}
      <ul className="divide-y divide-line">
        {audits.map((a) => (
          <li key={a.kind} className="space-y-1 py-2" data-testid={`audit-${a.kind}`}>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={a.overridden ? "neutral" : RESULT_TONE[a.result]}>
                {a.overridden ? t("packaging.accepted") : t(`packaging.result.${a.result}`)}
              </Badge>
              <span className="font-medium">{t(`packaging.audit.${a.kind}`)}</span>
              <span className="text-xs text-muted">{t("packaging.score", { n: Math.round(a.score) })}</span>
              {a.can_override && (
                <Link className="text-xs text-accent underline" to={`/policy?report=${a.id}`}>
                  {t("packaging.acceptLink")}
                </Link>
              )}
            </div>
            {a.findings.length > 0 && (
              <ul className="space-y-1 ps-2 text-xs">
                {a.findings.map((f, i) => (
                  <li key={`${f.code}-${String(i)}`}>
                    <span className={f.severity === "CRITICAL" ? "text-danger-text" : "text-warn-text"}>
                      {f.message}
                    </span>{" "}
                    <span className="text-muted">
                      {f.remediation}
                      {!f.overridable && f.severity !== "INFO" && ` ${t("packaging.mustFix")}`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export const REASON_MIN = 10;
export const OVERRIDE_REASON_MIN = 20;

/** How many characters the AI-label reason needs: longer when choosing no label against the recommendation. */
export function reasonNeeded(recommended: boolean, value: boolean | null): number {
  return recommended && value === false ? OVERRIDE_REASON_MIN : REASON_MIN;
}

const tidy = (text: string) => text.split(/\s+/).filter(Boolean).join(" ");

function useRefresh(projectId: string) {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["seo", projectId] });
    void qc.invalidateQueries({ queryKey: ["packaging", projectId] });
  };
}

/** The owner's explicit made-for-kids decision. Nothing is chosen until the owner chooses. */
export function KidsDecision({ data, decidable }: { data: SeoOut; decidable: boolean }) {
  const toast = useToast();
  const refresh = useRefresh(data.project_id);
  const pkg = data.package;
  const saved = pkg?.made_for_kids ?? null;
  const [choice, setChoice] = useState<boolean | null>(saved);
  useEffect(() => setChoice(saved), [saved]);
  if (!pkg) return null;
  const save = async () => {
    if (choice === null) return;
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/seo/made-for-kids", {
          params: { path: { project_id: data.project_id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { made_for_kids: choice },
        }),
      );
      toast(t("packaging.kidsSaved"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <Card title={t("packaging.kidsTitle")}>
      <fieldset className="space-y-2 text-sm" disabled={!decidable} data-testid="kids-decision">
        <legend className="sr-only">{t("packaging.kidsTitle")}</legend>
        <p className="text-xs text-muted">{t("packaging.kidsWhy")}</p>
        {pkg.made_for_kids_hint && (
          <p className="text-xs text-muted">
            {t("seoPage.kidsHint", {
              v: pkg.made_for_kids_hint.value ? t("seoPage.yes") : t("seoPage.no"),
              why: pkg.made_for_kids_hint.reason,
            })}
          </p>
        )}
        <div className="flex flex-wrap gap-4">
          {[true, false].map((v) => (
            <label key={String(v)} className="flex items-center gap-2">
              <input type="radio" name="made-for-kids" checked={choice === v} onChange={() => setChoice(v)} />
              {v ? t("packaging.kidsYes") : t("packaging.kidsNo")}
            </label>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {decidable && (
            <Button
              variant="primary"
              disabled={choice === null || choice === saved}
              onClick={() => void save()}
            >
              {t("packaging.kidsSave")}
            </Button>
          )}
          <span className="text-xs text-muted" data-testid="kids-saved">
            {saved === null
              ? t("packaging.notDecided")
              : t("packaging.kidsDecided", { v: saved ? t("seoPage.yes") : t("seoPage.no") })}
          </span>
        </div>
      </fieldset>
    </Card>
  );
}

/**
 * TubeForge's suggested reason for its AI-label recommendation, written from the checked elements
 * (owner request 2027-01-01). Only a suggestion: the owner still chooses and presses Confirm.
 */
export function suggestedReason(data: DisclosureOut): string {
  const list = (xs: string[]) => xs.map((x) => x.replace(/[.\s]+$/, "")).join("; ");
  const realistic = data.reasons.filter((r) => r.trigger).map((r) => r.element);
  const other = data.reasons.filter((r) => !r.trigger).map((r) => r.element);
  const text = data.recommended_value
    ? t("packaging.aiWhyYes", { what: list(realistic.length ? realistic : other) })
    : other.length
      ? t("packaging.aiWhyNo", { what: list(other) })
      : t("packaging.aiWhyNoNothing");
  return text.slice(0, 500);
}

/** The owner confirms or changes the AI-label value, always with a reason. */
export function DisclosureConfirm({
  projectId,
  data,
  decidable,
}: {
  projectId: string;
  data: DisclosureOut;
  decidable: boolean;
}) {
  const toast = useToast();
  const refresh = useRefresh(projectId);
  const saved = data.owner_confirmed_value ?? null;
  const [value, setValue] = useState<boolean | null>(saved);
  const [reason, setReason] = useState(data.owner_reason ?? "");
  useEffect(() => {
    setValue(saved);
    setReason(data.owner_reason ?? "");
  }, [saved, data.owner_reason]);
  const suggestion = suggestedReason(data);
  const needed = reasonNeeded(data.recommended_value, value);
  const short = tidy(reason).length < needed;
  const against = data.recommended_value && value === false;
  const confirm = async () => {
    if (value === null || short) return;
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/disclosure/confirm", {
          params: { path: { project_id: projectId } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { value, reason: tidy(reason) },
        }),
      );
      toast(t("packaging.aiSaved"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <fieldset
      className="mt-3 space-y-2 border-t border-line pt-3 text-sm"
      disabled={!decidable}
      data-testid="disclosure-confirm"
    >
      <legend className="sr-only">{t("packaging.aiTitle")}</legend>
      <p className="font-medium">{t("packaging.aiTitle")}</p>
      {decidable && (
        <div
          className="space-y-2 rounded-lg bg-info-soft px-3 py-2 text-info-text"
          data-testid="disclosure-suggestion"
        >
          <p>
            {t("packaging.aiSuggests", {
              value: data.recommended_value ? t("packaging.aiYes") : t("packaging.aiNo"),
            })}
          </p>
          <p className="italic" dir="auto">
            {suggestion}
          </p>
          <Button
            disabled={value === data.recommended_value && tidy(reason) === suggestion}
            onClick={() => {
              setValue(data.recommended_value);
              setReason(suggestion);
            }}
          >
            {t("packaging.aiUseSuggestion")}
          </Button>
          <p className="text-xs">{t("packaging.aiYouDecide")}</p>
        </div>
      )}
      <div className="flex flex-wrap gap-4">
        {[true, false].map((v) => (
          <label key={String(v)} className="flex items-center gap-2">
            <input type="radio" name="ai-label" checked={value === v} onChange={() => setValue(v)} />
            {v ? t("packaging.aiYes") : t("packaging.aiNo")}
          </label>
        ))}
      </div>
      {against && (
        <p className="rounded-lg bg-warn-soft px-3 py-2 text-warn-text" data-testid="disclosure-against">
          {t("packaging.aiAgainst", { n: OVERRIDE_REASON_MIN })}
        </p>
      )}
      <label className="block">
        {t("packaging.reason")}
        <textarea
          className={`${inputCls} min-h-20`}
          value={reason}
          dir="auto"
          maxLength={500}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <p className={`text-xs ${short ? "text-warn-text" : "text-muted"}`}>
        {t("packaging.reasonCount", { n: tidy(reason).length, min: needed })}
      </p>
      {decidable && (
        <Button variant="primary" disabled={value === null || short} onClick={() => void confirm()}>
          {t("packaging.aiConfirm")}
        </Button>
      )}
    </fieldset>
  );
}

/** What the package still needs, with links, and sending it to the final checks (or opening it again). */
export function PackagingChecklist({ projectId }: { projectId: string }) {
  const toast = useToast();
  const refresh = useRefresh(projectId);
  const query = useQuery({
    queryKey: ["packaging", projectId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects/{project_id}/packaging", { params: { path: { project_id: projectId } } }),
      ),
  });
  const act = async (what: "submit" | "reopen") => {
    try {
      const params = { params: { path: { project_id: projectId } } };
      const headers = { headers: { "Idempotency-Key": idempotencyKey() } };
      await call(() =>
        what === "submit"
          ? api.POST("/api/v1/projects/{project_id}/packaging/submit", { ...params, ...headers })
          : api.POST("/api/v1/projects/{project_id}/packaging/reopen", { ...params, ...headers }),
      );
      toast(what === "submit" ? t("packaging.sent") : t("packaging.reopened"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const data = query.data;
  if (!data) return null;
  const left = data.items.filter((i) => !i.ok).length;
  return (
    <Card title={t("packaging.title")}>
      <div className="space-y-3 text-sm" data-testid="packaging-checklist">
        <ul className="divide-y divide-line">
          {data.items.map((i) => (
            <li
              key={i.code}
              className="flex flex-wrap items-start gap-2 py-2"
              data-testid={`check-${i.code}`}
            >
              <Badge tone={i.ok ? "ok" : "warn"}>{i.ok ? t("packaging.done") : t("packaging.open")}</Badge>
              <span className="min-w-48 flex-1">
                <span className="font-medium">{t(`packaging.item.${i.code}`)}</span>
                <span className="block text-xs text-muted" dir="auto">
                  {i.detail}
                </span>
              </span>
              {!i.ok && (
                <Link className="text-xs text-accent underline" to={i.link}>
                  {t("packaging.fix")}
                </Link>
              )}
            </li>
          ))}
        </ul>
        {data.note && (
          <p className="rounded-lg bg-info-soft px-3 py-2 text-info-text" data-testid="packaging-note">
            {data.note}
          </p>
        )}
        <Audits
          audits={data.audits}
          originality={data.originality_score ?? null}
          minimum={data.min_originality_score ?? 70}
        />
        <div className="flex flex-wrap items-center gap-3">
          {data.project_state === "PACKAGING" && (
            <Button variant="primary" disabled={!data.can_submit} onClick={() => void act("submit")}>
              {t("packaging.send")}
            </Button>
          )}
          {data.can_reopen && (
            <Button
              variant={data.project_state === "BLOCKED" ? "primary" : "secondary"}
              onClick={() => void act("reopen")}
            >
              {data.project_state === "BLOCKED" ? t("packaging.fixIt") : t("packaging.reopen")}
            </Button>
          )}
          {data.project_state === "PACKAGING" && (
            <span className="text-xs text-muted">
              {left > 0 ? t("packaging.left", { n: left }) : t("packaging.ready")}
            </span>
          )}
        </div>
      </div>
    </Card>
  );
}
