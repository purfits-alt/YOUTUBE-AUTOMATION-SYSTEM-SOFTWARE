import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useToast } from "../../components/Toasts";
import { Button, Card } from "../../components/ui";
import { t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import type { components } from "../../lib/api/schema";
import { inputCls, problemText } from "../channels/common";

type SoundId = components["schemas"]["MakeIn"]["sound"];
type Source = "OWN" | "YOUTUBE_AUDIO_LIBRARY" | "CC0";

/** Nature and ambience sounds (Phase 15S step S2): TubeForge-made, or your own licensed recordings. */
export function AmbienceSection() {
  const qc = useQueryClient();
  const toast = useToast();
  const [sound, setSound] = useState<SoundId>("FOREST");
  const [source, setSource] = useState<Source>("YOUTUBE_AUDIO_LIBRARY");
  const [title, setTitle] = useState("");
  const [attribution, setAttribution] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [confirm, setConfirm] = useState(false);
  const library = useQuery({
    queryKey: ["ambience"],
    queryFn: () => call(() => api.GET("/api/v1/ambience")),
  });
  const make = async () => {
    try {
      await call(() => api.POST("/api/v1/ambience/make", { body: { sound, seconds: 60 } }));
      toast(t("ambience.queued"));
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const upload = async (file: File) => {
    try {
      await call(() =>
        api.POST("/api/v1/ambience", {
          params: {
            query: {
              title: title.trim() || file.name.replace(/\.[^.]+$/, ""),
              source,
              confirm,
              sound,
              ...(attribution.trim() ? { attribution_text: attribution.trim() } : {}),
              ...(sourceUrl.trim() ? { source_url: sourceUrl.trim() } : {}),
            },
          },
          headers: { "Content-Type": file.type || "audio/mpeg" },
          body: file as unknown as string,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t("ambience.added"));
      setTitle("");
      setAttribution("");
      void qc.invalidateQueries({ queryKey: ["ambience"] });
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const sounds = library.data?.sounds ?? [];
  return (
    <Card title={t("ambience.title")}>
      <div className="space-y-3" data-testid="ambience">
        <p className="text-muted">{t("ambience.intro")}</p>
        <div className="flex flex-wrap items-end gap-2">
          <label className="block">
            <span className="font-medium">{t("ambience.sound")}</span>
            <select
              className={`${inputCls} mt-1`}
              value={sound}
              onChange={(e) => setSound(e.target.value as SoundId)}
            >
              {sounds.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
          <Button onClick={() => void make()}>{t("ambience.make")}</Button>
        </div>
        <ul className="divide-y divide-line" aria-label={t("ambience.items")}>
          {(library.data?.items ?? []).map((x) => (
            <li key={x.id} className="flex flex-wrap items-center gap-2 py-2" data-testid={`sound-${x.id}`}>
              <span className="min-w-40 flex-1">
                <span className="font-medium">{x.title}</span>
                <span className="block text-xs text-muted">
                  {x.licence}
                  {x.attribution ? ` · ${t("music.credit", { text: x.attribution })}` : ""}
                </span>
              </span>
              <audio
                controls
                loop
                src={x.audio_url}
                className="h-8"
                aria-label={t("music.play", { title: x.title })}
              />
            </li>
          ))}
        </ul>
        {library.data && library.data.items.length === 0 && (
          <p className="text-muted">{t("ambience.empty")}</p>
        )}
        <fieldset className="space-y-2 rounded-lg border border-line p-3">
          <legend className="px-1 font-medium">{t("ambience.addTitle")}</legend>
          <label className="block">
            <span>{t("music.source")}</span>
            <select
              className={`${inputCls} mt-1`}
              value={source}
              onChange={(e) => setSource(e.target.value as Source)}
            >
              {(["YOUTUBE_AUDIO_LIBRARY", "OWN", "CC0"] as const).map((s) => (
                <option key={s} value={s}>
                  {t(`ambience.sources.${s}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span>{t("ambience.soundTitle")}</span>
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
            <span>{t(`ambience.confirm.${source}`)}</span>
          </label>
          <label className="block">
            <span className="text-accent underline">{t("ambience.pickFile")}</span>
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
        </fieldset>
      </div>
    </Card>
  );
}
