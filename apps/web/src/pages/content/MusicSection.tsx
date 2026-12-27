import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import type { components } from "../../lib/api/schema";
import { inputCls, problemText } from "../channels/common";

type Source = "OWN" | "YOUTUBE_AUDIO_LIBRARY" | "CC0";
type Mood = components["schemas"]["BedIn"]["mood"];

/** Voiceover Studio › Background music (Phase 8 step D, owner request): every track has a licence;
 * TubeForge can make an original bed; Phase 9 mixes the chosen track under the narration. */
export function MusicSection({ projectId }: { projectId: string }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [mood, setMood] = useState<Mood>("CALM_DOCUMENTARY");
  const [variation, setVariation] = useState(1);
  const [source, setSource] = useState<Source>("YOUTUBE_AUDIO_LIBRARY");
  const [title, setTitle] = useState("");
  const [attribution, setAttribution] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [confirm, setConfirm] = useState(false);
  const library = useQuery({ queryKey: ["music"], queryFn: () => call(() => api.GET("/api/v1/music")) });
  const chosen = useQuery({
    queryKey: ["project-music", projectId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects/{project_id}/music", { params: { path: { project_id: projectId } } }),
      ),
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["music"] });
    void qc.invalidateQueries({ queryKey: ["project-music", projectId] });
  };
  const choose = async (assetId: string | null) => {
    try {
      await call(() =>
        api.PUT("/api/v1/projects/{project_id}/music", {
          params: { path: { project_id: projectId } },
          body: { asset_id: assetId, volume_db: chosen.data?.volume_db ?? -18 },
        }),
      );
      toast(t(assetId ? "music.chosen" : "music.none"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const makeBed = async () => {
    try {
      await call(() => api.POST("/api/v1/music/beds", { body: { mood, seconds: 90, variation } }));
      toast(t("music.bedQueued"));
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const upload = async (file: File) => {
    try {
      await call(() =>
        api.POST("/api/v1/music", {
          params: {
            query: {
              title: title.trim() || file.name.replace(/\.[^.]+$/, ""),
              source,
              confirm,
              mood,
              ...(attribution.trim() ? { attribution_text: attribution.trim() } : {}),
              ...(sourceUrl.trim() ? { source_url: sourceUrl.trim() } : {}),
            },
          },
          headers: { "Content-Type": file.type || "audio/mpeg" },
          body: file as unknown as string,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t("music.added"));
      setTitle("");
      setAttribution("");
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const current = chosen.data?.track?.id ?? null;
  return (
    <Card title={t("music.title")}>
      <div className="space-y-3 text-sm" data-testid="music">
        <p className="text-muted">{t("music.intro")}</p>
        <p data-testid="music-chosen">
          {chosen.data?.track ? t("music.current", { title: chosen.data.track.title }) : t("music.noneYet")}
        </p>
        <div className="flex flex-wrap items-end gap-2">
          <label className="block">
            <span className="font-medium">{t("music.mood")}</span>
            <select
              className={`${inputCls} mt-1`}
              value={mood}
              onChange={(e) => setMood(e.target.value as Mood)}
            >
              {(library.data?.moods ?? []).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="font-medium">{t("music.variation")}</span>
            <select
              className={`${inputCls} mt-1`}
              value={variation}
              onChange={(e) => setVariation(Number(e.target.value))}
            >
              {[1, 2, 3].map((v) => (
                <option key={v} value={v}>
                  {t(`music.variations.${v}`)}
                </option>
              ))}
            </select>
          </label>
          <Button onClick={() => void makeBed()}>{t("music.makeBed")}</Button>
        </div>
        <ul className="divide-y divide-line" aria-label={t("music.tracks")}>
          {(library.data?.tracks ?? []).map((x) => (
            <li key={x.id} className="flex flex-wrap items-center gap-2 py-2" data-testid={`track-${x.id}`}>
              <span className="min-w-40 flex-1">
                <span className="font-medium">{x.title}</span>
                <span className="block text-xs text-muted">
                  {x.licence}
                  {x.attribution ? ` · ${t("music.credit", { text: x.attribution })}` : ""}
                </span>
              </span>
              {!x.commercial_use_allowed && <Badge tone="warn">{t("voicePage.commercial.NO")}</Badge>}
              <audio
                controls
                src={x.audio_url}
                className="h-8"
                aria-label={t("music.play", { title: x.title })}
              />
              {current === x.id ? (
                <Badge tone="ok">{t("voicePage.inUse")}</Badge>
              ) : (
                <Button onClick={() => void choose(x.id)}>{t("music.use")}</Button>
              )}
            </li>
          ))}
        </ul>
        {current && <Button onClick={() => void choose(null)}>{t("music.removeMusic")}</Button>}
        <fieldset className="space-y-2 rounded-lg border border-line p-3">
          <legend className="px-1 font-medium">{t("music.addTitle")}</legend>
          <label className="block">
            <span>{t("music.source")}</span>
            <select
              className={`${inputCls} mt-1`}
              value={source}
              onChange={(e) => setSource(e.target.value as Source)}
            >
              {(["YOUTUBE_AUDIO_LIBRARY", "OWN", "CC0"] as const).map((s) => (
                <option key={s} value={s}>
                  {t(`music.sources.${s}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span>{t("music.trackTitle")}</span>
            <input
              className={`${inputCls} mt-1`}
              value={title}
              maxLength={120}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          {source === "YOUTUBE_AUDIO_LIBRARY" && (
            <label className="block">
              <span>{t("music.attribution")}</span>
              <input
                className={`${inputCls} mt-1`}
                value={attribution}
                maxLength={300}
                onChange={(e) => setAttribution(e.target.value)}
              />
            </label>
          )}
          {source === "CC0" && (
            <label className="block">
              <span>{t("music.sourceUrl")}</span>
              <input
                className={`${inputCls} mt-1`}
                value={sourceUrl}
                maxLength={500}
                placeholder="https://"
                onChange={(e) => setSourceUrl(e.target.value)}
              />
            </label>
          )}
          <label className="flex items-start gap-2">
            <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
            <span>{t(`music.confirm.${source}`)}</span>
          </label>
          <label className="block">
            <span className="text-accent underline">{t("music.pickFile")}</span>
            <input
              type="file"
              accept="audio/wav,audio/mpeg,audio/ogg,.wav,.mp3,.ogg"
              className="sr-only"
              disabled={!confirm}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void upload(file);
                e.target.value = "";
              }}
            />
          </label>
          <p className="text-xs text-muted">{t("music.notAllowed")}</p>
        </fieldset>
      </div>
    </Card>
  );
}
