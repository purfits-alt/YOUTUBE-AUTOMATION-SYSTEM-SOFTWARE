import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Dialog } from "../components/Dialog";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card } from "../components/ui";
import { t } from "../i18n";
import { api, call, ProblemError } from "../lib/api/client";
import type { components } from "../lib/api/schema";
import { useFold } from "../components/Fold";

type Invitation = components["schemas"]["InvitationOut"];
type Mail = components["schemas"]["EmailPreview"];
type Issued = components["schemas"]["IssuedOut"];
type Channel = components["schemas"]["TeamChannelOut"];

const inputCls = "mt-1 w-full rounded-lg border border-line bg-bg px-3 py-2";
const ROLES = ["EDITOR", "AUTHOR", "SUBSCRIBER"] as const;
const DAYS = [0, 30, 90, 365] as const;

const schema = z.object({
  display_name: z.string().trim().min(1, t("users.nameRequired")).max(120),
  email: z.string().trim().email(t("users.emailInvalid")),
  role: z.enum(ROLES),
  days: z.coerce.number().int().min(0).max(3650),
});
type Form = z.input<typeof schema>;
type Values = z.output<typeof schema>;

function problem(e: unknown): string {
  return e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : t("states.errorTitle");
}

function date(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleDateString() : "";
}

function copy(text: string, done: () => void) {
  void navigator.clipboard?.writeText(text).then(done);
}

/** The e-mail as it will be sent, read before pressing Send (owner rule: nothing goes on its own). */
function MailPreview({ mail, id }: { mail: Mail; id: string }) {
  return (
    <div className="space-y-1 text-sm">
      <p>{t("invites.to", { to: mail.to })}</p>
      <p>{t("invites.subject", { subject: mail.subject })}</p>
      <label className="block" htmlFor={id}>
        {t("invites.mailText")}
        <textarea id={id} readOnly rows={10} value={mail.text} className={`${inputCls} font-mono text-xs`} />
      </label>
    </div>
  );
}

type Shown =
  | { kind: "invite"; invitation: Invitation; code: string; mail: Mail }
  | { kind: "licence"; name: string; issued: Issued; mail: Mail };

function ShownDialog({
  shown,
  canSend,
  onClose,
  onSent,
}: {
  shown: Shown;
  canSend: boolean;
  onClose: () => void;
  onSent: () => void;
}) {
  const toast = useToast();
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      const out =
        shown.kind === "invite"
          ? await call(() =>
              api.POST("/api/v1/invitations/{invitation_id}/send", {
                params: { path: { invitation_id: shown.invitation.id } },
              }),
            )
          : await call(() =>
              api.POST("/api/v1/licences/{licence_id}/send", {
                params: { path: { licence_id: shown.issued.licence.id } },
              }),
            );
      setResult(out);
      if (out.ok) onSent();
    } catch (e) {
      setResult({ ok: false, message: problem(e) });
    } finally {
      setBusy(false);
    }
  };
  const download = (out: Issued) => {
    const url = URL.createObjectURL(new Blob([out.token + "\n"], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = out.file_name;
    a.click();
    URL.revokeObjectURL(url);
  };
  const title =
    shown.kind === "invite"
      ? t("invites.dialogTitle", { name: shown.invitation.display_name })
      : t("invites.licenceTitle", { name: shown.name });
  return (
    <Dialog open title={title} onClose={onClose} testId={`shown-${shown.kind}`}>
      <div className="space-y-3">
        {shown.kind === "invite" ? (
          <div>
            <p className="text-sm font-medium">{t("invites.theCode")}</p>
            <p className="mt-1 font-mono text-lg tracking-wide" data-testid="invite-code">
              {shown.code}
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            <p className="text-sm">
              {t("invites.accepted", { name: shown.name, code: shown.issued.licence.pc_code })}
            </p>
            <label className="block text-sm" htmlFor="invite-licence-text">
              {t("invites.licenceText")}
              <textarea
                id="invite-licence-text"
                readOnly
                rows={4}
                value={shown.issued.token}
                className={`${inputCls} font-mono text-xs`}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => copy(shown.issued.token, () => toast(t("invites.copied")))}>
                {t("invites.copyLicence")}
              </Button>
              <Button onClick={() => download(shown.issued)}>
                {t("invites.download", { file: shown.issued.file_name })}
              </Button>
            </div>
          </div>
        )}
        <MailPreview mail={shown.mail} id={`mail-${shown.kind}`} />
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => void send()} disabled={!canSend || busy}>
            {shown.kind === "invite" ? t("invites.send") : t("invites.sendLicence")}
          </Button>
          <Button onClick={() => copy(shown.mail.text, () => toast(t("invites.copied")))}>
            {t("invites.copyMail")}
          </Button>
          <Button onClick={onClose}>{t("invites.close")}</Button>
        </div>
        {result && (
          <p
            role={result.ok ? "status" : "alert"}
            className={result.ok ? "text-sm" : "text-sm text-danger-text"}
          >
            {result.message}
          </p>
        )}
      </div>
    </Dialog>
  );
}

