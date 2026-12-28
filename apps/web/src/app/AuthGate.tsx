import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { BrandLogo, BrandName } from "../components/Brand";
import { Lottie } from "../components/Lottie";
import { Button } from "../components/ui";
import { t } from "../i18n";
import { api, call, ProblemError } from "../lib/api/client";
import type { components } from "../lib/api/schema";
import { useMe } from "../lib/useBackend";

const loginSchema = z.object({
  email: z.string().trim().min(3, t("login.emailRequired")).max(254),
  password: z.string().min(1, t("login.passwordRequired")).max(1024),
});
const codeSchema = z.object({ code: z.string().trim().min(6, t("login.codeRequired")).max(20) });

function message(e: unknown): string {
  return e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : t("states.errorTitle");
}

function Frame({ children }: { children: ReactNode }) {
  return (
    <main className="tf-hero grid min-h-screen place-items-center bg-bg px-4 py-10">
      <div className="tf-card tf-rise w-full max-w-md rounded-2xl border border-line bg-surface p-7">
        <div className="mb-5 flex items-center gap-3">
          <BrandLogo className="size-10" />
          <div>
            <p className="text-xl font-bold">
              <BrandName />
            </p>
            <p className="text-xs text-muted">{t("app.tagline")}</p>
          </div>
        </div>
        {children}
      </div>
    </main>
  );
}

function Field({
  id,
  label,
  error,
  children,
}: {
  id: string;
  label: string;
  error?: string | undefined;
  children: ReactNode;
}) {
  return (
    <div className="mt-4">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      {children}
      {error && (
        <p id={`${id}-error`} role="alert" className="mt-1 text-sm text-danger-text">
          {error}
        </p>
      )}
    </div>
  );
}

const inputCls = "mt-1 w-full rounded-lg border border-line bg-bg px-3 py-2";

function LoginForm({ onDone }: { onDone: () => void }) {
  const [serverError, setServerError] = useState<string | null>(null);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof loginSchema>>({
    resolver: zodResolver(loginSchema),
  });
  const submit = handleSubmit(async (values) => {
    setServerError(null);
    try {
      await call(() => api.POST("/api/v1/auth/login", { body: values }));
      onDone();
    } catch (e) {
      setServerError(message(e));
    }
  });
  return (
    <form onSubmit={(e) => void submit(e)} noValidate data-testid="login-form">
      <h1 className="text-2xl font-bold">{t("login.title")}</h1>
      <p className="mt-1 text-sm text-muted">{t("login.subtitle")}</p>
      <Field id="login-email" label={t("login.email")} error={formState.errors.email?.message}>
        <input
          id="login-email"
          type="email"
          autoComplete="username"
          className={inputCls}
          {...register("email")}
        />
      </Field>
      <Field id="login-password" label={t("login.password")} error={formState.errors.password?.message}>
        <input
          id="login-password"
          type="password"
          autoComplete="current-password"
          className={inputCls}
          {...register("password")}
        />
      </Field>
      {serverError && (
        <p role="alert" className="mt-4 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger-text">
          {serverError}
        </p>
      )}
      <Button type="submit" variant="primary" className="mt-6 w-full" disabled={formState.isSubmitting}>
        {t("login.submit")}
      </Button>
      <p className="mt-4 text-xs text-muted">{t("login.help")}</p>
    </form>
  );
}

