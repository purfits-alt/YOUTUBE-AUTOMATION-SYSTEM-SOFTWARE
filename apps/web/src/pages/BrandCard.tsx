import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { BrandLogo, brandLabel, useBrand } from "../components/Brand";
import { useToast } from "../components/Toasts";
import { Button, Card } from "../components/ui";
import { t } from "../i18n";
import { api, call, ProblemError } from "../lib/api/client";

const inputCls = "mt-1 w-full rounded-lg border border-line bg-bg px-3 py-2";
const MAX_LOGO = 48 * 1024;

function problem(e: unknown): string {
  return e instanceof ProblemError ? (e.problem.detail ?? e.problem.title) : t("states.errorTitle");
}

function asBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",").pop() ?? "");
    reader.onerror = () => reject(reader.error ?? new Error("read"));
    reader.readAsDataURL(file);
  });
}

/** Settings › Name and logo (owner decision D-18 a): shown instead of "TubeForge". */
export function BrandCard() {
  const qc = useQueryClient();
  const toast = useToast();
  const brand = useBrand();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setName(brand?.name ?? ""), [brand?.name]);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["brand"] });
  const save = async () => {
    setError(null);
    try {
      await call(() => api.PUT("/api/v1/brand", { body: { name: name.trim() || null } }));
      toast(t("brand.saved"));
      refresh();
    } catch (e) {
      setError(problem(e));
    }
  };
  const upload = async (file: File | undefined) => {
    setError(null);
    if (!file) return;
    if (file.size > MAX_LOGO) {
      setError(t("brand.tooBig"));
      return;
    }
    try {
      const data_base64 = await asBase64(file);
      await call(() => api.PUT("/api/v1/brand/logo", { body: { data_base64 } }));
      toast(t("brand.saved"));
      refresh();
    } catch (e) {
      setError(problem(e));
    }
  };
  const removeLogo = async () => {
    try {
      await call(() => api.DELETE("/api/v1/brand/logo"));
      refresh();
    } catch (e) {
      setError(problem(e));
    }
  };
  if (brand && !brand.editable) return null;
  return (
    <Card title={t("brand.title")}>
      <div className="space-y-3" data-testid="brand-card">
        <p className="text-muted">{t("brand.intro")}</p>
        <label className="block text-sm" htmlFor="brand-name">
          {t("brand.name")}
          <input
            id="brand-name"
            className={inputCls}
            maxLength={60}
            placeholder="TubeForge"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <span className="text-xs text-muted">{t("brand.default")}</span>
        </label>
        <Button onClick={() => void save()}>{t("brand.save")}</Button>
        <label className="block text-sm" htmlFor="brand-logo">
          {t("brand.logo")}
          <input
            id="brand-logo"
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="mt-1 block text-sm"
            disabled={!brand?.name}
            onChange={(e) => void upload(e.target.files?.[0])}
          />
          {!brand?.name && <span className="text-xs text-muted">{t("brand.nameFirst")}</span>}
        </label>
        <div className="flex items-center gap-3 rounded-lg border border-line p-3">
          <span className="text-xs text-muted">{t("brand.preview")}</span>
          <BrandLogo className="size-10" />
          <span className="font-bold">{brandLabel(brand?.name)}</span>
          {brand?.has_logo && (
            <Button className="ms-auto" onClick={() => void removeLogo()}>
              {t("brand.remove")}
            </Button>
          )}
        </div>
        {error && (
          <p role="alert" className="text-sm text-danger-text">
            {error}
          </p>
        )}
      </div>
    </Card>
  );
}
