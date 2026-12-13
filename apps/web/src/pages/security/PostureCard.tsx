import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ProblemDisplay } from "../../components/ProblemDisplay";
import { Badge, Button, Card, type Tone } from "../../components/ui";
import { t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import type { Schemas } from "../../lib/api/client";
import { asProblem, LoadingSkeleton } from "../PageView";

type Check = Schemas["PostureCheckOut"];
type Anomaly = Schemas["AnomalyOut"];

const CHECK_TONE: Record<Check["status"], Tone> = { OK: "ok", WARN: "warn", FAIL: "danger", INFO: "info" };
const ANOMALY_TONE: Record<Anomaly["severity"], Tone> = { WARNING: "warn", CRITICAL: "danger" };

function fmt(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

/** A30 security posture (daily) and A31 system audit (hourly) — Phase 11 step E. */
export function PostureCard() {
  const qc = useQueryClient();
  const posture = useQuery({
    queryKey: ["page", "security", "posture"],
    queryFn: () => call(() => api.GET("/api/v1/security/posture")),
  });
  const run = useMutation({
    mutationFn: () => call(() => api.POST("/api/v1/security/posture/run")),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["page", "security", "posture"] }),
  });
  const security = posture.data?.security;
  const system = posture.data?.system;

  return (
    <Card
      title={t("security.posture")}
      actions={
        <Button onClick={() => run.mutate()} disabled={run.isPending} data-testid="posture-run">
          {t("security.runChecks")}
        </Button>
      }
    >
      <div className="space-y-4" data-testid="posture">
        {run.isSuccess && (
          <p role="status" className="text-sm text-muted">
            {t("security.runQueued")}
          </p>
        )}
        {run.isError && <ProblemDisplay problem={asProblem(run.error)} />}
        {posture.isPending && <LoadingSkeleton testId="posture-loading" />}
        {posture.isError && (
          <ProblemDisplay problem={asProblem(posture.error)} onRetry={() => void posture.refetch()} />
        )}
        {posture.data && (
          <>
            <section aria-labelledby="posture-security">
              <h3 id="posture-security" className="font-medium">
                {t("security.postureDaily")}
              </h3>
              {security ? (
                <>
                  <p className="text-sm text-muted">
                    {t("security.checkedAt", { at: fmt(security.generated_at) })}
                  </p>
                  <ul className="mt-2 space-y-2" data-testid="posture-checks">
                    {security.checks.map((c) => (
                      <li key={c.code} className="text-sm">
                        <Badge tone={CHECK_TONE[c.status]}>{t(`security.status.${c.status}`)}</Badge>{" "}
                        <span className="font-medium">{c.title}</span> — {c.detail}
                        {c.fix && c.status !== "OK" && (
                          <span className="block text-muted">{t("security.fix", { fix: c.fix })}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <p className="text-sm text-muted">{t("security.notRunYet")}</p>
              )}
            </section>
            <section aria-labelledby="posture-system">
              <h3 id="posture-system" className="font-medium">
                {t("security.systemHourly")}
              </h3>
              {system ? (
                <>
                  <p className="text-sm text-muted">
                    {t("security.systemSummary", {
                      at: fmt(system.generated_at),
                      agents: system.agents_checked,
                      jobs: system.jobs_running,
                      rows: system.chain_checked,
                    })}
                  </p>
                  {system.anomalies.length === 0 ? (
                    <p className="mt-2 text-sm" data-testid="posture-no-anomalies">
                      <Badge tone="ok">{t("security.noAnomalies")}</Badge>
                    </p>
                  ) : (
                    <ul className="mt-2 space-y-2" data-testid="posture-anomalies">
                      {system.anomalies.map((a) => (
                        <li key={`${a.code}:${a.subject}`} className="text-sm">
                          <Badge tone={ANOMALY_TONE[a.severity]}>
                            {a.severity === "CRITICAL" ? t("security.critical") : t("security.warning")}
                          </Badge>{" "}
                          <span className="font-medium">{a.subject}</span> — {a.detail}
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              ) : (
                <p className="text-sm text-muted">{t("security.notRunYet")}</p>
              )}
            </section>
          </>
        )}
      </div>
    </Card>
  );
}
