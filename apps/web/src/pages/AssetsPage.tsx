import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { ProblemDisplay } from "../components/ProblemDisplay";
import { StateCard } from "../components/StateCard";
import { useToast } from "../components/Toasts";
import { Badge, Card } from "../components/ui";
import { t } from "../i18n";
import { api, call } from "../lib/api/client";
import { problemText } from "./channels/common";
import { useSelectedChannel } from "../lib/channel";
import { asProblem, LoadingSkeleton, PageTitle } from "./PageView";
import { getPage } from "./registry";
import { GroupMenu } from "../components/GroupMenu";

function size(bytes: number): string {
  return bytes >= 1024 * 1024
    ? `${(bytes / 1024 / 1024).toFixed(1)} MB`
    : `${String(Math.ceil(bytes / 1024))} KB`;
}

/** Page 25 — Asset Library (Phase 8 step A): every file with its rights record; only files with
 * rights can be downloaded or used in a video. */
/** Licences you bought or were given need their proof (receipt, licence PDF or screenshot). */
const NEEDS_PROOF = new Set(["STOCK_PAID_LICENCE"]);

function ProofUpload({ assetId, onDone }: { assetId: string; onDone: () => void }) {
  const toast = useToast();
  const send = async (file: File) => {
    try {
      await call(() =>
        api.POST("/api/v1/assets/{asset_id}/licence-proof", {
          params: { path: { asset_id: assetId } },
          headers: { "Content-Type": file.type || "application/pdf" },
          body: file as unknown as string,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t("assetsPage.proofSaved"));
      onDone();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <label className="text-accent underline">
      {t("assetsPage.addProof")}
      <input
        type="file"
        accept="application/pdf,image/png,image/jpeg"
        className="sr-only"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) void send(file);
          e.target.value = "";
        }}
      />
    </label>
  );
}

export function AssetsPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { channelId } = useSelectedChannel();
  const assets = useQuery({
    queryKey: ["assets", channelId ?? "all"],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/assets", {
          params: { query: { limit: 100, ...(channelId ? { channel_id: channelId } : {}) } },
        }),
      ),
  });
  const items = assets.data?.items ?? [];
  return (
    <div className="space-y-4" data-testid="page-assets">
      <GroupMenu page={getPage("assets")} />
      <PageTitle page={getPage("assets")} />
      <p className="text-sm text-muted">{t("assetsPage.hint")}</p>
      {assets.isPending && <LoadingSkeleton />}
      {assets.isError && (
        <ProblemDisplay problem={asProblem(assets.error)} onRetry={() => void assets.refetch()} />
      )}
      {assets.data && items.length === 0 && (
        <StateCard
          message={t("pages.assets.empty")}
          actionLabel={t("assetsPage.emptyAction")}
          onAction={() => void navigate("/strategies")}
        />
      )}
      {items.length > 0 && (
        <Card>
          <ul className="divide-y divide-line" data-testid="state-success">
            {items.map((a) => (
              <li
                key={a.id}
                className="flex flex-wrap items-center gap-3 py-2 text-sm"
                data-testid={`asset-${a.id}`}
              >
                {a.download_url && a.mime_type.startsWith("image/") ? (
                  <img
                    src={a.download_url}
                    alt=""
                    className="size-14 rounded border border-line object-contain"
                  />
                ) : (
                  <span className="size-14 rounded border border-dashed border-line" aria-hidden="true" />
                )}
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">
                    {t(`assetsPage.kind.${a.kind}`, { kind: a.kind })} ·{" "}
                    {a.width && a.height ? `${String(a.width)}×${String(a.height)} · ` : ""}
                    {size(a.size_bytes)}
                  </span>
                  <span className="block text-xs text-muted">
                    {t(`assetsPage.origin.${a.origin}`, { origin: a.origin })} ·{" "}
                    {new Date(a.created_at).toLocaleString()}
                  </span>
                  <span className="block text-xs">{a.licence ?? t("assetsPage.noRights")}</span>
                  {a.credit && <span className="block text-xs text-muted">{a.credit}</span>}
                  {a.source_url && (
                    <a
                      className="block text-xs text-accent underline"
                      href={a.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {t("assetsPage.source")}
                    </a>
                  )}
                </span>
                {a.rights_basis ? (
                  <Badge tone={a.commercial_use_allowed ? "ok" : "warn"}>
                    {a.commercial_use_allowed ? t("assetsPage.commercialOk") : t("assetsPage.noCommercial")}
                  </Badge>
                ) : (
                  <Badge tone="danger">{t("assetsPage.noRights")}</Badge>
                )}
                {a.rights_basis &&
                  NEEDS_PROOF.has(a.rights_basis) &&
                  (a.has_proof ? (
                    <Badge tone="ok">{t("assetsPage.proofKept")}</Badge>
                  ) : (
                    <ProofUpload
                      assetId={a.id}
                      onDone={() => void qc.invalidateQueries({ queryKey: ["assets"] })}
                    />
                  ))}
                {a.download_url && (
                  <a className="text-accent underline" href={a.download_url} download>
                    {t("channelArt.download")}
                  </a>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
