import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ProblemDisplay } from "../components/ProblemDisplay";
import { StateCard } from "../components/StateCard";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card, type Tone } from "../components/ui";
import { t } from "../i18n";
import {
  api,
  call,
  type NotifyChannelOut,
  type NotifyGmailAccountOut,
  type NotifyGmailOut,
  type NotifyGmailResultOut,
  type NotifyResultOut,
  type NotifyRouteOut,
  type NotifySettingsOut,
} from "../lib/api/client";
import { inputCls, problemText } from "./channels/common";
import { asProblem, LoadingSkeleton } from "./PageView";
import { useFold } from "../components/Fold";

type ChannelName = NotifyChannelOut["channel"];
const KEY = ["notify", "settings"] as const;

function useNotifySettings() {
  return useQuery({
    queryKey: KEY,
    queryFn: () => call(() => api.GET("/api/v1/notification-settings")),
  });
}

/** Shows the answer of a connect / test call and refreshes the settings. */
function useResult() {
  const qc = useQueryClient();
  const toast = useToast();
  return async (run: () => Promise<NotifyResultOut>) => {
    try {
      const out = await run();
      toast(out.message, out.ok ? "ok" : "danger");
    } catch (e) {
      toast(problemText(e), "danger");
    }
    await qc.invalidateQueries({ queryKey: ["notify"] });
  };
}

function Status({ ch }: { ch: NotifyChannelOut }) {
  const tone: Tone = ch.verified ? "ok" : ch.connected ? "warn" : "neutral";
  const key = ch.verified ? "on" : ch.connected ? "pending" : "off";
  return (
    <span data-testid={`notify-status-${ch.channel}`}>
      <Badge tone={tone}>{t(`notifyCenter.status.${key}`)}</Badge>
    </span>
  );
}

function ChannelActions({ ch, testLabel }: { ch: NotifyChannelOut; testLabel?: string }) {
  const result = useResult();
  const qc = useQueryClient();
  const toast = useToast();
  if (!ch.connected) return null;
  const disconnect = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/notification-channels/{channel}/disconnect", {
          params: { path: { channel: ch.channel } },
        }),
      );
      toast(t("notifyCenter.disconnected", { channel: ch.label }), "ok");
    } catch (e) {
      toast(problemText(e), "danger");
    }
    await qc.invalidateQueries({ queryKey: ["notify"] });
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      {!ch.verified && ch.last_problem ? (
        <p role="alert" data-testid={`notify-problem-${ch.channel}`} className="w-full text-sm text-danger">
          {t("notifyCenter.lastProblem", { problem: ch.last_problem })}
        </p>
      ) : null}
      {(ch.verified || ch.channel !== "TELEGRAM") && (
        <Button
          data-testid={`notify-test-${ch.channel}`}
          onClick={() =>
            void result(() =>
              call(() =>
                api.POST("/api/v1/notification-channels/{channel}/test", {
                  params: { path: { channel: ch.channel } },
                }),
              ),
            )
          }
        >
          {testLabel ?? t("notifyCenter.sendTest")}
        </Button>
      )}
      <Button
        variant="ghost"
        data-testid={`notify-disconnect-${ch.channel}`}
        onClick={() => void disconnect()}
      >
        {t("notifyCenter.disconnect")}
      </Button>
    </div>
  );
}

const tokenSchema = z.object({ token: z.string().trim().min(10, t("notifyCenter.telegram.tokenNeeded")) });

