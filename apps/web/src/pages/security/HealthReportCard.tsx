import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ProblemDisplay } from "../../components/ProblemDisplay";
import { Badge, Button, Card, type Tone } from "../../components/ui";
import { t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import type { Schemas } from "../../lib/api/client";
import { asProblem, LoadingSkeleton } from "../PageView";

type HealthLine = Schemas["HealthLineOut"];

const TONE: Record<HealthLine["status"], Tone> = { OK: "ok", WARN: "warn", BAD: "danger", NONE: "neutral" };
const STATUS_LABEL: Record<HealthLine["status"], string> = {
  OK: "health.ok",
  WARN: "health.warn",
  BAD: "health.bad",
  NONE: "health.none",
};

function day(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", { dateStyle: "medium" });
}

/** Phase 16 step B: PRD §8's numbers for the last 7 or 30 days, worked out each time it opens. */
export function HealthReportCard() {
  const [days, setDays] = useState<7 | 30>(7);
  const report = useQuery({
    queryKey: ["page", "security", "health", days],
    queryFn: () => call(() => api.GET("/api/v1/health-report", { params: { query: { days } } })),
  });

  return (
    <Card
      title={t("health.title")}
      actions={
        <div className="flex gap-2" role="group" aria-label={t("health.period")}>
          {([7, 30] as const).map((d) => (
            <Button
              key={d}
              variant={d === days ? "primary" : "secondary"}
              aria-pressed={d === days}
              onClick={() => setDays(d)}
              data-testid={`health-days-${d}`}
            >
              {t(d === 7 ? "health.week" : "health.month")}
            </Button>
          ))}
        </div>
      }
    >
      <div className="space-y-3" data-testid="health-report">
        <p className="text-sm text-muted">{t("health.hint")}</p>
        {report.isPending && <LoadingSkeleton testId="health-loading" />}
        {report.isError && (
          <ProblemDisplay problem={asProblem(report.error)} onRetry={() => void report.refetch()} />
        )}
        {report.data && (
          <>
            <p className="text-sm">
              {t("health.window", { start: day(report.data.start), end: day(report.data.end) })}
            </p>
            <ul className="divide-y divide-border">
              {report.data.lines.map((line) => (
                <li key={line.key} className="py-2" data-testid={`health-${line.key}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{line.label}</span>
                    <span className="flex items-center gap-2">
                      <span>{line.value}</span>
                      <Badge tone={TONE[line.status]}>{t(STATUS_LABEL[line.status])}</Badge>
                    </span>
                  </div>
                  <p className="text-xs text-muted">{t("health.target", { target: line.target })}</p>
                  {line.detail && <p className="text-sm">{line.detail}</p>}
                </li>
              ))}
            </ul>
            {report.data.test_uploads > 0 && (
              <p className="text-xs text-muted">{t("health.testUploads", { n: report.data.test_uploads })}</p>
            )}
          </>
        )}
      </div>
    </Card>
  );
}
