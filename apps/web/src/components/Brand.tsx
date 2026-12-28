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

export function BrandName() {
  const brand = useBrand();
  return <>{brand?.name || t("app.name")}</>;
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
