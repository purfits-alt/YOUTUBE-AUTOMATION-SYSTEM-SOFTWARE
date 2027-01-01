import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { t } from "../i18n";
import { api, call, idempotencyKey, ProblemError } from "../lib/api/client";
import { useControls, useMe } from "../lib/useBackend";
import { ConfirmDialog } from "./ConfirmDialog";
import { Badge, Button } from "./ui";
import { useToast } from "./Toasts";

/**
 * The publishing kill switch (owner request 2027-01-01, Phase 16): stops only uploads and schedule
 * changes. Turning it on needs a reason; turning it off also needs the password (the API answers
 * 403 REAUTH_REQUIRED and the ReauthModal opens). Only shown to someone allowed to use it.
 */
export function PublishingSwitch() {
  const controls = useControls();
  const me = useMe();
  const qc = useQueryClient();
  const toast = useToast();
  const [dialog, setDialog] = useState<"on" | "off" | null>(null);
  const [reason, setReason] = useState("");
  if (!me.data?.permissions.includes("publishing.control") || !controls.data) return null;
  const active = controls.data.publishing_kill_switch;

  const change = async (next: boolean) => {
    try {
      // One key for this press, so the retry after the password prompt is the same request.
      const key = idempotencyKey();
      const body = { active: next, reason: reason.trim() || (next ? "" : "Uploads allowed again") };
      const out = await call(() =>
        api.POST("/api/v1/system/publishing-kill-switch", { body, headers: { "Idempotency-Key": key } }),
      );
      qc.setQueryData(["controls"], out);
      toast(t(next ? "pubSwitch.onToast" : "pubSwitch.offToast"));
    } catch (e) {
      if (e instanceof ProblemError) toast(e.problem.detail ?? e.problem.title, "danger");
    } finally {
      setDialog(null);
      setReason("");
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="publishing-switch">
      {active && <Badge tone="danger">{t("pubSwitch.onBadge")}</Badge>}
      <Button
        variant={active ? "primary" : "danger"}
        aria-pressed={active}
        title={t("pubSwitch.hint")}
        onClick={() => setDialog(active ? "off" : "on")}
        data-testid="publishing-switch-button"
      >
        {t(active ? "pubSwitch.turnOff" : "pubSwitch.turnOn")}
      </Button>
      <ConfirmDialog
        open={dialog === "on"}
        title={t("pubSwitch.onTitle")}
        body={t("pubSwitch.onBody")}
        confirmLabel={t("pubSwitch.turnOn")}
        danger
        confirmDisabled={reason.trim().length < 3}
        onConfirm={() => change(true)}
        onClose={() => setDialog(null)}
        testId="publishing-switch-on"
      >
        <label htmlFor="pub-switch-reason" className="mt-3 block text-sm font-medium">
          {t("pubSwitch.reason")}
        </label>
        <textarea
          id="pub-switch-reason"
          maxLength={500}
          rows={2}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          className="mt-1 w-full rounded-md border border-line bg-bg px-3 py-2 text-sm"
        />
      </ConfirmDialog>
      <ConfirmDialog
        open={dialog === "off"}
        title={t("pubSwitch.offTitle")}
        body={t("pubSwitch.offBody")}
        confirmLabel={t("pubSwitch.turnOff")}
        onConfirm={() => change(false)}
        onClose={() => setDialog(null)}
        testId="publishing-switch-off"
      />
    </div>
  );
}
