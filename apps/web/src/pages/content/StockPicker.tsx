import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useToast } from "../../components/Toasts";
import { Button } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, type StockItemOut, type StockProvidersOut } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";

type Provider = StockProvidersOut["free"][number];
type Kind = "photo" | "video";
type MediaTemplate = "ken_burns_photo" | "owner_cam_frame" | "screen_recording_frame" | "map_highlight";

/** Free stock (Pexels / Pixabay) for one scene (Phase 8 step D4, ADR-0035): you search with your own
 * free key, pick ONE item, accept its licence, and TubeForge downloads only that file. */
export function StockPicker({
  projectId,
  sceneId,
  templateId,
  suggestions,
  onDone,
}: {
  projectId: string;
  sceneId: string;
  templateId: string;
  suggestions: string[];
  onDone: () => void;
}) {
  const toast = useToast();
  const providers = useQuery({
    queryKey: ["stock-providers"],
    queryFn: () => call(() => api.GET("/api/v1/stock/providers")),
  });
  const ready = (providers.data?.free ?? []).filter((p) => p.enabled && p.has_key);
  const [name, setName] = useState<Provider["name"] | null>(null);
  const provider = ready.find((p) => p.name === name) ?? ready[0];
  const [kind, setKind] = useState<Kind>("photo");
  const [text, setText] = useState(suggestions[0] ?? "");
  const [asked, setAsked] = useState<{ q: string; page: number } | null>(null);
  const [picked, setPicked] = useState<StockItemOut | null>(null);
  const [caption, setCaption] = useState("");
  const [confirm, setConfirm] = useState(false);
  const results = useQuery({
    queryKey: ["stock-search", provider?.name, kind, asked?.q, asked?.page],
    enabled: Boolean(provider && asked),
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/stock/search", {
          params: {
            query: {
              provider: provider?.name ?? "pexels",
              kind,
              q: asked?.q ?? "",
              page: asked?.page ?? 1,
            },
          },
        }),
      ),
    staleTime: 60 * 60 * 1000,
  });
  const send = async () => {
    if (!picked || !provider) return;
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/scenes/{scene_id}/stock", {
          params: { path: { project_id: projectId, scene_id: sceneId } },
          body: {
            provider: provider.name,
            kind,
            item_id: picked.id,
            template_id: templateId as MediaTemplate,
            caption,
            confirm,
          },
        }),
      );
      toast(t("stockPicker.queued"));
      onDone();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };

  if (providers.isPending) return <p className="text-sm text-muted">{t("states.loading")}</p>;
  if (!provider) {
    return (
      <div data-testid="stock-off">
        <StockConnect />
      </div>
    );
  }
  const terms = provider.terms;
  return (
    <fieldset className="space-y-2" data-testid="stock-picker">
      <legend className="font-medium">{t("stockPicker.title")}</legend>
      <div className="flex flex-wrap gap-2">
        {ready.length > 1 && (
          <label className="block">
            <span className="sr-only">{t("stockPicker.provider")}</span>
            <select
              className={inputCls}
              value={provider.name}
              aria-label={t("stockPicker.provider")}
              onChange={(e) => {
                setName(e.target.value as Provider["name"]);
                setPicked(null);
              }}
            >
              {ready.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
        )}
        <select
          className={inputCls}
          value={kind}
          aria-label={t("stockPicker.kind")}
          onChange={(e) => {
            setKind(e.target.value as Kind);
            setPicked(null);
          }}
        >
          <option value="photo">{t("stockPicker.photo")}</option>
          <option value="video">{t("stockPicker.video")}</option>
        </select>
      </div>
      <div className="flex gap-2">
        <input
          className={inputCls}
          value={text}
          maxLength={100}
          aria-label={t("stockPicker.search")}
          placeholder={t("stockPicker.search")}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              if (text.trim().length >= 2) setAsked({ q: text.trim(), page: 1 });
            }
          }}
        />
        <Button disabled={text.trim().length < 2} onClick={() => setAsked({ q: text.trim(), page: 1 })}>
          {t("stockPicker.go")}
        </Button>
      </div>
      {suggestions.length > 0 && (
        <p className="text-xs text-muted">
          {t("stockPicker.ideas")}{" "}
          {suggestions.map((s) => (
            <button
              key={s}
              type="button"
              className="mr-2 text-accent tf-btn-3d tf-btn-soft rounded-md px-2 py-0.5"
              onClick={() => {
                setText(s);
                setAsked({ q: s, page: 1 });
              }}
            >
              {s}
            </button>
          ))}
        </p>
      )}
      {results.isFetching && <p className="text-sm text-muted">{t("states.loading")}</p>}
      {results.isError && <p className="text-sm text-danger-text">{problemText(results.error)}</p>}
      {results.data && (
        <>
          {results.data.items.length === 0 ? (
            <p className="text-sm text-muted">{t("stockPicker.none")}</p>
          ) : (
            <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3" aria-label={t("stockPicker.results")}>
              {results.data.items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-pressed={picked?.id === item.id}
                    className={`tf-btn-3d tf-btn-soft block w-full overflow-hidden rounded-lg border text-left ${
                      picked?.id === item.id ? "border-accent ring-2 ring-accent" : "border-line"
                    }`}
                    onClick={() => {
                      setPicked(item);
                      setConfirm(false);
                    }}
                  >
                    {item.preview_url ? (
                      <img
                        src={item.preview_url}
                        alt={item.description || item.credit}
                        className="aspect-video w-full object-cover"
                        loading="lazy"
                      />
                    ) : (
                      <span className="flex aspect-video items-center justify-center text-xs text-muted">
                        {item.credit}
                      </span>
                    )}
                    <span className="block truncate px-1 text-xs">
                      {item.duration_s ? `${Math.round(item.duration_s)} s · ` : ""}
                      {item.credit}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted">
            <a href={results.data.credit_url} target="_blank" rel="noopener noreferrer" className="underline">
              {results.data.credit_line}
            </a>
            {results.data.cached && ` · ${t("stockPicker.cached")}`}
          </p>
          {results.data.items.length > 0 && (
            <div className="flex gap-2">
              <Button
                disabled={results.data.page <= 1}
                onClick={() => setAsked({ q: results.data.query, page: results.data.page - 1 })}
              >
                {t("stockPicker.prev")}
              </Button>
              <Button
                disabled={results.data.page * 24 >= results.data.total || results.data.page >= 20}
                onClick={() => setAsked({ q: results.data.query, page: results.data.page + 1 })}
              >
                {t("stockPicker.next")}
              </Button>
            </div>
          )}
        </>
      )}
      {picked && (
        <div className="space-y-2 rounded-lg border border-line p-3 text-sm" data-testid="stock-licence">
          <p>
            <span className="font-medium">{picked.credit}</span> ·{" "}
            <a
              href={picked.page_url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-accent underline"
            >
              {t("stockPicker.viewOn", { site: provider.label })}
            </a>
          </p>
          <p>
            <a href={terms.licence_url} target="_blank" rel="noopener noreferrer" className="underline">
              {terms.licence_name}
            </a>
            : {terms.summary}
          </p>
          <p className="font-medium">{t("stockPicker.notAllowed")}</p>
          <ul className="list-disc ps-5 text-muted">
            {terms.not_allowed.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
          <label className="block">
            <span>{t("visualsPage.caption")}</span>
            <input
              className={`${inputCls} mt-1`}
              value={caption}
              maxLength={80}
              onChange={(e) => setCaption(e.target.value)}
            />
          </label>
          <label className="flex items-start gap-2">
            <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
            <span>{t("stockPicker.confirm", { licence: terms.licence_name })}</span>
          </label>
          <Button variant="primary" disabled={!confirm} onClick={() => void send()}>
            {t("stockPicker.use")}
          </Button>
        </div>
      )}
    </fieldset>
  );
}

/** Connect a free stock site in one step: save your free key (if it needs one), switch it on and test
 * it (ADR-0036, ADR-0037). Lists only the sites not connected yet. */
export function StockConnect({ onConnected }: { onConnected?: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const providers = useQuery({
    queryKey: ["stock-providers"],
    queryFn: () => call(() => api.GET("/api/v1/stock/providers")),
  });
  const open = (providers.data?.free ?? []).filter((p) => !(p.enabled && (p.has_key || !p.needs_key)));
  const [name, setName] = useState<Provider["name"] | null>(null);
  const chosen = open.find((p) => p.name === name) ?? open[0];
  const [secret, setSecret] = useState("");
  const [result, setResult] = useState<{ working: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (!chosen) return null;
  const send = async () => {
    setBusy(true);
    try {
      const out = await call(() =>
        api.POST("/api/v1/stock/{provider}/connect", {
          params: { path: { provider: chosen.name } },
          body: chosen.needs_key ? { secret: secret.trim() } : {},
        }),
      );
      setResult({ working: out.working, message: out.message });
      setSecret("");
      await qc.invalidateQueries({ queryKey: ["stock-providers"] });
      if (out.working) onConnected?.();
    } catch (e) {
      toast(problemText(e), "danger");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div
      className="space-y-2 rounded-lg border border-dashed border-line p-3 text-sm"
      data-testid="stock-connect"
    >
      <p>{t("stockPicker.off")}</p>
      <label className="block">
        <span>{t("stockPicker.provider")}</span>
        <select
          className={`${inputCls} mt-1`}
          value={chosen.name}
          onChange={(e) => {
            setName(e.target.value as Provider["name"]);
            setResult(null);
          }}
        >
          {open.map((p) => (
            <option key={p.name} value={p.name}>
              {p.label} · {t(p.kinds.includes("video") ? "stockPicker.hasVideos" : "stockPicker.photosOnly")}{" "}
              · {t(p.needs_key ? "stockPicker.freeKey" : "stockPicker.noKey")}
            </option>
          ))}
        </select>
      </label>
      <p className="text-xs text-muted">{chosen.terms.summary}</p>
      {chosen.name === "pexels" && <p className="text-xs text-warn-text">{t("stockPicker.pexelsPaused")}</p>}
      {chosen.needs_key ? (
        <>
          <a
            href={chosen.key_url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-accent underline"
          >
            {t("stockPicker.getKey")}
          </a>
          <label className="block">
            <span>{t("stockPicker.key")}</span>
            <input
              className={`${inputCls} mt-1`}
              type="password"
              autoComplete="off"
              value={secret}
              maxLength={400}
              onChange={(e) => setSecret(e.target.value)}
            />
          </label>
          <Button variant="primary" disabled={busy || secret.trim().length < 8} onClick={() => void send()}>
            {t("stockPicker.connect")}
          </Button>
        </>
      ) : (
        <Button variant="primary" disabled={busy} onClick={() => void send()}>
          {t("stockPicker.switchOn")}
        </Button>
      )}
      {result && (
        <p role="status" className={result.working ? "text-ok-text" : "text-danger-text"}>
          {result.message}
        </p>
      )}
    </div>
  );
}

/** Top of Visual Studio: stock first (videos, then high-quality photos) for every drawn scene. */
export function StockFirst({
  projectId,
  editable,
  onQueued,
  hasPictures = true,
}: {
  projectId: string;
  editable: boolean;
  onQueued: () => void;
  /** False before the storyboard's pictures exist: connecting works, filling waits for them. */
  hasPictures?: boolean;
}) {
  const toast = useToast();
  const providers = useQuery({
    queryKey: ["stock-providers"],
    queryFn: () => call(() => api.GET("/api/v1/stock/providers")),
  });
  if (!providers.data) return null;
  const ready = providers.data.free.filter((p) => p.enabled && p.has_key);
  if (ready.length === 0) return <StockConnect />;
  const fill = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/stock-fill", {
          params: { path: { project_id: projectId } },
        }),
      );
      toast(t("stockPicker.fillQueued"));
      onQueued();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <div
      className="flex flex-wrap items-center gap-2 rounded-lg border border-line p-3 text-sm"
      data-testid="stock-first"
    >
      <span className="flex-1">
        {t("stockPicker.firstOn", { providers: ready.map((p) => p.label).join(", ") })}
        {!hasPictures && <span className="block text-xs text-muted">{t("stockPicker.afterPictures")}</span>}
      </span>
      {editable && hasPictures && <Button onClick={() => void fill()}>{t("stockPicker.fill")}</Button>}
      {
        <div className="w-full">
          <p className="mb-1 font-medium">{t("stockPicker.more")}</p>
          <StockConnect />
        </div>
      }
    </div>
  );
}