function TelegramCard({ ch }: { ch: NotifyChannelOut }) {
  const result = useResult();
  const form = useForm<z.infer<typeof tokenSchema>>({
    resolver: zodResolver(tokenSchema),
    defaultValues: { token: "" },
  });
  const connect = form.handleSubmit((v) =>
    result(async () => {
      const out = await call(() =>
        api.POST("/api/v1/notification-channels/telegram/connect", { body: { token: v.token } }),
      );
      form.reset();
      return out;
    }),
  );
  const verify = () =>
    void result(() => call(() => api.POST("/api/v1/notification-channels/telegram/verify")));
  return (
    <Card testId="notify-card-TELEGRAM">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{ch.label}</h2>
        <Status ch={ch} />
      </div>
      {ch.summary && <p className="mt-1 text-sm text-muted">{ch.summary}</p>}
      {!ch.verified && !ch.code && (
        <form className="mt-3 space-y-2" onSubmit={(e) => void connect(e)}>
          <ol className="list-decimal space-y-1 ps-5 text-sm">
            <li>{t("notifyCenter.telegram.step1")}</li>
            <li>{t("notifyCenter.telegram.step2")}</li>
          </ol>
          <label htmlFor="notify-telegram-token" className="block text-sm font-medium">
            {t("notifyCenter.telegram.token")}
          </label>
          <input
            id="notify-telegram-token"
            type="password"
            autoComplete="off"
            className={inputCls}
            {...form.register("token")}
          />
          {form.formState.errors.token && (
            <p role="alert" className="text-sm text-danger">
              {form.formState.errors.token.message}
            </p>
          )}
          <Button type="submit" variant="primary" disabled={form.formState.isSubmitting}>
            {t("notifyCenter.telegram.add")}
          </Button>
        </form>
      )}
      {!ch.verified && ch.code && (
        <div className="mt-3 space-y-2 text-sm" data-testid="notify-telegram-code">
          <p>{t("notifyCenter.telegram.step3", { code: ch.code })}</p>
          {ch.start_link && (
            <a
              className="text-accent underline"
              href={ch.start_link}
              target="_blank"
              rel="noreferrer noopener"
            >
              {t("notifyCenter.telegram.openBot")}
            </a>
          )}
          <div>
            <Button variant="primary" data-testid="notify-telegram-check" onClick={verify}>
              {t("notifyCenter.telegram.check")}
            </Button>
          </div>
        </div>
      )}
      <p className="mt-3 text-xs text-muted">{t("notifyCenter.telegram.localLinks")}</p>
      <div className="mt-3">
        <ChannelActions ch={ch} />
      </div>
    </Card>
  );
}

const emailSchema = z.object({
  host: z.string().trim().min(3, t("notifyCenter.email.hostNeeded")),
  port: z.enum(["465", "587"]),
  username: z.string().trim().max(254),
  password: z.string().max(500),
  from_addr: z.string().trim().email(t("notifyCenter.email.addressNeeded")),
  to_addr: z.string().trim().email(t("notifyCenter.email.addressNeeded")),
});
type EmailForm = z.infer<typeof emailSchema>;

const GMAIL_KEY = ["notify", "gmail"] as const;

const gmailClientSchema = z.object({
  client_id: z
    .string()
    .trim()
    .regex(/^\d+-[a-z0-9]+\.apps\.googleusercontent\.com$/, t("notifyCenter.gmail.clientIdBad")),
  client_secret: z.string().trim(),
  gcp_project_id: z.string().trim(),
  publishing_status: z.enum(["TESTING", "IN_PRODUCTION"]),
});
type GmailClientForm = z.infer<typeof gmailClientSchema>;

/** Opens Google's consent page; Google returns to /oauth/callback. */
async function startGmail(accountId?: string) {
  const r = await call(() =>
    api.POST("/api/v1/notification-channels/email/gmail", {
      body: accountId ? { account_id: accountId } : null,
    }),
  );
  window.location.assign(r.authorization_url);
}

