import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type CSSProperties } from "react";
import { useToast } from "../../components/Toasts";
import { Button } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, idempotencyKey, type StockItemOut } from "../../lib/api/client";
import type { components } from "../../lib/api/schema";
import { StockConnect } from "../content/StockPicker";
import { inputCls, problemText } from "./common";

type ChannelArtOut = components["schemas"]["ChannelArtOut"];
type Layout = "centre" | "band" | "left";
type Align = "left" | "centre" | "right";
type Size = "title" | "subtitle" | "small";
type Box = { text: string; size: Size };

/** What each device shows of the 2560 × 1440 banner (YouTube's banner guidance). */
export const DEVICES = {
  tv: { x: 0, y: 0, w: 2560, h: 1440 },
  desktop: { x: 0, y: 508, w: 2560, h: 423 },
  tablet: { x: 352, y: 508, w: 1855, h: 423 },
  phone: { x: 507, y: 508, w: 1546, h: 423 },
} as const;
export type Device = keyof typeof DEVICES;
const SAFE = { x: 507, y: 508, w: 1546, h: 423 };
const FONT: Record<Size, string> = { title: "11cqh", subtitle: "4.6cqh", small: "3.2cqh" };
const pc = (n: number) => `${String(Math.round(n * 10000) / 100)}%`;

/** A live preview of a banner as one device shows it. ``texts`` are drawn over ``image`` the way the
 * worker will draw them (approximately; the final file is drawn exactly and checked for contrast). */
export function DevicePreview({
  image,
  device,
  texts = [],
  layout = "centre",
  align = "centre",
  shade = "#1B1F3B",
  label,
}: {
  image: string;
  device: Device;
  texts?: Box[];
  layout?: Layout;
  align?: Align;
  shade?: string;
  label: string;
}) {
  const v = DEVICES[device];
  const side = layout === "left" ? "left" : align;
  const canvas: CSSProperties = {
    position: "absolute",
    width: pc(2560 / v.w),
    height: pc(1440 / v.h),
    left: pc(-v.x / v.w),
    top: pc(-v.y / v.h),
    containerType: "size",
  };
  const veil = (top: number, height: number): CSSProperties => ({
    position: "absolute",
    left: 0,
    right: 0,
    top: pc(top / 1440),
    height: pc(height / 1440),
    background: shade,
    opacity: 0.72,
  });
  return (
    <figure className="space-y-1" data-testid={`preview-${device}`}>
      <div
        className="relative w-full overflow-hidden rounded-lg border border-line bg-black"
        style={{ aspectRatio: `${String(v.w)} / ${String(v.h)}` }}
        role="img"
        aria-label={label}
      >
        <div style={canvas}>
          {image && <img src={image} alt="" className="absolute inset-0 h-full w-full object-cover" />}
          {texts.length > 0 && (
            <>
              <div style={layout === "band" ? veil(468, 503) : veil(0, 1440)} />
              <div
                className="absolute flex flex-col justify-center gap-[1.4cqh] font-bold text-white"
                style={{
                  left: pc(SAFE.x / 2560),
                  top: pc(SAFE.y / 1440),
                  width: pc(SAFE.w / 2560),
                  height: pc(SAFE.h / 1440),
                  padding: "0 1.4cqw",
                  textAlign: side === "centre" ? "center" : side,
                }}
              >
                {texts
                  .filter((b) => b.text.trim())
                  .map((b, i) => (
                    <span
                      key={i}
                      className="block truncate leading-none"
                      style={{ fontSize: FONT[b.size], fontWeight: b.size === "title" ? 900 : 600 }}
                    >
                      {b.text}
                    </span>
                  ))}
              </div>
            </>
          )}
        </div>
      </div>
      <figcaption className="text-xs text-muted">{label}</figcaption>
    </figure>
  );
}

/** Preview tabs for phone, tablet, PC and TV. */
export function DeviceTabs(props: Omit<Parameters<typeof DevicePreview>[0], "device" | "label">) {
  const [device, setDevice] = useState<Device>("phone");
  const names: Device[] = ["phone", "tablet", "desktop", "tv"];
  return (
    <div className="space-y-2" data-testid="device-tabs">
      <div role="tablist" aria-label={t("bannerDesigner.devices")} className="flex flex-wrap gap-2">
        {names.map((d) => (
          <button
            key={d}
            type="button"
            role="tab"
            aria-selected={device === d}
            className={`tf-btn-3d rounded-lg border px-3 py-1 text-sm ${
              device === d ? "border-accent bg-accent text-white" : "border-line bg-surface"
            }`}
            onClick={() => setDevice(d)}
          >
            {t(`bannerDesigner.device.${d}`)}
          </button>
        ))}
      </div>
      <DevicePreview {...props} device={device} label={t(`bannerDesigner.shows.${device}`)} />
    </div>
  );
}