function MfaForm({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const [serverError, setServerError] = useState<string | null>(null);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof codeSchema>>({
    resolver: zodResolver(codeSchema),
  });
  const submit = handleSubmit(async ({ code }) => {
    setServerError(null);
    try {
      await call(() => api.POST("/api/v1/auth/mfa/verify", { body: { code } }));
      onDone();
    } catch (e) {
      setServerError(message(e));
    }
  });
  const signOut = async () => {
    await call(() => api.POST("/api/v1/auth/logout")).catch(() => undefined);
    await qc.invalidateQueries({ queryKey: ["me"] });
  };
  return (
    <form onSubmit={(e) => void submit(e)} noValidate data-testid="mfa-form">
      <h1 className="text-2xl font-bold">{t("login.mfaTitle")}</h1>
      <p className="mt-1 text-sm text-muted">{t("login.mfaSubtitle")}</p>
      <Field id="mfa-code" label={t("login.code")} error={formState.errors.code?.message}>
        <input
          id="mfa-code"
          inputMode="numeric"
          autoComplete="one-time-code"
          className={inputCls}
          {...register("code")}
        />
      </Field>
      {serverError && (
        <p role="alert" className="mt-4 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger-text">
          {serverError}
        </p>
      )}
      <Button type="submit" variant="primary" className="mt-6 w-full" disabled={formState.isSubmitting}>
        {t("login.verify")}
      </Button>
      <button
        type="button"
        className="mt-3 text-sm text-accent tf-btn-3d tf-btn-soft rounded-md px-2 py-0.5"
        onClick={() => void signOut()}
      >
        {t("login.useOtherAccount")}
      </button>
    </form>
  );
}

/** Shows the sign-in screens until /auth/me confirms a full session (FRONTEND_SPECIFICATION §0.5). */
type TeamStatus = components["schemas"]["TeamStatusOut"];

const activateSchema = z
  .object({
    licence: z.string().trim().min(10, t("activate.licenceRequired")).max(200000),
    password: z.string().max(200),
    repeat: z.string().max(200),
  })
  .refine((v) => v.password === v.repeat, { message: t("activate.notSame"), path: ["repeat"] });

/**
 * A locked PC: show its code and take the licence for it.
 * - A worker PC (Team edition, ADR-0055 T2): the licence from its Admin.
 * - A new Admin PC (C3, owner decision D-18): the Admin licence from the owner.
 */
/** Phase 15T T3: on a team member PC, the invitation code becomes the reply code for the Admin. */
function InvitationReply({ onSent }: { onSent: () => void }) {
  const [code, setCode] = useState("");
  const [address, setAddress] = useState("");
  const [sending, setSending] = useState(false);
  const [reply, setReply] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const make = async () => {
    setError(null);
    try {
      const out = await call(() => api.POST("/api/v1/team/reply-code", { body: { code } }));
      setReply(out.reply);
      setCopied(false);
    } catch (e) {
      setError(message(e));
    }
  };
  const send = async () => {
    setError(null);
    setSending(true);
    try {
      await call(() => api.POST("/api/v1/team/hub-join", { body: { code, hub: address } }));
      onSent();
    } catch (e) {
      setError(message(e));
    } finally {
      setSending(false);
    }
  };
  return (
    <div className="mt-4 rounded-lg border border-line p-3" data-testid="invite-reply">
      <p className="text-sm font-medium">{t("activate.inviteTitle")}</p>
      <p className="mt-1 text-xs text-muted">{t("activate.inviteHelp")}</p>
      <label className="mt-2 block text-sm" htmlFor="invite-code">
        {t("activate.inviteCode")}
        <input
          id="invite-code"
          className={`${inputCls} font-mono`}
          placeholder="TFI-ABCD-EFGH-JKMN-PQRS"
          spellCheck={false}
          value={code}
          onChange={(e) => setCode(e.target.value)}
        />
      </label>
      <label className="mt-2 block text-sm" htmlFor="invite-hub">
        {t("activate.hubAddress")}
        <input
          id="invite-hub"
          className={`${inputCls} font-mono`}
          placeholder="100.101.102.103"
          spellCheck={false}
          value={address}
          onChange={(e) => setAddress(e.target.value)}
        />
      </label>
      <p className="mt-1 text-xs text-muted">{t("activate.hubOr")}</p>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button
          variant="primary"
          onClick={() => void send()}
          disabled={code.trim().length < 10 || address.trim().length < 7 || sending}
        >
          {t("activate.sendReply")}
        </Button>
        <Button onClick={() => void make()} disabled={code.trim().length < 10}>
          {t("activate.makeReply")}
        </Button>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-danger-text">
          {error}
        </p>
      )}
      {reply && (
        <div className="mt-3 space-y-2">
          <label className="block text-sm" htmlFor="invite-reply-text">
            {t("activate.replyCode")}
            <textarea
              id="invite-reply-text"
              readOnly
              rows={3}
              value={reply}
              className={`${inputCls} font-mono text-xs`}
            />
          </label>
          <Button
            onClick={() => {
              void navigator.clipboard?.writeText(reply).then(() => setCopied(true));
            }}
          >
            {copied ? t("activate.copied") : t("activate.copyReply")}
          </Button>
          <p className="text-xs text-muted">{t("activate.replyHelp")}</p>
        </div>
      )}
    </div>
  );
}

