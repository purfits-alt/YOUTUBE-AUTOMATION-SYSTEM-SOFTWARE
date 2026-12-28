import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card } from "../components/ui";
import { t } from "../i18n";
import { api, call, ProblemError } from "../lib/api/client";

function problem(e: unknown): string {
  return e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : t("states.errorTitle");
}

/**
 * Settings › Team hub (Phase 15T step T4, ADR-0055): team member PCs reach this Admin PC over the
 * owner's private Tailscale network, to fetch their licence and check in. Only Tailscale; off by default.
 */
export function TeamHubCard() {
  const qc = useQueryClient();
  const toast = useToast();
  const hub = useQuery({ queryKey: ["team-hub"], queryFn: () => call(() => api.GET("/api/v1/team/hub")) });
  const [busy, setBusy] = useState(false);
  const set = async (enabled: boolean) => {
    setBusy(true);
    try {
      await call(() => api.PUT("/api/v1/team/hub", { body: { enabled } }));
      toast(t(enabled ? "hub.turnedOn" : "hub.turnedOff"));
      void qc.invalidateQueries({ queryKey: ["team-hub"] });
    } catch (e) {
      toast(problem(e), "danger");
    } finally {
      setBusy(false);
    }
  };
  const data = hub.data;
  return (
    <Card title={t("hub.title")}>
      <div className="space-y-3" data-testid="team-hub-card">
        <p className="text-muted">{t("hub.intro")}</p>
        {hub.isError && <p role="alert">{problem(hub.error)}</p>}
        {data && (
          <>
            <p className="flex flex-wrap items-center gap-2">
              <Badge tone={data.enabled ? "ok" : "neutral"}>{t(data.enabled ? "hub.on" : "hub.off")}</Badge>
              <span className="text-sm" data-testid="hub-tailscale">
                {data.detected ? t("hub.detected", { ip: data.detected }) : t("hub.noTailscale")}
              </span>
            </p>
            {data.enabled && data.address && (
              <p className="text-sm">
                {t("hub.address")}{" "}
                <span className="font-mono" data-testid="hub-address">
                  {data.address}
                </span>
              </p>
            )}
            <p className="text-xs text-muted" data-testid="hub-message">
              {data.message}
            </p>
            <div className="flex flex-wrap gap-2">
              {data.enabled ? (
                <Button onClick={() => void set(false)} disabled={busy}>
                  {t("hub.turnOff")}
                </Button>
              ) : (
                <Button variant="primary" onClick={() => void set(true)} disabled={busy || !data.detected}>
                  {t("hub.turnOn")}
                </Button>
              )}
              <Button onClick={() => void hub.refetch()}>{t("hub.lookAgain")}</Button>
            </div>
            <details className="text-sm">
              <summary className="cursor-pointer font-medium">{t("hub.howTitle")}</summary>
              <ol className="mt-2 list-decimal space-y-1 pl-5 text-muted">
                <li>{t("hub.how1")}</li>
                <li>{t("hub.how2")}</li>
                <li>{t("hub.how3")}</li>
                <li>{t("hub.how4")}</li>
              </ol>
            </details>
          </>
        )}
      </div>
    </Card>
  );
}