/** Branding Studio › Design your own banner (owner request 2026-12-19): a free photo from the same
 * sites as the images module, 1–3 text boxes, a layout, and previews for phone, tablet, PC and TV. */
export function BannerDesigner({ channelId, data }: { channelId: string; data: ChannelArtOut }) {
  const toast = useToast();
  const qc = useQueryClient();
  const id = useId();
  const providers = useQuery({
    queryKey: ["stock-providers"],
    queryFn: () => call(() => api.GET("/api/v1/stock/providers")),
  });
  const ready = (providers.data?.free ?? []).filter(
    (p) => p.enabled && (p.has_key || !p.needs_key) && p.kinds.includes("photo"),
  );
  const [name, setName] = useState<string | null>(null);
  const provider = ready.find((p) => p.name === name) ?? ready[0];
  const [text, setText] = useState(data.channel_name);
  const [asked, setAsked] = useState<string | null>(null);
  const [picked, setPicked] = useState<StockItemOut | null>(null);
  const [boxes, setBoxes] = useState<Box[]>([
    { text: data.channel_name, size: "title" },
    { text: data.blueprint?.default_tagline ?? "", size: "subtitle" },
    { text: "", size: "small" },
  ]);
  const [layout, setLayout] = useState<Layout>("centre");
  const [align, setAlign] = useState<Align>("centre");
  const [confirm, setConfirm] = useState(false);
  const results = useQuery({
    queryKey: ["stock-search", provider?.name, "photo", asked, 1],
    enabled: Boolean(provider && asked),
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/stock/search", {
          params: { query: { provider: provider?.name ?? "pexels", kind: "photo", q: asked ?? "", page: 1 } },
        }),
      ),
    staleTime: 60 * 60 * 1000,
  });
  const texts = boxes.filter((b) => b.text.trim());
  const make = async () => {
    if (!picked || !provider) return;
    try {
      await call(() =>
        api.POST("/api/v1/channels/{channel_id}/channel-art/design", {
          params: { path: { channel_id: channelId } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { provider: picked.provider, item_id: picked.id, layout, align, texts, confirm },
        }),
      );
      toast(t("bannerDesigner.queued"));
      void qc.invalidateQueries({ queryKey: ["channel-art", channelId] });
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const shade = data.blueprint?.palette[0] ?? "#1B1F3B";
  return (
    <section className="space-y-3 rounded-xl border border-line p-3" data-testid="banner-designer">
      <h3 className="text-sm font-semibold">{t("bannerDesigner.title")}</h3>
      <p className="text-xs text-muted">{t("bannerDesigner.intro")}</p>
      {providers.isPending ? (
        <p className="text-sm text-muted">{t("states.loading")}</p>
      ) : !provider ? (
        <StockConnect onConnected={() => void providers.refetch()} />
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            {ready.length > 1 && (
              <select
                className={inputCls}
                value={provider.name}
                aria-label={t("stockPicker.provider")}
                onChange={(e) => {
                  setName(e.target.value);
                  setPicked(null);
                }}
              >
                {ready.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.label}
                  </option>
                ))}
              </select>
            )}
            <input
              className={`${inputCls} min-w-0 flex-1`}
              value={text}
              maxLength={100}
              aria-label={t("bannerDesigner.search")}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && text.trim().length >= 2) {
                  e.preventDefault();
                  setAsked(text.trim());
                }
              }}
            />
            <Button disabled={text.trim().length < 2} onClick={() => setAsked(text.trim())}>
              {t("stockPicker.go")}
            </Button>
          </div>
          {results.isFetching && <p className="text-sm text-muted">{t("states.loading")}</p>}
          {results.isError && <p className="text-sm text-danger-text">{problemText(results.error)}</p>}
          {results.data && results.data.items.length === 0 && (
            <p className="text-sm text-muted">{t("stockPicker.none")}</p>
          )}
          {results.data && results.data.items.length > 0 && (
            <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label={t("stockPicker.results")}>
              {results.data.items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-pressed={picked?.id === item.id}
                    className={`tf-btn-3d block w-full overflow-hidden rounded-lg border text-left ${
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
                      <span className="flex aspect-video items-center justify-center p-1 text-xs text-muted">
                        {item.description || item.credit}
                      </span>
                    )}
                    <span className="block truncate px-1 text-xs">{item.credit}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">{t("bannerDesigner.texts")}</legend>
        {boxes.map((b, i) => (
          <div key={i} className="flex flex-wrap gap-2">
            <input
              id={`${id}-text-${String(i)}`}
              className={`${inputCls} min-w-0 flex-1`}
              value={b.text}
              maxLength={90}
              aria-label={t("bannerDesigner.textN", { n: i + 1 })}
              placeholder={t(`bannerDesigner.placeholder.${b.size}`)}
              onChange={(e) => setBoxes(boxes.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))}
            />
            <select
              className={inputCls}
              value={b.size}
              aria-label={t("bannerDesigner.sizeN", { n: i + 1 })}
              onChange={(e) =>
                setBoxes(boxes.map((x, j) => (j === i ? { ...x, size: e.target.value as Size } : x)))
              }
            >
              {(["title", "subtitle", "small"] as const).map((s) => (
                <option key={s} value={s}>
                  {t(`bannerDesigner.size.${s}`)}
                </option>
              ))}
            </select>
          </div>
        ))}
        <div className="flex flex-wrap gap-2">
          <select
            className={inputCls}
            value={layout}
            aria-label={t("bannerDesigner.layout")}
            onChange={(e) => setLayout(e.target.value as Layout)}
          >
            {(["centre", "band", "left"] as const).map((l) => (
              <option key={l} value={l}>
                {t(`bannerDesigner.layouts.${l}`)}
              </option>
            ))}
          </select>
          {layout !== "left" && (
            <select
              className={inputCls}
              value={align}
              aria-label={t("bannerDesigner.align")}
              onChange={(e) => setAlign(e.target.value as Align)}
            >
              {(["left", "centre", "right"] as const).map((a) => (
                <option key={a} value={a}>
                  {t(`bannerDesigner.aligns.${a}`)}
                </option>
              ))}
            </select>
          )}
        </div>
      </fieldset>

      <DeviceTabs
        image={picked?.preview_url ?? data.chosen_banner?.download_url ?? ""}
        texts={picked ? texts : []}
        layout={layout}
        align={align}
        shade={shade}
      />
      <p className="text-xs text-muted">{t("bannerDesigner.previewNote")}</p>

      {picked && (
        <div className="space-y-2">
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
            <span>{t("bannerDesigner.confirm", { credit: picked.credit })}</span>
          </label>
          <Button variant="primary" disabled={!confirm || texts.length === 0} onClick={() => void make()}>
            {t("bannerDesigner.make")}
          </Button>
        </div>
      )}
    </section>
  );
}

/** Edit in your free Canva account, then bring the finished file back (owner choice 2026-12-19:
 * TubeForge never signs in to Canva). */
export function CanvaBox({ channelId, data }: { channelId: string; data: ChannelArtOut }) {
  const toast = useToast();
  const qc = useQueryClient();
  const id = useId();
  const [role, setRole] = useState<"BANNER" | "LOGO">("BANNER");
  const [file, setFile] = useState<File | null>(null);
  const [confirm, setConfirm] = useState(false);
  const start = role === "BANNER" ? data.chosen_banner : data.chosen_logo;
  const send = async () => {
    if (!file) return;
    try {
      await call(() =>
        api.POST("/api/v1/channels/{channel_id}/channel-art/upload", {
          params: {
            path: { channel_id: channelId },
            query: { role, confirm_rights: confirm, made_with: "Canva" },
          },
          headers: { "Idempotency-Key": idempotencyKey(), "Content-Type": file.type || "image/png" },
          body: file as unknown as string,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t("canva.uploaded"));
      setFile(null);
      void qc.invalidateQueries({ queryKey: ["channel-art", channelId] });
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <section className="space-y-3 rounded-xl border border-line p-3" data-testid="canva-box">
      <h3 className="text-sm font-semibold">{t("canva.title")}</h3>
      <ol className="list-decimal space-y-1 ps-5 text-sm">
        <li>
          {t("canva.s1")}{" "}
          {start ? (
            <a className="text-accent underline" href={start.download_url} download>
              {t("canva.download", { what: t(`canva.role.${role}`) })}
            </a>
          ) : (
            <span className="text-muted">{t("canva.nothing")}</span>
          )}
        </li>
        <li>
          {t("canva.s2")}{" "}
          <a
            className="text-accent underline"
            href="https://www.canva.com/"
            target="_blank"
            rel="noopener noreferrer"
          >
            {t("canva.open")}
          </a>
        </li>
        <li>{t("canva.s3", { size: role === "BANNER" ? "2560 × 1440" : "800 × 800" })}</li>
        <li>{t("canva.s4")}</li>
      </ol>
      <div className="flex flex-wrap items-center gap-2">
        <select
          className={inputCls}
          value={role}
          aria-label={t("canva.what")}
          onChange={(e) => setRole(e.target.value as "BANNER" | "LOGO")}
        >
          <option value="BANNER">{t("canva.role.BANNER")}</option>
          <option value="LOGO">{t("canva.role.LOGO")}</option>
        </select>
        <label htmlFor={`${id}-file`} className="sr-only">
          {t("canva.file")}
        </label>
        <input
          id={`${id}-file`}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
        <span>{t("canva.confirm")}</span>
      </label>
      <Button variant="primary" disabled={!file || !confirm} onClick={() => void send()}>
        {t("canva.upload")}
      </Button>
    </section>
  );
}