function GmailClient({ data }: { data: NotifyGmailOut }) {
  const qc = useQueryClient();
  const toast = useToast();
  const client = data.client;
  const [editing, setEditing] = useState(false);
  const form = useForm<GmailClientForm>({
    resolver: zodResolver(gmailClientSchema),
    defaultValues: {
      client_id: "",
      client_secret: "",
      gcp_project_id: client?.gcp_project_id ?? "",
      publishing_status: client?.publishing_status ?? "TESTING",
    },
  });
  const save = form.handleSubmit(async (v) => {
    try {
      const out = await call(() =>
        api.PUT("/api/v1/notification-channels/email/gmail/client", {
          body: {
            client_id: v.client_id,
            client_secret: v.client_secret || null,
            gcp_project_id: v.gcp_project_id || null,
            publishing_status: v.publishing_status,
          },
        }),
      );
      toast(out.message, "ok");
      form.reset({ ...v, client_id: "", client_secret: "" });
      setEditing(false);
    } catch (e) {
      toast(problemText(e), "danger");
    }
    await qc.invalidateQueries({ queryKey: ["notify"] });
  });
  const errors = Object.values(form.formState.errors);
  const showForm = editing || !client;
  return (
    <section data-testid="notify-gmail-client" className="space-y-2">
      <h4 className="font-semibold">{t("notifyCenter.gmail.clientTitle")}</h4>
      {client ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
          <dt className="text-muted">{t("notifyCenter.gmail.projectNumber")}</dt>
          <dd data-testid="notify-gmail-project">{client.project_number ?? "?"}</dd>
          <dt className="text-muted">{t("notifyCenter.gmail.projectId")}</dt>
          <dd>{client.gcp_project_id ?? "—"}</dd>
          <dt className="text-muted">{t("notifyCenter.gmail.clientId")}</dt>
          <dd className="break-all">{client.client_id_masked}</dd>
          <dt className="text-muted">{t("notifyCenter.gmail.secret")}</dt>
          <dd>
            {client.has_secret ? t("notifyCenter.gmail.secretSaved") : t("notifyCenter.gmail.secretMissing")}
          </dd>
        </dl>
      ) : (
        <ol className="list-decimal space-y-1 ps-5">
          <li>{t("notifyCenter.gmail.clientStep1")}</li>
          <li>{t("notifyCenter.gmail.clientStep2", { redirect: data.redirect_uri })}</li>
          <li>{t("notifyCenter.gmail.clientStep3")}</li>
        </ol>
      )}
      {client && !editing ? (
        <Button variant="ghost" data-testid="notify-gmail-client-change" onClick={() => setEditing(true)}>
          {t("notifyCenter.gmail.clientChange")}
        </Button>
      ) : null}
      {showForm ? (
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => void save(e)}>
          <div className="sm:col-span-2">
            <label htmlFor="notify-gmail-client-id" className="text-sm font-medium">
              {t("notifyCenter.gmail.clientId")}
            </label>
            <input
              id="notify-gmail-client-id"
              className={inputCls}
              autoComplete="off"
              placeholder="123456789012-abc….apps.googleusercontent.com"
              {...form.register("client_id")}
            />
          </div>
          <div>
            <label htmlFor="notify-gmail-client-secret" className="text-sm font-medium">
              {t("notifyCenter.gmail.secret")}
            </label>
            <input
              id="notify-gmail-client-secret"
              type="password"
              className={inputCls}
              autoComplete="new-password"
              placeholder={client?.has_secret ? t("notifyCenter.gmail.secretKeep") : ""}
              {...form.register("client_secret")}
            />
          </div>
          <div>
            <label htmlFor="notify-gmail-project-id" className="text-sm font-medium">
              {t("notifyCenter.gmail.projectId")}
            </label>
            <input id="notify-gmail-project-id" className={inputCls} {...form.register("gcp_project_id")} />
          </div>
          <div>
            <label htmlFor="notify-gmail-publishing" className="text-sm font-medium">
              {t("notifyCenter.gmail.publishing")}
            </label>
            <select id="notify-gmail-publishing" className={inputCls} {...form.register("publishing_status")}>
              <option value="TESTING">{t("notifyCenter.gmail.testing")}</option>
              <option value="IN_PRODUCTION">{t("notifyCenter.gmail.production")}</option>
            </select>
          </div>
          {errors.length ? (
            <p role="alert" className="text-sm text-danger sm:col-span-2">
              {errors.map((e) => e?.message).join(" ")}
            </p>
          ) : null}
          <div className="flex gap-2 sm:col-span-2">
            <Button type="submit" data-testid="notify-gmail-client-save">
              {t("notifyCenter.gmail.clientSave")}
            </Button>
            {client ? (
              <Button variant="ghost" onClick={() => setEditing(false)}>
                {t("notifyCenter.gmail.cancel")}
              </Button>
            ) : null}
          </div>
        </form>
      ) : null}
    </section>
  );
}

const ACCOUNT_TONE: Record<NotifyGmailAccountOut["status"], Tone> = {
  WORKING: "ok",
  NOT_TESTED: "warn",
  RECONNECT: "danger",
  DISCONNECTED: "neutral",
};

