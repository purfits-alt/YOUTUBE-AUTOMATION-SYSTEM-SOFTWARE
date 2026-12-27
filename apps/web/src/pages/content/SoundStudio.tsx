import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import type { components } from "../../lib/api/schema";
import { inputCls, problemText } from "../channels/common";

type Style = components["schemas"]["SoundStyle"];
type Mood = Style["mood"];
type SoundId = components["schemas"]["MakeIn"]["sound"];
interface Layer {
  asset_id: string;
  volume_db: number;
  scene_ids: string[] | null;
}

/** The channel's sound style (Phase 15S step S4): TubeForge's suggestion, or the owner's own. */
export function SoundStyleCard({ channelId }: { channelId: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const style = useQuery({
    queryKey: ["sound-style", channelId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/channels/{channel_id}/sound-style", {
          params: { path: { channel_id: channelId } },
        }),
      ),
  });
  const music = useQuery({ queryKey: ["music"], queryFn: () => call(() => api.GET("/api/v1/music")) });
  const sounds = useQuery({
    queryKey: ["ambience"],
    queryFn: () => call(() => api.GET("/api/v1/ambience")),
  });
  const [draft, setDraft] = useState<Style | null>(null);
  useEffect(() => {
    if (style.data) setDraft(style.data.style ?? style.data.suggested);
  }, [style.data]);
  const save = async (next: Style | null) => {
    try {
      await call(() =>
        api.PUT("/api/v1/channels/{channel_id}/sound-style", {
          params: { path: { channel_id: channelId } },
          body: { style: next },
        }),
      );
      toast(t(next ? "soundStyle.saved" : "soundStyle.off"));
      void qc.invalidateQueries({ queryKey: ["sound-style", channelId] });
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  if (!style.data || !draft) return null;
  const on = style.data.style != null;
  const toggle = (id: SoundId) => {
    const has = draft.ambience?.includes(id);
    const list = has ? (draft.ambience ?? []).filter((x) => x !== id) : [...(draft.ambience ?? []), id];
    setDraft({ ...draft, ambience: list.slice(0, 3) });
  };
  return (
    <Card title={t("soundStyle.title")}>
      <div className="space-y-3" data-testid="sound-style">
        <p className="text-muted">{t("soundStyle.intro")}</p>
        <p>
          {on ? (
            <Badge tone="ok">{t("soundStyle.on")}</Badge>
          ) : (
            <Badge tone="neutral">{t("soundStyle.notSet")}</Badge>
          )}{" "}
          <span className="text-sm text-muted">
            {t("soundStyle.suggested", {
              mood:
                music.data?.moods.find((m) => m.id === style.data.suggested.mood)?.label ??
                style.data.suggested.mood,
            })}
          </span>
        </p>
        <label className="block">
          <span className="font-medium">{t("soundStyle.mood")}</span>
          <select
            className={`${inputCls} mt-1`}
            value={draft.mood}
            onChange={(e) => setDraft({ ...draft, mood: e.target.value as Mood })}
          >
            {(music.data?.moods ?? []).map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <fieldset>
          <legend className="font-medium">{t("soundStyle.ambience")}</legend>
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
            {(sounds.data?.sounds ?? []).map((s) => (
              <label key={s.id} className="flex items-center gap-1.5 text-sm">
                <input
                  type="checkbox"
                  checked={draft.ambience?.includes(s.id as SoundId) ?? false}
                  disabled={!draft.ambience?.includes(s.id as SoundId) && (draft.ambience?.length ?? 0) >= 3}
                  onChange={() => toggle(s.id as SoundId)}
                />
                {s.label}
              </label>
            ))}
          </div>
        </fieldset>
        <label className="flex items-start gap-2">
          <input
            type="checkbox"
            checked={draft.scene_sounds ?? true}
            onChange={(e) => setDraft({ ...draft, scene_sounds: e.target.checked })}
          />
          <span>{t("soundStyle.sceneSounds")}</span>
        </label>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => void save(draft)}>
            {t("soundStyle.save")}
          </Button>
          <Button onClick={() => setDraft(style.data.suggested)}>{t("soundStyle.useSuggestion")}</Button>
          {on && <Button onClick={() => void save(null)}>{t("soundStyle.turnOff")}</Button>}
        </div>
      </div>
    </Card>
  );
}

/** The sound studio of one video (Phase 15S step S5): its ambience layers, per video or per scene. */
export function SoundStudio({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const chosen = useQuery({
    queryKey: ["project-ambience", projectId],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects/{project_id}/ambience", { params: { path: { project_id: projectId } } }),
      ),
  });
  const library = useQuery({
    queryKey: ["ambience"],
    queryFn: () => call(() => api.GET("/api/v1/ambience")),
  });
  const [layers, setLayers] = useState<Layer[]>([]);
  const [dirty, setDirty] = useState(false);
  const [pick, setPick] = useState("");
  const [where, setWhere] = useState<string[]>([]); // [] = the whole video
  useEffect(() => {
    if (chosen.data && !dirty)
      setLayers(
        chosen.data.layers.map((l) => ({
          asset_id: l.sound.id,
          volume_db: l.volume_db,
          scene_ids: l.scene_ids ?? null,
        })),
      );
  }, [chosen.data, dirty]);
  const items = library.data?.items ?? [];
  const scenes = chosen.data?.scenes ?? [];
  const title = (assetId: string) =>
    items.find((x) => x.id === assetId)?.title ??
    chosen.data?.layers.find((l) => l.sound.id === assetId)?.sound.title ??
    "";
  const url = (assetId: string) =>
    items.find((x) => x.id === assetId)?.audio_url ??
    chosen.data?.layers.find((l) => l.sound.id === assetId)?.sound.audio_url;
  const change = (next: Layer[]) => {
    setLayers(next);
    setDirty(true);
  };
  const add = (assetId: string, sceneIds: string[] | null) => {
    if (!assetId || layers.length >= 8) return;
    change([...layers, { asset_id: assetId, volume_db: sceneIds ? -6 : -9, scene_ids: sceneIds }]);
  };
  const addSuggested = async (sound: string, sceneId: string) => {
    const have = items.find((x) => x.sound === sound);
    if (have) {
      add(have.id, [sceneId]);
      return;
    }
    try {
      await call(() => api.POST("/api/v1/ambience/make", { body: { sound: sound as SoundId, seconds: 60 } }));
      toast(t("soundStudio.making"));
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const save = async () => {
    try {
      const out = await call(() =>
        api.PUT("/api/v1/projects/{project_id}/ambience", {
          params: { path: { project_id: projectId } },
          body: { layers },
        }),
      );
      toast(
        out.cut_version != null
          ? t("soundStudio.savedCut", { version: String(out.cut_version) })
          : t("soundStudio.saved"),
      );
      setDirty(false);
      void qc.invalidateQueries({ queryKey: ["project-ambience", projectId] });
      void qc.invalidateQueries({ queryKey: ["timeline", projectId] });
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const label = (l: Layer) =>
    l.scene_ids == null
      ? t("soundStudio.wholeVideo")
      : t("soundStudio.scenes", {
          list: l.scene_ids
            .map((id) => scenes.find((s) => s.id === id)?.position)
            .filter((x) => x != null)
            .join(", "),
        });
  const auto = chosen.data?.layers.some((l) => l.auto) && !dirty;
  return (
    <Card title={t("soundStudio.title")}>
      <div className="space-y-3" data-testid="sound-studio">
        <p className="text-muted">{t("soundStudio.intro")}</p>
        {auto && <Badge tone="info">{t("soundStudio.auto")}</Badge>}
        {layers.length === 0 ? (
          <p className="text-muted">{t("soundStudio.none")}</p>
        ) : (
          <ul className="divide-y divide-line" aria-label={t("soundStudio.layers")}>
            {layers.map((l, i) => (
              <li
                key={`${l.asset_id}-${String(i)}`}
                className="flex flex-wrap items-center gap-2 py-2"
                data-testid={`layer-${String(i)}`}
              >
                <span className="min-w-40 flex-1">
                  <span className="font-medium">{title(l.asset_id)}</span>
                  <span className="block text-xs text-muted">{label(l)}</span>
                </span>
                <audio controls loop src={url(l.asset_id)} className="h-8" aria-label={title(l.asset_id)} />
                <label className="flex items-center gap-1 text-sm">
                  {t("soundStudio.volume")}
                  <input
                    type="range"
                    min={-30}
                    max={0}
                    step={1}
                    value={l.volume_db}
                    aria-label={t("soundStudio.volumeOf", { title: title(l.asset_id) })}
                    onChange={(e) =>
                      change(
                        layers.map((x, k) => (k === i ? { ...x, volume_db: Number(e.target.value) } : x)),
                      )
                    }
                  />
                  <span className="w-12 tabular-nums">{l.volume_db} dB</span>
                </label>
                <Button onClick={() => change(layers.filter((_, k) => k !== i))}>
                  {t("soundStudio.remove")}
                </Button>
              </li>
            ))}
          </ul>
        )}
        <fieldset className="space-y-2 rounded-lg border border-line p-3">
          <legend className="px-1 font-medium">{t("soundStudio.addTitle")}</legend>
          <label className="block">
            <span>{t("soundStudio.sound")}</span>
            <select className={`${inputCls} mt-1`} value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">{t("soundStudio.choose")}</option>
              {items.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.title}
                </option>
              ))}
            </select>
          </label>
          <fieldset>
            <legend className="text-sm">{t("soundStudio.where")}</legend>
            <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
              {scenes.map((s) => (
                <label key={s.id} className="flex items-center gap-1.5 text-sm">
                  <input
                    type="checkbox"
                    checked={where.includes(s.id)}
                    onChange={() =>
                      setWhere(where.includes(s.id) ? where.filter((x) => x !== s.id) : [...where, s.id])
                    }
                  />
                  {t("soundStudio.scene", { n: String(s.position) })}
                </label>
              ))}
            </div>
            <p className="text-xs text-muted">{t("soundStudio.whereHint")}</p>
          </fieldset>
          <Button
            disabled={!pick || layers.length >= 8}
            onClick={() => {
              add(pick, where.length ? where : null);
              setPick("");
              setWhere([]);
            }}
          >
            {t("soundStudio.add")}
          </Button>
        </fieldset>
        {scenes.some((s) => s.suggested.length > 0) && (
          <div>
            <p className="font-medium">{t("soundStudio.suggestions")}</p>
            <ul className="mt-1 space-y-1 text-sm">
              {scenes
                .filter((s) => s.suggested.length > 0)
                .map((s) => (
                  <li
                    key={s.id}
                    className="flex flex-wrap items-center gap-2"
                    data-testid={`suggest-${String(s.position)}`}
                  >
                    <span className="text-muted">{t("soundStudio.scene", { n: String(s.position) })}:</span>
                    {s.suggested.map((sound) => (
                      <Button key={sound} onClick={() => void addSuggested(sound, s.id)}>
                        {library.data?.sounds.find((x) => x.id === sound)?.label ?? sound}
                      </Button>
                    ))}
                  </li>
                ))}
            </ul>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" disabled={!dirty} onClick={() => void save()}>
            {t("soundStudio.save")}
          </Button>
          <span className="text-xs text-muted">{t("soundStudio.saveHint")}</span>
        </div>
      </div>
    </Card>
  );
}
