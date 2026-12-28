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
import { PersonPortal } from "./ClientPortal";

type User = components["schemas"]["TeamMemberOut"];
type Role = components["schemas"]["TeamMemberIn"]["role"];
type Channel = components["schemas"]["TeamChannelOut"];

const inputCls = "mt-1 w-full rounded-lg border border-line bg-bg px-3 py-2";
const ROLES: Role[] = ["EDITOR", "AUTHOR", "SUBSCRIBER"];

const addSchema = z.object({
  display_name: z.string().trim().min(1, t("users.nameRequired")).max(120),
  email: z.string().trim().email(t("users.emailInvalid")),
  role: z.enum(["EDITOR", "AUTHOR", "SUBSCRIBER"]),
  password: z.string().min(12, t("users.passwordShort")).max(200),
});
type AddForm = z.infer<typeof addSchema>;

function problem(e: unknown): string {
  return e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : t("states.errorTitle");
}

function ChannelPicks({
  channels,
  chosen,
  onChange,
  idPrefix,
}: {
  channels: Channel[];
  chosen: string[];
  onChange: (ids: string[]) => void;
  idPrefix: string;
}) {
  if (channels.length === 0) return <p className="text-sm text-muted">{t("users.noChannelsYet")}</p>;
  return (
    <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
      {channels.map((c) => (
        <label key={c.id} className="flex items-center gap-1.5 text-sm" htmlFor={`${idPrefix}-${c.id}`}>
          <input
            id={`${idPrefix}-${c.id}`}
            type="checkbox"
            checked={chosen.includes(c.id)}
            onChange={() =>
              onChange(chosen.includes(c.id) ? chosen.filter((x) => x !== c.id) : [...chosen, c.id])
            }
          />
          {c.name}
        </label>
      ))}
    </div>
  );
}