function GmailAccountRow({ a }: { a: NotifyGmailAccountOut }) {
  const qc = useQueryClient();
  const toast = useToast();
  const act = async (run: () => Promise<NotifyGmailResultOut>) => {
    try {
      const out = await run();
      toast(out.message, out.ok ? "ok" : "danger");
    } catch (e) {
      toast(problemText(e), "danger");
    }
    await qc.invalidateQueries({ queryKey: ["notify"] });
  };
  const path = { params: { path: { account_id: a.id } } };
  const ends = a.signin_ends ? new Date(a.signin_ends).toLocaleDateString() : null;
  return (
    <li
      data-testid={`notify-gmail-account-${a.email}`}
      className="space-y-1 rounded-md border border-line p-2"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium break-all">{a.email}</span>
        <Badge tone={ACCOUNT_TONE[a.status]}>{t(`notifyCenter.gmail.status.${a.status}`)}</Badge>
        {a.is_sender ? <Badge tone="info">{t("notifyCenter.gmail.sender")}</Badge> : null}
      </div>
      {a.last_problem && a.status !== "WORKING" ? (
        <p role="alert" className="text-danger">
          {a.last_problem}
        </p>
      ) : null}
      {ends && a.status !== "DISCONNECTED" ? (
        <p className="text-muted">{t("notifyCenter.gmail.ends", { date: ends })}</p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {!a.is_sender && a.status !== "DISCONNECTED" ? (
          <Button
            variant="secondary"
            onClick={() =>
              void act(() =>
                call(() =>
                  api.POST("/api/v1/notification-channels/email/gmail/accounts/{account_id}/sender", path),
                ),
              )
            }
          >
            {t("notifyCenter.gmail.useSender")}
          </Button>
        ) : null}
        {a.status === "WORKING" || a.status === "NOT_TESTED" ? (
          <Button
            onClick={() =>
              void act(() =>
                call(() =>
                  api.POST("/api/v1/notification-channels/email/gmail/accounts/{account_id}/test", path),
                ),
              )
            }
          >
            {t("notifyCenter.sendTest")}
          </Button>
        ) : null}
        <Button
          variant={a.status === "RECONNECT" || a.status === "DISCONNECTED" ? "primary" : "ghost"}
          data-testid={`notify-gmail-reconnect-${a.email}`}
          onClick={() => void startGmail(a.id).catch((e: unknown) => toast(problemText(e), "danger"))}
        >
          {t("notifyCenter.gmail.reconnect")}
        </Button>
        {a.status !== "DISCONNECTED" ? (
          <Button
            variant="ghost"
            onClick={() =>
              void act(() =>
                call(() =>
                  api.POST(
                    "/api/v1/notification-channels/email/gmail/accounts/{account_id}/disconnect",
                    path,
                  ),
                ),
              )
            }
          >
            {t("notifyCenter.disconnect")}
          </Button>
        ) : null}
      </div>
    </li>
  );
}

function GmailSignIn({ smtpInUse }: { smtpInUse: boolean }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const q = useQuery({
    queryKey: GMAIL_KEY,
    queryFn: () => call(() => api.GET("/api/v1/notification-channels/email/gmail")),
  });
  const connect = async () => {
    setBusy(true);
    try {
      await startGmail();
    } catch (e) {
      toast(problemText(e), "danger");
      setBusy(false);
    }
  };
  return (
    <div data-testid="notify-gmail" className="mt-3 space-y-3 rounded-md border border-line p-3 text-sm">
      <h3 className="font-semibold">{t("notifyCenter.gmail.title")}</h3>
      <p>{t("notifyCenter.gmail.intro")}</p>
      {smtpInUse ? (
        <p role="status" data-testid="notify-gmail-smtp-in-use" className="text-warn-text">
          {t("notifyCenter.gmail.smtpInUse")}
        </p>
      ) : null}
      {q.isPending ? <LoadingSkeleton /> : null}
      {q.isError ? <ProblemDisplay problem={asProblem(q.error)} /> : null}
      {q.data ? (
        <>
          <GmailClient data={q.data} />
          <section className="space-y-2">
            <h4 className="font-semibold">{t("notifyCenter.gmail.accountsTitle")}</h4>
            {q.data.accounts.length ? (
              <ul className="space-y-2">
                {q.data.accounts.map((a) => (
                  <GmailAccountRow key={a.id} a={a} />
                ))}
              </ul>
            ) : (
              <p className="text-muted">{t("notifyCenter.gmail.noAccounts")}</p>
            )}
            <Button
              data-testid="notify-gmail-connect"
              disabled={busy || !q.data.client}
              onClick={() => void connect()}
            >
              {t("notifyCenter.gmail.connect")}
            </Button>
            <p className="text-muted">{t("notifyCenter.gmail.testUsers")}</p>
          </section>
        </>
      ) : null}
    </div>
  );
}

function EmailCard({ ch }: { ch: NotifyChannelOut }) {
  const result = useResult();
  const form = useForm<EmailForm>({
    resolver: zodResolver(emailSchema),
    defaultValues: {
      host: ch.email_host ?? "smtp.gmail.com",
      port: ch.email_port === 465 ? "465" : "587",
      username: ch.email_username ?? "",
      password: "",
      from_addr: ch.email_from ?? "",
      to_addr: ch.email_mode === "SMTP" ? (ch.email_to ?? "") : "",
    },
  });
  const save = form.handleSubmit((v) =>
    result(() =>
      call(() =>
        api.POST("/api/v1/notification-channels/email", {
          body: { ...v, port: Number(v.port), password: v.password || null },
        }),
      ),
    ),
  );
  const errors = Object.values(form.formState.errors);
  return (
    <Card testId="notify-card-EMAIL">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{ch.label}</h2>
        <Status ch={ch} />
      </div>
      {ch.email_mode === "GMAIL" ? (
        <div className="mt-3">
          <ChannelActions ch={ch} testLabel={t("notifyCenter.email.testGmail")} />
        </div>
      ) : null}
      <GmailSignIn smtpInUse={ch.email_mode === "SMTP"} />
      <details className="mt-3">
        <summary className="cursor-pointer text-sm font-medium">
          {t("notifyCenter.email.smtpTitle")}
          {ch.email_mode === "SMTP" ? ` (${t("notifyCenter.email.inUse")})` : ""}
        </summary>
        <p className="mt-1 text-sm text-muted">{t("notifyCenter.email.intro")}</p>
        <form className="mt-3 grid gap-3 sm:grid-cols-2" onSubmit={(e) => void save(e)}>
          <div>
            <label htmlFor="notify-email-host" className="text-sm font-medium">
              {t("notifyCenter.email.host")}
            </label>
            <input
              id="notify-email-host"
              className={inputCls}
              placeholder="smtp.gmail.com"
              {...form.register("host")}
            />
          </div>
          <div>
            <label htmlFor="notify-email-port" className="text-sm font-medium">
              {t("notifyCenter.email.port")}
            </label>
            <select id="notify-email-port" className={inputCls} {...form.register("port")}>
              <option value="587">587 (STARTTLS)</option>
              <option value="465">465 (SSL)</option>
            </select>
          </div>
          <div>
            <label htmlFor="notify-email-user" className="text-sm font-medium">
              {t("notifyCenter.email.username")}
            </label>
            <input
              id="notify-email-user"
              className={inputCls}
              autoComplete="off"
              {...form.register("username")}
            />
          </div>
          <div>
            <label htmlFor="notify-email-password" className="text-sm font-medium">
              {t("notifyCenter.email.password")}
            </label>
            <input
              id="notify-email-password"
              type="password"
              autoComplete="new-password"
              className={inputCls}
              placeholder={ch.connected ? t("notifyCenter.keepSaved") : ""}
              {...form.register("password")}
            />
          </div>
          <div>
            <label htmlFor="notify-email-from" className="text-sm font-medium">
              {t("notifyCenter.email.from")}
            </label>
            <input id="notify-email-from" className={inputCls} {...form.register("from_addr")} />
          </div>
          <div>
            <label htmlFor="notify-email-to" className="text-sm font-medium">
              {t("notifyCenter.email.to")}
            </label>
            <input id="notify-email-to" className={inputCls} {...form.register("to_addr")} />
          </div>
          {errors.length > 0 && (
            <p role="alert" className="text-sm text-danger sm:col-span-2">
              {errors[0]?.message}
            </p>
          )}
          <div className="sm:col-span-2">
            <Button type="submit" variant="primary" disabled={form.formState.isSubmitting}>
              {t("notifyCenter.saveAndTest")}
            </Button>
          </div>
        </form>
        {ch.email_mode === "SMTP" ? (
          <div className="mt-3">
            <ChannelActions ch={ch} testLabel={t("notifyCenter.email.testSmtp")} />
          </div>
        ) : null}
      </details>
    </Card>
  );
}

const semrsSchema = z
  .object({
    push_url: z.string().trim().startsWith("https://cs.semrs.com/", t("notifyCenter.semrs.onlyHost")),
    data_url: z.string().trim(),
    key: z.string().max(500),
    daily_summary: z.boolean(),
  })
  .refine((v) => !v.data_url || v.data_url.startsWith("https://cs.semrs.com/"), {
    message: t("notifyCenter.semrs.onlyHost"),
    path: ["data_url"],
  })
  .refine((v) => !v.daily_summary || v.data_url.length > 0, {
    message: t("notifyCenter.semrs.dataNeeded"),
    path: ["data_url"],
  });
type SemrsForm = z.infer<typeof semrsSchema>;

function SemrsCard({ ch }: { ch: NotifyChannelOut }) {
  const result = useResult();
  const form = useForm<SemrsForm>({
    resolver: zodResolver(semrsSchema),
    defaultValues: {
      push_url: ch.push_url ?? "",
      data_url: ch.data_url ?? "",
      key: "",
      daily_summary: ch.daily_summary ?? false,
    },
  });
  const save = form.handleSubmit((v) =>
    result(() =>
      call(() =>
        api.POST("/api/v1/notification-channels/semrs", {
          body: {
            push_url: v.push_url,
            data_url: v.data_url || null,
            key: v.key || null,
            daily_summary: v.daily_summary,
          },
        }),
      ),
    ),
  );
  const errors = Object.values(form.formState.errors);
  return (
    <Card testId="notify-card-SEMRS">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{ch.label}</h2>
        <Status ch={ch} />
      </div>
      <p className="mt-1 text-sm text-muted">{t("notifyCenter.semrs.intro")}</p>
      <form className="mt-3 space-y-3" onSubmit={(e) => void save(e)}>
        <div>
          <label htmlFor="notify-semrs-push" className="text-sm font-medium">
            {t("notifyCenter.semrs.pushUrl")}
          </label>
          <input
            id="notify-semrs-push"
            className={inputCls}
            placeholder="https://cs.semrs.com/…"
            {...form.register("push_url")}
          />
        </div>
        <div>
          <label htmlFor="notify-semrs-key" className="text-sm font-medium">
            {t("notifyCenter.semrs.key")}
          </label>
          <input
            id="notify-semrs-key"
            type="password"
            autoComplete="off"
            className={inputCls}
            placeholder={ch.connected ? t("notifyCenter.keepSaved") : ""}
            {...form.register("key")}
          />
        </div>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" {...form.register("daily_summary")} />
          <span>{t("notifyCenter.semrs.daily")}</span>
        </label>
        <div>
          <label htmlFor="notify-semrs-data" className="text-sm font-medium">
            {t("notifyCenter.semrs.dataUrl")}
          </label>
          <input
            id="notify-semrs-data"
            className={inputCls}
            placeholder="https://cs.semrs.com/…"
            {...form.register("data_url")}
          />
        </div>
        {errors.length > 0 && (
          <p role="alert" className="text-sm text-danger">
            {errors[0]?.message}
          </p>
        )}
        <Button type="submit" variant="primary" disabled={form.formState.isSubmitting}>
          {t("notifyCenter.saveAndTest")}
        </Button>
      </form>
      {ch.last_summary && (
        <p className="mt-2 text-xs text-muted">{t("notifyCenter.semrs.last", { last: ch.last_summary })}</p>
      )}
      <div className="mt-3">
        <ChannelActions ch={ch} />
      </div>
    </Card>
  );
}

function channel(s: NotifySettingsOut, name: ChannelName): NotifyChannelOut {
  const ch = s.channels.find((c) => c.channel === name);
  if (!ch) throw new Error(`missing channel ${name}`);
  return ch;
}

/** Notification Center › Channels: Telegram, e-mail and SEMRS push (Phase 14, ADR-0051). */
export function NotifyChannelsTab() {
  const q = useNotifySettings();
  if (q.isPending) return <LoadingSkeleton />;
  if (q.isError) return <ProblemDisplay problem={asProblem(q.error)} onRetry={() => void q.refetch()} />;
  const s = q.data;
  return (
    <div className="grid gap-4 lg:grid-cols-2" data-testid="notify-channels">
      <TelegramCard key={`tg-${channel(s, "TELEGRAM").summary ?? ""}`} ch={channel(s, "TELEGRAM")} />
      <EmailCard key={`em-${channel(s, "EMAIL").summary ?? ""}`} ch={channel(s, "EMAIL")} />
      <SemrsCard key={`se-${channel(s, "SEMRS").summary ?? ""}`} ch={channel(s, "SEMRS")} />
    </div>
  );
}

type Mode = "OFF" | "NONE" | "DAILY" | "WEEKLY";
const MODES: Mode[] = ["NONE", "DAILY", "WEEKLY", "OFF"];
const modeOf = (r: NotifyRouteOut): Mode => (r.enabled ? r.digest : "OFF");

const quietSchema = z.object({
  start: z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/),
  end: z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/),
});