/** T4: the link to the Admin's hub — waiting for the licence, or the check-in that keeps this PC open. */
function HubPanel({ status, onDone }: { status: TeamStatus; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hub = status.hub;
  if (!hub) return null;
  const join = hub.join;
  const check = async () => {
    setError(null);
    setBusy(true);
    try {
      await call(() => api.POST("/api/v1/team/hub-check"));
      onDone();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  };
  const asked = join?.last_poll_at ?? hub.last_checkin_at;
  const problem = join ? join.problem : hub.problem;
  const title = join
    ? join.status === "WAITING"
      ? t("activate.waitingTitle")
      : join.status === "READY"
        ? t("activate.readyTitle")
        : t("activate.joinEnded")
    : t("activate.hubLink", { address: hub.address ?? "" });
  return (
    <div className="mt-4 rounded-lg border border-line p-3" data-testid="hub-panel" aria-live="polite">
      <p className="text-sm font-medium">{title}</p>
      {join?.status === "WAITING" && <p className="mt-1 text-xs text-muted">{t("activate.waitingHelp")}</p>}
      {join?.status === "READY" && <p className="mt-1 text-xs text-muted">{t("activate.readyHelp")}</p>}
      {asked && (
        <p className="mt-1 text-xs text-muted">
          {t("activate.lastAsked", { when: new Date(asked).toLocaleString() })}
        </p>
      )}
      {problem && (
        <p role="alert" className="mt-1 text-sm text-danger-text" data-testid="hub-problem">
          {t("activate.hubProblem", { problem })}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-1 text-sm text-danger-text">
          {error}
        </p>
      )}
      {join?.status !== "READY" && (
        <Button className="mt-2" onClick={() => void check()} disabled={busy}>
          {busy ? t("activate.checking") : t("activate.checkNow")}
        </Button>
      )}
    </div>
  );
}

function Activation({
  status,
  onDone,
  admin = false,
}: {
  status: TeamStatus;
  onDone: () => void;
  admin?: boolean;
}) {
  const [serverError, setServerError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const needsPassword = !status.has_account;
  const arrived = status.hub?.join?.status === "READY" ? (status.hub.join.licence ?? "") : "";
  const { register, handleSubmit, formState, setValue, setError } = useForm<z.infer<typeof activateSchema>>({
    resolver: zodResolver(activateSchema),
    defaultValues: { licence: arrived, password: "", repeat: "" },
  });
  useEffect(() => {
    if (arrived) setValue("licence", arrived, { shouldValidate: true });
  }, [arrived, setValue]);
  const submit = handleSubmit(async (v) => {
    setServerError(null);
    if (needsPassword && v.password.length < 12) {
      setError("password", { message: t("activate.passwordShort") });
      return;
    }
    try {
      const body = { licence: v.licence, password: needsPassword ? v.password : null };
      await call(() =>
        admin
          ? api.POST("/api/v1/team/admin-activate", { body })
          : api.POST("/api/v1/team/activate", { body }),
      );
      onDone();
    } catch (e) {
      setServerError(message(e));
    }
  });
  const readFile = async (file: File | undefined) => {
    if (file) setValue("licence", (await file.text()).trim(), { shouldValidate: true });
  };
  return (
    <form onSubmit={(e) => void submit(e)} noValidate data-testid="activate-form">
      {admin ? (
        <>
          <h1 className="text-2xl font-bold">{t("activate.notAdminTitle")}</h1>
          <p role="alert" className="mt-3 text-sm">
            {status.message}
          </p>
          <p className="mt-3 text-sm text-muted">{t("activate.notAdminHelp")}</p>
        </>
      ) : (
        <>
          <h1 className="text-2xl font-bold">{t("activate.title")}</h1>
          <p className="mt-1 text-sm text-muted">{status.message ?? t("activate.intro")}</p>
        </>
      )}
      {!admin && <HubPanel status={status} onDone={onDone} />}
      {!admin && !status.hub?.address && status.hub?.join?.status !== "WAITING" && (
        <InvitationReply onSent={onDone} />
      )}
      {status.pc_code && (
        <div className="mt-4 rounded-lg border border-line p-3">
          <p className="text-sm font-medium">{t(admin ? "activate.pcCode" : "activate.pcCodeNoInvite")}</p>
          <p className="mt-1 font-mono text-lg tracking-wide" data-testid="pc-code">
            {status.pc_code}
          </p>
          <Button
            className="mt-2"
            onClick={() => {
              void navigator.clipboard?.writeText(status.pc_code ?? "").then(() => setCopied(true));
            }}
          >
            {copied ? t("activate.copied") : t("activate.copy")}
          </Button>
          <p className="mt-2 text-xs text-muted">
            {t(admin ? "activate.sendCodeOwner" : "activate.sendCode")}
          </p>
        </div>
      )}
      <Field
        id="activate-licence"
        label={t(admin ? "activate.adminLicence" : "activate.licence")}
        error={formState.errors.licence?.message}
      >
        <textarea
          id="activate-licence"
          rows={4}
          spellCheck={false}
          className={`${inputCls} font-mono text-xs`}
          {...register("licence")}
        />
      </Field>
      <label className="mt-2 block text-sm" htmlFor="activate-file">
        {t(admin ? "activate.orAdminFile" : "activate.orFile")}
        <input
          id="activate-file"
          type="file"
          accept={admin ? ".tfadmin,.txt" : ".tflicence,.txt"}
          className="mt-1 block text-sm"
          onChange={(e) => void readFile(e.target.files?.[0])}
        />
      </label>
      {needsPassword && (
        <>
          <Field
            id="activate-password"
            label={t("activate.password")}
            error={formState.errors.password?.message}
          >
            <input
              id="activate-password"
              type="password"
              autoComplete="new-password"
              className={inputCls}
              {...register("password")}
            />
          </Field>
          <Field id="activate-repeat" label={t("activate.repeat")} error={formState.errors.repeat?.message}>
            <input
              id="activate-repeat"
              type="password"
              autoComplete="new-password"
              className={inputCls}
              {...register("repeat")}
            />
          </Field>
        </>
      )}
      {serverError && (
        <p role="alert" className="mt-4 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger-text">
          {serverError}
        </p>
      )}
      <Button type="submit" variant="primary" className="mt-6 w-full" disabled={formState.isSubmitting}>
        {t(admin ? "activate.submitAdmin" : "activate.submit")}
      </Button>
    </form>
  );
}

export function AuthGate({ children }: { children: ReactNode }) {
  const team = useQuery({
    queryKey: ["team-status"],
    queryFn: () => call(() => api.GET("/api/v1/team/status")),
    staleTime: 60_000,
    // T4: while a licence is on its way from the Admin's hub, look again every minute.
    refetchInterval: (q) => (q.state.data?.hub?.join?.status === "WAITING" ? 60_000 : false),
  });
  const locked = team.data !== undefined && !team.data.licensed;
  const me = useMe({ enabled: !locked && !team.isPending });
  const qc = useQueryClient();
  const refresh = () => {
    void qc.invalidateQueries();
  };
  if (team.data && locked) {
    return (
      <Frame>
        {team.data.edition === "team" ? (
          <Activation status={team.data} onDone={refresh} />
        ) : (
          <div data-testid="not-admin-pc">
            <Activation status={team.data} onDone={refresh} admin />
          </div>
        )}
      </Frame>
    );
  }
  if (team.isPending) {
    return (
      <main className="grid min-h-screen place-items-center bg-bg" aria-busy="true">
        <Lottie name="studio-orb" className="size-24" />
        <span className="sr-only">{t("states.loading")}</span>
      </main>
    );
  }
  if (me.isPending) {
    return (
      <main className="grid min-h-screen place-items-center bg-bg" aria-busy="true">
        <Lottie name="studio-orb" className="size-24" />
        <span className="sr-only">{t("states.loading")}</span>
      </main>
    );
  }
  if (me.isError) {
    return (
      <Frame>
        <p role="alert" className="text-sm text-danger-text">
          {t("banners.offline")}
        </p>
        <Button className="mt-4" onClick={() => void me.refetch()}>
          {t("states.retry")}
        </Button>
      </Frame>
    );
  }
  if (me.data === null) {
    return (
      <Frame>
        <LoginForm onDone={refresh} />
      </Frame>
    );
  }
  if (me.data.mfa_enabled && !me.data.mfa_passed) {
    return (
      <Frame>
        <MfaForm onDone={refresh} />
      </Frame>
    );
  }
  return <>{children}</>;
}