function AddUser({ channels, onDone }: { channels: Channel[]; onDone: () => void }) {
  const toast = useToast();
  const [picked, setPicked] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<AddForm>({
    resolver: zodResolver(addSchema),
    defaultValues: { display_name: "", email: "", role: "AUTHOR", password: "" },
  });
  const submit = form.handleSubmit(async (v) => {
    setError(null);
    try {
      await call(() => api.POST("/api/v1/users", { body: { ...v, channel_ids: picked } }));
      toast(t("users.added", { name: v.display_name }));
      form.reset();
      setPicked([]);
      onDone();
    } catch (e) {
      setError(problem(e));
    }
  });
  const err = form.formState.errors;
  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-3 rounded-lg border border-line p-3" noValidate>
      <p className="font-medium">{t("users.addTitle")}</p>
      <div className="grid gap-3 md:grid-cols-2">
        <label className="block text-sm">
          {t("users.name")}
          <input className={inputCls} {...form.register("display_name")} />
          {err.display_name && <span className="text-danger-text">{err.display_name.message}</span>}
        </label>
        <label className="block text-sm">
          {t("users.email")}
          <input className={inputCls} type="email" autoComplete="off" {...form.register("email")} />
          {err.email && <span className="text-danger-text">{err.email.message}</span>}
        </label>
        <label className="block text-sm">
          {t("users.role")}
          <select className={inputCls} {...form.register("role")}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {t(`users.roles.${r}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-sm">
          {t("users.firstPassword")}
          <input
            className={inputCls}
            type="password"
            autoComplete="new-password"
            {...form.register("password")}
          />
          {err.password && <span className="text-danger-text">{err.password.message}</span>}
        </label>
      </div>
      <p className="text-xs text-muted">{t(`users.roleHelp.${form.watch("role")}`)}</p>
      <fieldset>
        <legend className="text-sm">{t("users.channels")}</legend>
        <ChannelPicks channels={channels} chosen={picked} onChange={setPicked} idPrefix="add-ch" />
      </fieldset>
      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}
      <Button variant="primary" type="submit" disabled={form.formState.isSubmitting}>
        {t("users.add")}
      </Button>
      <p className="text-xs text-muted">{t("users.addHint")}</p>
    </form>
  );
}

function EditUser({
  user,
  channels,
  onClose,
}: {
  user: User;
  channels: Channel[];
  onClose: (changed: boolean) => void;
}) {
  const toast = useToast();
  const [role, setRole] = useState<Role>(user.role as Role);
  const [picked, setPicked] = useState<string[]>(user.channels.map((c) => c.id));
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    try {
      await call(() =>
        api.PATCH("/api/v1/users/{user_id}", {
          params: { path: { user_id: user.id } },
          body: { role, channel_ids: picked },
        }),
      );
      toast(t("users.saved", { name: user.display_name }));
      onClose(true);
    } catch (e) {
      setError(problem(e));
    }
  };
  return (
    <Dialog
      open
      title={t("users.editTitle", { name: user.display_name })}
      onClose={() => onClose(false)}
      testId="user-edit"
    >
      <div className="space-y-3">
        <label className="block text-sm">
          {t("users.role")}
          <select className={inputCls} value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {t(`users.roles.${r}`)}
              </option>
            ))}
          </select>
        </label>
        <p className="text-xs text-muted">{t(`users.roleHelp.${role}`)}</p>
        <fieldset>
          <legend className="text-sm">{t("users.channels")}</legend>
          <ChannelPicks channels={channels} chosen={picked} onChange={setPicked} idPrefix="edit-ch" />
        </fieldset>
        {error && (
          <p role="alert" className="text-sm text-danger-text">
            {error}
          </p>
        )}
        <div className="flex gap-2">
          <Button variant="primary" onClick={() => void save()}>
            {t("users.save")}
          </Button>
          <Button onClick={() => onClose(false)}>{t("users.cancel")}</Button>
        </div>
      </div>
    </Dialog>
  );
}

type Issued = components["schemas"]["IssuedOut"];
const DAYS = [0, 30, 90, 365] as const;

/** A count from the PC's report (T5 adds a nested per-channel map, so values are typed loosely). */
function count(v: unknown): number {
  return typeof v === "number" ? v : 0;
}

function day(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleDateString() : t("licences.noEnd");
}

/** PC licences for one person (Phase 15T step T2): one person, one PC; the newest replaces the rest. */
function Licences({ user, onClose }: { user: User; onClose: (changed: boolean) => void }) {
  const toast = useToast();
  const [code, setCode] = useState("");
  const [days, setDays] = useState<(typeof DAYS)[number]>(0);
  const [error, setError] = useState<string | null>(null);
  const [issued, setIssued] = useState<Issued | null>(null);
  const [fresh, setFresh] = useState(true);
  const [changed, setChanged] = useState(false);
  const [list, setList] = useState(user.licences ?? []);
  const fold = useFold(list);
  const make = async () => {
    setError(null);
    if (!/^[A-Za-z2-7]{20}$/.test(code.replace(/[\s-]/g, ""))) {
      setError(t("licences.codeInvalid"));
      return;
    }
    try {
      const out = await call(() =>
        api.POST("/api/v1/users/{user_id}/licences", {
          params: { path: { user_id: user.id } },
          body: { pc_code: code, days: days || null },
        }),
      );
      setIssued(out);
      setFresh(true);
      setList([out.licence, ...list.map((l) => (l.status === "ACTIVE" ? { ...l, status: "REVOKED" } : l))]);
      setChanged(true);
    } catch (e) {
      setError(problem(e));
    }
  };
  const revoke = async (id: string) => {
    try {
      const out = await call(() =>
        api.POST("/api/v1/licences/{licence_id}/revoke", { params: { path: { licence_id: id } } }),
      );
      setList(list.map((l) => (l.id === id ? out : l)));
      setChanged(true);
      toast(t("licences.revoked"));
    } catch (e) {
      setError(problem(e));
    }
  };
  const showKey = async (id: string) => {
    setError(null);
    try {
      const out = await call(() =>
        api.POST("/api/v1/licences/{licence_id}/key", { params: { path: { licence_id: id } } }),
      );
      setIssued(out);
      setFresh(false);
    } catch (e) {
      setError(problem(e));
    }
  };
  const sendMail = async (id: string) => {
    setError(null);
    try {
      const out = await call(() =>
        api.POST("/api/v1/licences/{licence_id}/send", { params: { path: { licence_id: id } } }),
      );
      if (out.ok) toast(out.message);
      else setError(out.message);
    } catch (e) {
      setError(problem(e));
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
  return (
    <Dialog
      open
      title={t("licences.title", { name: user.display_name })}
      onClose={() => onClose(changed)}
      testId="user-licences"
    >
      <div className="space-y-3">
        <p className="text-sm text-muted">{t("licences.intro")}</p>
        {list.length > 0 && (
          <>
            <ul className="divide-y divide-line text-sm" aria-label={t("licences.list")}>
              {fold.shown.map((l) => (
                <li key={l.id} className="flex flex-wrap items-center gap-2 py-1.5" data-testid="licence-row">
                  <span className="font-mono">{l.pc_code}</span>
                  <Badge tone={l.status === "ACTIVE" ? "ok" : "neutral"}>
                    {t(`licences.status.${l.status}`)}
                  </Badge>
                  <span className="text-xs text-muted">
                    {t("licences.until", { date: day(l.expires_at) })}
                  </span>
                  <span className="text-xs text-muted" data-testid="licence-seen">
                    {l.last_seen_at
                      ? t("licences.seen", {
                          when: new Date(l.last_seen_at).toLocaleString(),
                          version: l.last_version ?? "?",
                          channels: count(l.last_report?.channels),
                          projects: count(l.last_report?.projects),
                          uploads: count(l.last_report?.uploads_7d),
                        })
                      : t("licences.neverSeen")}
                  </span>
                  <span className="ms-auto flex gap-2">
                    {l.saved && <Button onClick={() => void showKey(l.id)}>{t("licences.show")}</Button>}
                    {l.status === "ACTIVE" && (
                      <Button onClick={() => void revoke(l.id)}>{t("licences.revoke")}</Button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
            {fold.toggle}
          </>
        )}
        {issued ? (
          <div className="space-y-2 rounded-lg border border-line p-3" data-testid="licence-issued">
            <p className="font-medium">
              {t(fresh ? "licences.made" : "licences.savedKey", { code: issued.licence.pc_code })}
            </p>
            <label className="block text-sm" htmlFor="licence-text">
              {t("licences.text")}
              <textarea
                id="licence-text"
                readOnly
                rows={4}
                value={issued.token}
                className={`${inputCls} font-mono text-xs`}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() => {
                  void navigator.clipboard?.writeText(issued.token).then(() => toast(t("licences.copied")));
                }}
              >
                {t("licences.copy")}
              </Button>
              <Button onClick={() => download(issued)}>
                {t("licences.download", { file: issued.file_name })}
              </Button>
              <Button onClick={() => void sendMail(issued.licence.id)}>{t("licences.sendEmail")}</Button>
            </div>
            <p className="text-xs text-muted">{t("licences.howToSend")}</p>
            <Button onClick={() => setIssued(null)}>{t("licences.another")}</Button>
          </div>
        ) : (
          <div className="space-y-2">
            <label className="block text-sm" htmlFor="licence-code">
              {t("licences.code")}
              <input
                id="licence-code"
                className={`${inputCls} font-mono`}
                placeholder="ABCDE-FGHIJ-KLMNO-PQRST"
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </label>
            <label className="block text-sm" htmlFor="licence-days">
              {t("licences.ends")}
              <select
                id="licence-days"
                className={inputCls}
                value={days}
                onChange={(e) => setDays(Number(e.target.value) as (typeof DAYS)[number])}
              >
                {DAYS.map((d) => (
                  <option key={d} value={d}>
                    {d ? t("licences.days", { n: d }) : t("licences.noEnd")}
                  </option>
                ))}
              </select>
            </label>
            <Button variant="primary" onClick={() => void make()}>
              {t("licences.make")}
            </Button>
          </div>
        )}
        {error && (
          <p role="alert" className="text-sm text-danger-text">
            {error}
          </p>
        )}
        <Button onClick={() => onClose(changed)}>{t("licences.close")}</Button>
      </div>
    </Dialog>
  );
}

/** Settings › Users and roles (Phase 15T step T1, ADR-0055): the Admin's team on this PC. */
export function UsersCard() {
  const qc = useQueryClient();
  const toast = useToast();
  const users = useQuery({ queryKey: ["users"], queryFn: () => call(() => api.GET("/api/v1/users")) });
  const [editing, setEditing] = useState<User | null>(null);
  const [removing, setRemoving] = useState<User | null>(null);
  const [licensing, setLicensing] = useState<User | null>(null);
  const [portal, setPortal] = useState<User | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["users"] });
  const remove = async (u: User) => {
    try {
      await call(() => api.POST("/api/v1/users/{user_id}/remove", { params: { path: { user_id: u.id } } }));
      toast(t("users.removed", { name: u.display_name }));
      setRemoving(null);
      refresh();
    } catch (e) {
      toast(problem(e), "danger");
    }
  };
  const data = users.data;
  const userFold = useFold(data?.items ?? []);
  return (
    <Card title={t("users.title")}>
      <div className="space-y-4" data-testid="users-card">
        <p className="text-muted">{t("users.intro")}</p>
        {data?.admin_key && (
          <p className="text-sm text-muted" data-testid="admin-key">
            {t("licences.adminKey", { key: data.admin_key })}
          </p>
        )}
        {users.isError && <p role="alert">{problem(users.error)}</p>}
        {data && (
          <>
            <ul className="divide-y divide-line" aria-label={t("users.title")}>
              {userFold.shown.map((u) => (
                <li
                  key={u.id}
                  className="flex flex-wrap items-center gap-2 py-2"
                  data-testid={`user-${u.email}`}
                >
                  <span className="min-w-48 flex-1">
                    <span className="font-medium">{u.display_name}</span>{" "}
                    <span className="text-sm text-muted">{u.email}</span>
                    <span className="block text-xs text-muted">
                      {u.admin
                        ? t("users.allChannels")
                        : u.channels.length
                          ? u.channels.map((c) => c.name).join(", ")
                          : t("users.noChannels")}
                    </span>
                  </span>
                  <Badge tone={u.admin ? "info" : "neutral"}>
                    {t(`users.roles.${u.role as Role | "OWNER"}`)}
                  </Badge>
                  {!u.two_step && <Badge tone="warn">{t("users.noTwoStep")}</Badge>}
                  {!u.admin && (
                    <>
                      <Button onClick={() => setEditing(u)}>{t("users.change")}</Button>
                      <Button onClick={() => setLicensing(u)}>{t("licences.open")}</Button>
                      <Button onClick={() => setPortal(u)}>{t("portal.open")}</Button>
                      <Button onClick={() => setRemoving(u)}>{t("users.remove")}</Button>
                    </>
                  )}
                </li>
              ))}
            </ul>
            {userFold.toggle}
          </>
        )}
        {data && <AddUser channels={data.channels} onDone={refresh} />}
        {editing && data && (
          <EditUser
            user={editing}
            channels={data.channels}
            onClose={(changed) => {
              setEditing(null);
              if (changed) refresh();
            }}
          />
        )}
        {licensing && (
          <Licences
            user={licensing}
            onClose={(changed) => {
              setLicensing(null);
              if (changed) refresh();
            }}
          />
        )}
        {portal && (
          <PersonPortal userId={portal.id} name={portal.display_name} onClose={() => setPortal(null)} />
        )}
        {removing && (
          <Dialog
            open
            title={t("users.removeTitle", { name: removing.display_name })}
            onClose={() => setRemoving(null)}
            testId="user-remove"
          >
            <p>{t("users.removeBody")}</p>
            <div className="mt-3 flex gap-2">
              <Button variant="danger" onClick={() => void remove(removing)}>
                {t("users.removeConfirm")}
              </Button>
              <Button onClick={() => setRemoving(null)}>{t("users.cancel")}</Button>
            </div>
          </Dialog>
        )}
      </div>
    </Card>
  );
}