function QuietHours({ s }: { s: NotifySettingsOut }) {
  const qc = useQueryClient();
  const toast = useToast();
  const form = useForm<z.infer<typeof quietSchema>>({
    resolver: zodResolver(quietSchema),
    defaultValues: { start: s.quiet_hours.start, end: s.quiet_hours.end },
  });
  const save = form.handleSubmit(async (v) => {
    try {
      const out = await call(() => api.PUT("/api/v1/notification-settings/quiet-hours", { body: v }));
      qc.setQueryData(KEY, out);
      toast(t("notifyCenter.saved"), "ok");
    } catch (e) {
      toast(problemText(e), "danger");
    }
  });
  return (
    <Card>
      <h2 className="text-lg font-semibold">{t("notifyCenter.quiet.title")}</h2>
      <p className="mt-1 text-sm text-muted">
        {t("notifyCenter.quiet.intro", { tz: s.quiet_hours.timezone, digest: s.digest_time })}
      </p>
      <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => void save(e)}>
        <div>
          <label htmlFor="notify-quiet-start" className="text-sm font-medium">
            {t("notifyCenter.quiet.start")}
          </label>
          <input id="notify-quiet-start" type="time" className={inputCls} {...form.register("start")} />
        </div>
        <div>
          <label htmlFor="notify-quiet-end" className="text-sm font-medium">
            {t("notifyCenter.quiet.end")}
          </label>
          <input id="notify-quiet-end" type="time" className={inputCls} {...form.register("end")} />
        </div>
        <Button type="submit">{t("notifyCenter.quiet.save")}</Button>
      </form>
    </Card>
  );
}

