import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useToast } from "../components/Toasts";
import { Badge, Button, Card } from "../components/ui";
import { t } from "../i18n";
import { api, call, ProblemError } from "../lib/api/client";
import type { components } from "../lib/api/schema";
import { useFold } from "../components/Fold";

type Issued = components["schemas"]["AdminIssuedOut"];

const inputCls = "mt-1 w-full rounded-lg border border-line bg-bg px-3 py-2";
const DAYS = [30, 90, 180, 365, 730] as const;

const schema = z.object({
  display_name: z.string().trim().min(1, t("adminLicences.nameRequired")).max(120),
  email: z.string().trim().email(t("adminLicences.emailInvalid")),
  brand_name: z.string().trim().max(60),
  pc_code: z
    .string()
    .trim()
    .refine((v) => /^[A-Za-z2-7]{20}$/.test(v.replace(/[\s-]/g, "")), t("adminLicences.codeInvalid")),
  days: z.coerce.number().int().min(1).max(3650),
});
type Form = z.input<typeof schema>;
type Values = z.output<typeof schema>;

function problem(e: unknown): string {
  return e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : t("states.errorTitle");
}

function day(iso: string): string {
  return new Date(iso).toLocaleDateString();
}

function download(out: Issued) {
  const url = URL.createObjectURL(new Blob([out.token + "\n"], { type: "text/plain" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = out.file_name;
  a.click();
  URL.revokeObjectURL(url);
}

/**
 * Settings › Admin licences (Phase 15T T2c, owner decision D-18): the owner makes an Admin licence
 * for a new, separate Admin PC (C3). Only the owner's PC makes them; a C3 sees why it cannot.
 */
export function AdminLicencesCard() {
  const qc = useQueryClient();
  const toast = useToast();
  const query = useQuery({
    queryKey: ["admin-licences"],
    queryFn: () => call(() => api.GET("/api/v1/admin-licences")),
  });
  const [issued, setIssued] = useState<Issued | null>(null);
  const [fresh, setFresh] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Form, unknown, Values>({
    resolver: zodResolver(schema),
    defaultValues: { display_name: "", email: "", brand_name: "", pc_code: "", days: 365 },
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["admin-licences"] });
  const submit = form.handleSubmit(async (v) => {
    setError(null);
    try {
      const out = await call(() =>
        api.POST("/api/v1/admin-licences", {
          body: { ...v, brand_name: v.brand_name || null },
        }),
      );
      setIssued(out);
      setFresh(true);
      form.reset();
      refresh();
    } catch (e) {
      setError(problem(e));
    }
  });
  const showKey = async (id: string) => {
    setError(null);
    try {
      const out = await call(() =>
        api.POST("/api/v1/admin-licences/{licence_id}/key", { params: { path: { licence_id: id } } }),
      );
      setIssued(out);
      setFresh(false);
    } catch (e) {
      setError(problem(e));
    }
  };
  const revoke = async (id: string) => {
    try {
      await call(() =>
        api.POST("/api/v1/admin-licences/{licence_id}/revoke", { params: { path: { licence_id: id } } }),
      );
      toast(t("adminLicences.revoked"));
      refresh();
    } catch (e) {
      setError(problem(e));
    }
  };
  const data = query.data;
  const fold = useFold(data?.items ?? []);
  const err = form.formState.errors;
  return (
    <Card title={t("adminLicences.title")}>
      <div className="space-y-4" data-testid="admin-licences-card">
        {query.isError && <p role="alert">{problem(query.error)}</p>}
        {data?.this_pc && (
          <div className="rounded-lg border border-line p-3 text-sm" data-testid="admin-licence-this-pc">
            <p>
              {t("adminLicences.thisPc", {
                email: data.this_pc.email,
                date: day(data.this_pc.expires_at),
              })}
            </p>
            <p className="mt-1 text-xs text-muted">
              {t("adminLicences.ownerKey", { key: data.this_pc.owner_key })}
            </p>
          </div>
        )}
        {data && !data.owner_pc && (
          <p className="text-sm text-muted" data-testid="admin-licences-not-owner">
            {t("adminLicences.notOwner")}
          </p>
        )}
        {data?.owner_pc && (
          <>
            <p className="text-muted">{t("adminLicences.intro")}</p>
            {data.items.length === 0 ? (
              <p className="text-sm text-muted">{t("adminLicences.none")}</p>
            ) : (
              <>
                <ul className="divide-y divide-line text-sm" aria-label={t("adminLicences.list")}>
                  {fold.shown.map((l) => (
                    <li
                      key={l.id}
                      className="flex flex-wrap items-center gap-2 py-1.5"
                      data-testid="admin-licence-row"
                    >
                      <span className="min-w-48 flex-1">
                        <span className="font-medium">{l.display_name}</span>{" "}
                        <span className="text-muted">{l.email}</span>
                        <span className="block font-mono text-xs text-muted">{l.pc_code}</span>
                        {l.brand_name && <span className="block text-xs text-muted">{l.brand_name}</span>}
                      </span>
                      <Badge tone={l.status === "ACTIVE" ? "ok" : "neutral"}>
                        {t(`adminLicences.status.${l.status as "ACTIVE" | "EXPIRED" | "REVOKED"}`)}
                      </Badge>
                      <span className="text-xs text-muted">
                        {t("adminLicences.until", { date: day(l.expires_at) })}
                      </span>
                      <Button onClick={() => void showKey(l.id)}>{t("adminLicences.show")}</Button>
                      {l.status === "ACTIVE" && (
                        <Button onClick={() => void revoke(l.id)}>{t("adminLicences.revoke")}</Button>
                      )}
                    </li>
                  ))}
                </ul>
                {fold.toggle}
              </>
            )}
            {issued ? (
              <div className="space-y-2 rounded-lg border border-line p-3" data-testid="admin-licence-issued">
                <p className="font-medium">
                  {t(fresh ? "adminLicences.made" : "adminLicences.savedKey", {
                    email: issued.licence.email,
                    code: issued.licence.pc_code,
                  })}
                </p>
                <label className="block text-sm" htmlFor="admin-licence-text">
                  {t("adminLicences.text")}
                  <textarea
                    id="admin-licence-text"
                    readOnly
                    rows={4}
                    value={issued.token}
                    className={`${inputCls} font-mono text-xs`}
                  />
                </label>
                <div className="flex flex-wrap gap-2">
                  <Button
                    onClick={() => {
                      void navigator.clipboard
                        ?.writeText(issued.token)
                        .then(() => toast(t("adminLicences.copied")));
                    }}
                  >
                    {t("adminLicences.copy")}
                  </Button>
                  <Button onClick={() => download(issued)}>
                    {t("adminLicences.download", { file: issued.file_name })}
                  </Button>
                </div>
                <p className="text-xs text-muted">{t("adminLicences.howToSend")}</p>
                <Button onClick={() => setIssued(null)}>{t("adminLicences.another")}</Button>
              </div>
            ) : (
              <form
                onSubmit={(e) => void submit(e)}
                noValidate
                className="grid gap-3 rounded-lg border border-line p-3 md:grid-cols-2"
              >
                <label className="block text-sm">
                  {t("adminLicences.name")}
                  <input className={inputCls} {...form.register("display_name")} />
                  {err.display_name && <span className="text-danger-text">{err.display_name.message}</span>}
                </label>
                <label className="block text-sm">
                  {t("adminLicences.email")}
                  <input className={inputCls} type="email" autoComplete="off" {...form.register("email")} />
                  {err.email && <span className="text-danger-text">{err.email.message}</span>}
                </label>
                <label className="block text-sm">
                  {t("adminLicences.code")}
                  <input
                    className={`${inputCls} font-mono`}
                    placeholder="ABCDE-FGHIJ-KLMNO-PQRST"
                    {...form.register("pc_code")}
                  />
                  {err.pc_code && <span className="text-danger-text">{err.pc_code.message}</span>}
                </label>
                <label className="block text-sm">
                  {t("adminLicences.ends")}
                  <select className={inputCls} {...form.register("days")}>
                    {DAYS.map((d) => (
                      <option key={d} value={d}>
                        {t("adminLicences.days", { n: d })}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-sm md:col-span-2">
                  {t("adminLicences.brand")}
                  <input className={inputCls} {...form.register("brand_name")} />
                  <span className="text-xs text-muted">{t("adminLicences.brandHelp")}</span>
                </label>
                <div className="md:col-span-2">
                  <Button type="submit" variant="primary" disabled={form.formState.isSubmitting}>
                    {t("adminLicences.make")}
                  </Button>
                </div>
              </form>
            )}
          </>
        )}
        {error && (
          <p role="alert" className="text-sm text-danger-text">
            {error}
          </p>
        )}
      </div>
    </Card>
  );
}