function InviteForm({ channels, onMade }: { channels: Channel[]; onMade: (s: Shown) => void }) {
  const [picked, setPicked] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Form, unknown, Values>({
    resolver: zodResolver(schema),
    defaultValues: { display_name: "", email: "", role: "AUTHOR", days: 0 },
  });
  const submit = form.handleSubmit(async (v) => {
    setError(null);
    try {
      const out = await call(() =>
        api.POST("/api/v1/invitations", {
          body: {
            display_name: v.display_name,
            email: v.email,
            role: v.role,
            channel_ids: picked,
            licence_days: v.days || null,
          },
        }),
      );
      form.reset();
      setPicked([]);
      onMade({ kind: "invite", invitation: out.invitation, code: out.code, mail: out.email });
    } catch (e) {
      setError(problem(e));
    }
  });
  const err = form.formState.errors;
  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-3 rounded-lg border border-line p-3" noValidate>
      <div className="grid gap-3 md:grid-cols-2">
        <label className="block text-sm">
          {t("invites.name")}
          <input className={inputCls} {...form.register("display_name")} />
          {err.display_name && <span className="text-danger-text">{err.display_name.message}</span>}
        </label>
        <label className="block text-sm">
          {t("invites.email")}
          <input className={inputCls} type="email" autoComplete="off" {...form.register("email")} />
          {err.email && <span className="text-danger-text">{err.email.message}</span>}
        </label>
        <label className="block text-sm">
          {t("invites.role")}
          <select className={inputCls} {...form.register("role")}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {t(`users.roles.${r}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-sm">
          {t("invites.ends")}
          <select className={inputCls} {...form.register("days")}>
            {DAYS.map((d) => (
              <option key={d} value={d}>
                {d ? t("invites.days", { n: d }) : t("invites.noEnd")}
              </option>
            ))}
          </select>
        </label>
      </div>
      <fieldset>
        <legend className="text-sm">{t("invites.channels")}</legend>
        {channels.length === 0 ? (
          <p className="text-sm text-muted">{t("users.noChannelsYet")}</p>
        ) : (
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
            {channels.map((c) => (
              <label key={c.id} className="flex items-center gap-1.5 text-sm" htmlFor={`inv-ch-${c.id}`}>
                <input
                  id={`inv-ch-${c.id}`}
                  type="checkbox"
                  checked={picked.includes(c.id)}
                  onChange={() =>
                    setPicked(picked.includes(c.id) ? picked.filter((x) => x !== c.id) : [...picked, c.id])
                  }
                />
                {c.name}
              </label>
            ))}
          </div>
        )}
      </fieldset>
      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}
      <Button variant="primary" type="submit" disabled={form.formState.isSubmitting}>
        {t("invites.make")}
      </Button>
    </form>
  );
}

function ReplyPaste({ onAccepted }: { onAccepted: (s: Shown) => void }) {
  const [reply, setReply] = useState("");
  const [error, setError] = useState<string | null>(null);
  const accept = async () => {
    setError(null);
    try {
      const out = await call(() => api.POST("/api/v1/invitations/accept", { body: { reply } }));
      setReply("");
      onAccepted({ kind: "licence", name: out.invitation.display_name, issued: out.issued, mail: out.email });
    } catch (e) {
      setError(problem(e));
    }
  };
  return (
    <div className="space-y-2 rounded-lg border border-line p-3">
      <p className="font-medium">{t("invites.replyTitle")}</p>
      <p className="text-xs text-muted">{t("invites.replyHelp")}</p>
      <label className="block text-sm" htmlFor="invite-reply">
        {t("invites.reply")}
        <textarea
          id="invite-reply"
          rows={3}
          spellCheck={false}
          className={`${inputCls} font-mono text-xs`}
          value={reply}
          onChange={(e) => setReply(e.target.value)}
        />
      </label>
      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}
      <Button variant="primary" onClick={() => void accept()} disabled={reply.trim().length < 10}>
        {t("invites.accept")}
      </Button>
    </div>
  );
}

/** Settings › Invitations (Phase 15T step T3, ADR-0055): invite a team member PC by e-mail. */
export function InvitationsCard() {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({
    queryKey: ["invitations"],
    queryFn: () => call(() => api.GET("/api/v1/invitations")),
  });
  const users = useQuery({ queryKey: ["users"], queryFn: () => call(() => api.GET("/api/v1/users")) });
  const [shown, setShown] = useState<Shown | null>(null);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["invitations"] });
    void qc.invalidateQueries({ queryKey: ["users"] });
  };
  const open = (s: Shown) => {
    setShown(s);
    refresh();
  };
  const show = async (inv: Invitation) => {
    try {
      const out = await call(() =>
        api.POST("/api/v1/invitations/{invitation_id}/show", { params: { path: { invitation_id: inv.id } } }),
      );
      setShown({ kind: "invite", invitation: out.invitation, code: out.code, mail: out.email });
    } catch (e) {
      toast(problem(e), "danger");
    }
  };
  const cancel = async (inv: Invitation) => {
    try {
      await call(() =>
        api.POST("/api/v1/invitations/{invitation_id}/cancel", {
          params: { path: { invitation_id: inv.id } },
        }),
      );
      toast(t("invites.cancelled"));
      refresh();
    } catch (e) {
      toast(problem(e), "danger");
    }
  };
  const approve = async (inv: Invitation) => {
    try {
      const out = await call(() =>
        api.POST("/api/v1/invitations/{invitation_id}/approve", {
          params: { path: { invitation_id: inv.id } },
        }),
      );
      toast(t("invites.approved", { name: inv.display_name }));
      open({ kind: "licence", name: out.invitation.display_name, issued: out.issued, mail: out.email });
    } catch (e) {
      toast(problem(e), "danger");
    }
  };
  const data = list.data;
  const fold = useFold(data?.items ?? []);
  return (
    <Card title={t("invites.title")}>
      <div className="space-y-4" data-testid="invitations-card">
        <p className="text-muted">{t("invites.intro")}</p>
        {data &&
          (data.sender ? (
            <p className="text-sm" data-testid="invite-sender">
              {t("invites.sender", { email: data.sender })}
            </p>
          ) : (
            <p className="text-sm text-warn-text" data-testid="invite-sender">
              {t("invites.noSender", { why: data.sender_problem ?? "" })}
            </p>
          ))}
        {list.isError && <p role="alert">{problem(list.error)}</p>}
        {users.data && <InviteForm channels={users.data.channels} onMade={open} />}
        <ReplyPaste onAccepted={open} />
        {data && (
          <div>
            <p className="font-medium">{t("invites.list")}</p>
            {data.items.length === 0 ? (
              <p className="text-sm text-muted">{t("invites.none")}</p>
            ) : (
              <>
                <ul className="divide-y divide-line" aria-label={t("invites.list")}>
                  {fold.shown.map((inv) => (
                    <li
                      key={inv.id}
                      className="flex flex-wrap items-center gap-2 py-2"
                      data-testid="invite-row"
                    >
                      <span className="min-w-48 flex-1">
                        <span className="font-medium">{inv.display_name}</span>{" "}
                        <span className="text-sm text-muted">{inv.email}</span>
                        <span className="block text-xs text-muted">
                          {t(`users.roles.${inv.role as (typeof ROLES)[number]}`)} ·{" "}
                          {t("invites.code", { hint: inv.code_hint })} ·{" "}
                          {inv.status === "ACCEPTED"
                            ? t("invites.onPc", { name: inv.pc_name ?? "PC", code: inv.pc_code ?? "" })
                            : inv.status === "REPLIED"
                              ? t("invites.replied", {
                                  name: inv.pc_name ?? "PC",
                                  code: inv.pc_code ?? "",
                                  date: date(inv.reply_at ?? inv.created_at),
                                })
                              : inv.status === "INVITED"
                                ? `${t("invites.until", { date: date(inv.expires_at) })} · ${
                                    inv.sent_at
                                      ? t("invites.sentAt", { date: date(inv.sent_at) })
                                      : t("invites.notSent")
                                  }`
                                : ""}
                        </span>
                      </span>
                      <Badge
                        tone={
                          inv.status === "ACCEPTED"
                            ? "ok"
                            : inv.status === "REPLIED"
                              ? "warn"
                              : inv.status === "INVITED"
                                ? "info"
                                : "neutral"
                        }
                      >
                        {t(
                          `invites.status.${inv.status as "INVITED" | "REPLIED" | "ACCEPTED" | "EXPIRED" | "CANCELLED"}`,
                        )}
                      </Badge>
                      {inv.status === "REPLIED" && (
                        <>
                          <Button variant="primary" onClick={() => void approve(inv)}>
                            {t("invites.approve")}
                          </Button>
                          <Button onClick={() => void cancel(inv)}>{t("invites.cancel")}</Button>
                        </>
                      )}
                      {inv.status === "INVITED" && (
                        <>
                          <Button onClick={() => void show(inv)}>{t("invites.show")}</Button>
                          <Button onClick={() => void cancel(inv)}>{t("invites.cancel")}</Button>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
                {fold.toggle}
              </>
            )}
          </div>
        )}
        {shown && (
          <ShownDialog
            shown={shown}
            canSend={Boolean(data?.sender)}
            onClose={() => setShown(null)}
            onSent={refresh}
          />
        )}
      </div>
    </Card>
  );
}