/** Notification Center › Events: quiet hours and what goes where (CRITICAL always at once). */
export function NotifyEventsTab() {
  const q = useNotifySettings();
  const qc = useQueryClient();
  const toast = useToast();
  const [changes, setChanges] = useState<Record<string, Mode>>({});
  useEffect(() => setChanges({}), [q.data]);
  const groups = useMemo(() => {
    const out = new Map<string, NotifySettingsOut["events"]>();
    for (const e of q.data?.events ?? []) out.set(e.group, [...(out.get(e.group) ?? []), e]);
    return [...out.entries()];
  }, [q.data]);
  if (q.isPending) return <LoadingSkeleton />;
  if (q.isError) return <ProblemDisplay problem={asProblem(q.error)} onRetry={() => void q.refetch()} />;
  const s = q.data;
  const save = async (reset: boolean) => {
    const items = reset
      ? []
      : Object.entries(changes).map(([k, mode]) => {
          const [event_type = "", ch = "TELEGRAM"] = k.split("|");
          return {
            event_type,
            channel: ch as ChannelName,
            enabled: mode !== "OFF",
            digest: mode === "OFF" ? ("NONE" as const) : mode,
          };
        });
    try {
      const out = await call(() =>
        api.PUT("/api/v1/notification-settings/preferences", { body: { items, reset } }),
      );
      qc.setQueryData(KEY, out);
      toast(t(reset ? "notifyCenter.events.resetDone" : "notifyCenter.saved"), "ok");
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  /** One Gmail for everything (owner request 2026-12-25): every alert goes to e-mail at once. */
  const allByEmail = async () => {
    const items = s.events.flatMap((e) =>
      e.routes
        .filter((r) => r.channel === "EMAIL" && !r.locked)
        .map((r) => ({
          event_type: e.event_type,
          channel: r.channel,
          enabled: true,
          digest: "NONE" as const,
        })),
    );
    try {
      const out = await call(() =>
        api.PUT("/api/v1/notification-settings/preferences", { body: { items, reset: false } }),
      );
      qc.setQueryData(KEY, out);
      toast(t("notifyCenter.events.allEmailDone"), "ok");
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const labels = Object.fromEntries(s.channels.map((c) => [c.channel, c.label]));
  return (
    <div className="space-y-4" data-testid="notify-events">
      <QuietHours key={`${s.quiet_hours.start}-${s.quiet_hours.end}`} s={s} />
      <Card>
        <h2 className="text-lg font-semibold">{t("notifyCenter.events.title")}</h2>
        <p className="mt-1 text-sm text-muted">{t("notifyCenter.events.intro")}</p>
        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md border border-line p-3 text-sm">
          <p className="w-full">{t("notifyCenter.events.allEmailIntro")}</p>
          <Button data-testid="notify-all-email" onClick={() => void allByEmail()}>
            {t("notifyCenter.events.allEmail")}
          </Button>
        </div>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead>
              <tr className="text-start text-muted">
                <th scope="col" className="py-2 text-start font-medium">
                  {t("notifyCenter.events.event")}
                </th>
                {s.channels.map((c) => (
                  <th key={c.channel} scope="col" className="py-2 text-start font-medium">
                    {c.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {groups.map(([group, events]) => [
                <tr key={`g-${group}`}>
                  <th colSpan={4} scope="colgroup" className="pt-4 pb-1 text-start font-semibold">
                    {group}
                  </th>
                </tr>,
                ...events.map((e) => (
                  <tr key={e.event_type} className="border-t border-line" data-testid="notify-event-row">
                    <th scope="row" className="py-2 pe-3 text-start font-normal">
                      {e.label}
                      {e.severity !== "INFO" && (
                        <span className="ms-2">
                          <Badge tone={e.severity === "CRITICAL" ? "danger" : "warn"}>
                            {t(`notificationsPage.severity.${e.severity}`)}
                          </Badge>
                        </span>
                      )}
                    </th>
                    {e.routes.map((r) => {
                      const k = `${e.event_type}|${r.channel}`;
                      const value = changes[k] ?? modeOf(r);
                      return (
                        <td key={r.channel} className="py-2 pe-3">
                          {r.locked ? (
                            <span className="text-muted">{t("notifyCenter.events.always")}</span>
                          ) : (
                            <select
                              aria-label={t("notifyCenter.events.choice", {
                                event: e.label,
                                channel: labels[r.channel] ?? r.channel,
                              })}
                              className="rounded-lg border border-line bg-bg px-2 py-1"
                              value={value}
                              onChange={(ev) => setChanges((c) => ({ ...c, [k]: ev.target.value as Mode }))}
                            >
                              {MODES.map((m) => (
                                <option key={m} value={m}>
                                  {t(`notifyCenter.mode.${m}`)}
                                </option>
                              ))}
                            </select>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                )),
              ])}
            </tbody>
          </table>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button
            variant="primary"
            data-testid="notify-events-save"
            disabled={Object.keys(changes).length === 0}
            onClick={() => void save(false)}
          >
            {t("notifyCenter.save")}
          </Button>
          <Button variant="ghost" onClick={() => void save(true)}>
            {t("notifyCenter.events.reset")}
          </Button>
        </div>
      </Card>
    </div>
  );
}

const STATE_TONE: Record<string, Tone> = {
  SENT: "ok",
  FAILED: "danger",
  RETRYING: "warn",
  DEFERRED: "info",
  DIGEST_PENDING: "info",
  QUEUED: "neutral",
};

/** Notification Center › Deliveries: what went to Telegram, e-mail and SEMRS, and what failed. */
export function NotifyDeliveriesTab() {
  const q = useQuery({
    queryKey: ["notify", "deliveries"],
    queryFn: () =>
      call(() => api.GET("/api/v1/notification-deliveries", { params: { query: { limit: 50 } } })),
  });
  const fold = useFold(q.data?.items ?? []);
  if (q.isPending) return <LoadingSkeleton />;
  if (q.isError) return <ProblemDisplay problem={asProblem(q.error)} onRetry={() => void q.refetch()} />;
  if (q.data.items.length === 0)
    return (
      <StateCard
        message={t("notifyCenter.deliveries.empty")}
        actionLabel={t("notifyCenter.deliveries.refresh")}
        onAction={() => void q.refetch()}
      />
    );
  return (
    <Card testId="notify-deliveries">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-sm">
          <thead>
            <tr className="text-muted">
              {(["when", "channel", "message", "state", "error"] as const).map((c) => (
                <th key={c} scope="col" className="py-2 pe-3 text-start font-medium">
                  {t(`notifyCenter.deliveries.${c}`)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {fold.shown.map((d) => (
              <tr key={d.id} className="border-t border-line" data-testid="notify-delivery-row">
                <td className="py-2 pe-3 whitespace-nowrap">
                  <time dateTime={d.sent_at ?? d.created_at}>
                    {new Date(d.sent_at ?? d.created_at).toLocaleString()}
                  </time>
                </td>
                <td className="py-2 pe-3">{t(`notifyCenter.channel.${d.channel}`)}</td>
                <td className="py-2 pe-3">{d.title}</td>
                <td className="py-2 pe-3">
                  <Badge tone={STATE_TONE[d.state] ?? "neutral"}>{t(`notifyCenter.state.${d.state}`)}</Badge>
                  {d.attempts > 1 && (
                    <span className="ms-1 text-xs text-muted">
                      {t("notifyCenter.deliveries.attempts", { count: d.attempts })}
                    </span>
                  )}
                </td>
                <td className="py-2 pe-3 text-muted">{d.last_error ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {fold.toggle}
      </div>
    </Card>
  );
}
