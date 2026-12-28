import { useQuery } from "@tanstack/react-query";
import { t } from "../i18n";
import { api, call } from "../lib/api/client";
import { LogoMark } from "./icons";

/** This PC's own name and logo, shown instead of "TubeForge" (owner decision D-18 a). */
export function useBrand() {
  const brand = useQuery({
    queryKey: ["brand"],
    queryFn: () => call(() => api.GET("/api/v1/brand")),
    staleTime: 300_000,
    retry: false,
  });
  return brand.data;
}

/**
 * The name shown for the app: the PC's brand followed by "TubeForge" (owner, 2026-12-28:
 * "SEMRS TubeForge"). A brand that already says TubeForge is shown as it is.
 */
export function brandLabel(name: string | null | undefined): string {
  const app = t("app.name");
  const own = (name ?? "").trim();
  if (!own) return app;
  return own.toLowerCase().includes(app.toLowerCase()) ? own : `${own} ${app}`;
}

export function BrandName() {
  const brand = useBrand();
  return <>{brandLabel(brand?.name)}</>;
}

export function BrandLogo({ className = "size-8" }: { className?: string }) {
  const brand = useBrand();
  if (brand?.has_logo) {
    return (
      <img
        src={`/api/v1/brand/logo?t=${encodeURIComponent(brand.name ?? "")}`}
        alt=""
        className={`${className} rounded-lg object-contain`}
        data-testid="brand-logo"
      />
    );
  }
  return <LogoMark className={className} />;
}
