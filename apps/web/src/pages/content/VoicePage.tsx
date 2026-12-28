import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { JobProgress } from "../../components/JobProgress";
import { StateCard } from "../../components/StateCard";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { hasKey, t } from "../../i18n";
import {
  api,
  call,
  idempotencyKey,
  type NarrationOut,
  type SceneNarrationOut,
  type VoiceOut,
} from "../../lib/api/client";
import { encodeWav, MIC_CONSTRAINTS, mono } from "../../lib/wav";
import { inputCls, problemText } from "../channels/common";
import { LoadingSkeleton, PageTitle } from "../PageView";
import { getPage } from "../registry";
import { OtherChannelNote, ProjectProblem, ProjectSwitcher, useRememberProject } from "./ProjectMissing";
import { StepGuide } from "./StepGuide";
import { AmbienceSection } from "./AmbienceSection";
import { MusicSection } from "./MusicSection";
import { SoundStudio, SoundStyleCard } from "./SoundStudio";
import { goToMyVoice, MyVoice, useVoiceProfiles, voiceNextStep } from "./MyVoice";
import { GroupMenu } from "../../components/GroupMenu";

type Command = "retry-voice" | "finish-narration" | "redo-voice";

const LICENCE_TONE = { OK: "ok", UNVERIFIED: "warn", NO: "danger" } as const;

function seconds(s: number | null | undefined): string {
  return s === null || s === undefined ? "—" : `${s.toFixed(1)} s`;
}

/** This video only: your cloned voice, or the channel's voice (owner request 2026-12-26). */
function VideoVoice({ data, onChanged }: { data: NarrationOut; onChanged: () => void }) {
  const toast = useToast();
  const profiles = useVoiceProfiles().data ?? [];
  const ready = profiles.find((p) => p.state === "READY");
  const profile = profiles[0];
  const choose = async (use: "CHANNEL" | "OWNER_CLONE") => {
    try {
      await call(() =>
        api.PUT("/api/v1/projects/{project_id}/voice", {
          params: { path: { project_id: data.project_id } },
          body: use === "OWNER_CLONE" && ready ? { use, voice_profile_id: ready.id } : { use: "CHANNEL" },
        }),
      );
      toast(t("voicePage.videoVoiceSaved"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <Card title={t("voicePage.videoVoice")}>
      <div className="space-y-2 text-sm" data-testid="video-voice">
        <p className="text-muted">{t("voicePage.videoVoiceIntro")}</p>
        <fieldset className="flex flex-wrap gap-4">
          <legend className="sr-only">{t("voicePage.videoVoice")}</legend>
          {(["CHANNEL", "OWNER_CLONE"] as const).map((u) => (
            <label key={u} className="flex items-center gap-2">
              <input
                type="radio"
                name="video-voice"
                checked={data.video_voice === u}
                disabled={!data.editable || (u === "OWNER_CLONE" && !ready)}
                onChange={() => void choose(u)}
              />
              {t(`voicePage.videoUses.${u}`)}
            </label>
          ))}
        </fieldset>
        {!ready && (
          <div className="rounded-lg bg-warn-soft p-3" data-testid="clone-next-step">
            <p className="font-medium text-warn-text">{t("voicePage.videoVoiceNotReady")}</p>
            <p>
              {t("voicePage.yourVoiceNow", {
                state: profile ? t(`myVoice.state.${profile.state}`) : t("voicePage.noProfile"),
              })}{" "}
              {voiceNextStep(profile)}
            </p>
            <Button className="mt-2" onClick={goToMyVoice}>
              {t("voicePage.goToMyVoice")}
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}

/** Voice settings for the project's channel: your own recordings, or a licensed TTS voice. */
function VoiceSettings({ data, onChanged }: { data: NarrationOut; onChanged: () => void }) {
  const toast = useToast();
  const v = data.voice;
  const mine = v.voices.filter((x) => x.language === v.language);
  const [source, setSource] = useState(v.source);
  const [voiceId, setVoiceId] = useState(v.voice_id ?? mine.find((x) => !x.blocked)?.id ?? "");
  const [rate, setRate] = useState(v.speaking_rate);
  const [style, setStyle] = useState(v.style);
  const ready = (useVoiceProfiles().data ?? []).find((p) => p.state === "READY");
  useEffect(() => {
    setSource(v.source);
    setVoiceId(v.voice_id ?? "");
    setRate(v.speaking_rate);
    setStyle(v.style);
  }, [v.source, v.voice_id, v.speaking_rate, v.style]);
  const tip = v.styles.find((x) => x.id === style)?.tip;
  const save = async () => {
    try {
      await call(() =>
        api.PUT("/api/v1/channels/{channel_id}/voice", {
          params: { path: { channel_id: v.channel_id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body:
            source === "OWNER_RECORDING"
              ? { source, speaking_rate: rate, style }
              : {
                  source,
                  voice_id: voiceId,
                  speaking_rate: rate,
                  style,
                  ...(source === "OWNER_CLONE" && ready ? { voice_profile_id: ready.id } : {}),
                },
        }),
      );
      toast(t("voicePage.saved"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const preview = async (voice: VoiceOut) => {
    try {
      await call(() =>
        api.POST("/api/v1/channels/{channel_id}/voice/preview", {
          params: { path: { channel_id: v.channel_id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { voice_id: voice.id, text: "" },
        }),
      );
      toast(t("voicePage.previewQueued", { voice: voice.label }));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const check = async (voice: VoiceOut, accepted: boolean) => {
    try {
      await call(() =>
        api.POST("/api/v1/voices/{voice_id}/listening-check", {
          params: { path: { voice_id: voice.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { accepted },
        }),
      );
      toast(t(accepted ? "voicePage.accepted" : "voicePage.rejected", { voice: voice.label }));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <Card title={t("voicePage.settings")}>
      <div className="space-y-3 text-sm" data-testid="voice-settings">
        {v.blocked && <p className="text-warn-text">{v.blocked}</p>}
        <fieldset className="flex flex-wrap gap-4">
          <legend className="sr-only">{t("voicePage.source")}</legend>
          {(["OWNER_RECORDING", "TTS", "OWNER_CLONE"] as const).map((s) => (
            <label key={s} className="flex items-center gap-2">
              <input
                type="radio"
                name="voice-source"
                checked={source === s}
                disabled={s === "OWNER_CLONE" && !ready}
                onChange={() => setSource(s)}
              />
              {t(`voicePage.sources.${s}`)}
              {s === "OWNER_CLONE" && !ready && (
                <span className="text-xs text-muted">{t("voicePage.cloneNotReady")}</span>
              )}
            </label>
          ))}
        </fieldset>
        <ul className="divide-y divide-line" aria-label={t("voicePage.voices")}>
          {mine.map((x) => (
            <li key={x.id} className="flex flex-wrap items-center gap-2 py-2" data-testid={`voice-${x.id}`}>
              <label className="flex min-w-48 flex-1 items-center gap-2">
                <input
                  type="radio"
                  name="tts-voice"
                  disabled={source === "OWNER_RECORDING" || Boolean(x.blocked)}
                  checked={voiceId === x.id}
                  onChange={() => setVoiceId(x.id)}
                />
                <span>
                  <span className="font-medium">{x.label}</span>
                  <span className="block text-xs text-muted">
                    <a className="underline" href={x.licence_url} target="_blank" rel="noreferrer">
                      {x.licence}
                    </a>
                    {!x.installed && ` · ${t("voicePage.notInstalled")}`}
                  </span>
                  {x.blocked && <span className="block text-xs text-warn-text">{x.blocked}</span>}
                </span>
              </label>
              <Badge tone={LICENCE_TONE[x.commercial_use]}>
                {t(`voicePage.commercial.${x.commercial_use}`)}
              </Badge>
              {x.preview_url && (
                <audio
                  controls
                  src={x.preview_url}
                  className="h-8"
                  aria-label={t("voicePage.sample", { voice: x.label })}
                />
              )}
              <Button onClick={() => void preview(x)}>{t("voicePage.listen")}</Button>
              {x.listening_check && !x.accepted && (
                <Button onClick={() => void check(x, true)}>{t("voicePage.accept")}</Button>
              )}
              {x.listening_check && x.accepted && (
                <Button onClick={() => void check(x, false)}>{t("voicePage.reject")}</Button>
              )}
            </li>
          ))}
        </ul>
        {source === "OWNER_CLONE" && <p className="text-xs text-muted">{t("voicePage.cloneBase")}</p>}
        <label className="block">
          <span className="font-medium">{t("voicePage.style")}</span>
          <select className={`${inputCls} mt-1`} value={style} onChange={(e) => setStyle(e.target.value)}>
            {v.styles.map((x) => (
              <option key={x.id} value={x.id}>
                {x.label}
              </option>
            ))}
          </select>
          {tip && (
            <span className="mt-1 block text-xs text-muted" data-testid="style-tip">
              {tip}
            </span>
          )}
        </label>
        <label className="flex items-center gap-3">
          <span>{t("voicePage.rate", { rate: rate.toFixed(2) })}</span>
          <input
            type="range"
            min={0.8}
            max={1.2}
            step={0.05}
            value={rate}
            onChange={(e) => setRate(Number(e.target.value))}
          />
        </label>
        <Button
          variant="primary"
          onClick={() => void save()}
          disabled={source !== "OWNER_RECORDING" && !voiceId}
        >
          {t("voicePage.saveVoice")}
        </Button>
      </div>
    </Card>
  );
}

/** Record one scene with the browser's microphone (noise suppression on), or pick a WAV file. */
function Recorder({ onTake }: { onTake: (wav: Blob) => Promise<void> }) {
  const toast = useToast();
  const [recording, setRecording] = useState(false);
  const recorder = useRef<MediaRecorder | null>(null);
  const supported =
    typeof window !== "undefined" && "MediaRecorder" in window && Boolean(navigator.mediaDevices);
  const start = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia(MIC_CONSTRAINTS);
      const chunks: Blob[] = [];
      const rec = new MediaRecorder(stream);
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = () => {
        for (const track of stream.getTracks()) track.stop();
        void (async () => {
          const ctx = new AudioContext();
          const decoded = await ctx.decodeAudioData(await new Blob(chunks).arrayBuffer());
          await ctx.close();
          await onTake(encodeWav(mono(decoded), decoded.sampleRate));
        })();
      };
      rec.start();
      recorder.current = rec;
      setRecording(true);
    } catch {
      toast(t("voicePage.micDenied"), "danger");
    }
  };
  const stop = () => {
    recorder.current?.stop();
    setRecording(false);
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      {supported &&
        (recording ? (
          <Button variant="primary" onClick={stop}>
            {t("voicePage.stop")}
          </Button>
        ) : (
          <Button onClick={() => void start()}>{t("voicePage.record")}</Button>
        ))}
      <label className="text-sm">
        <span className="text-accent underline">{t("voicePage.upload")}</span>
        <input
          type="file"
          accept="audio/wav,.wav"
          className="sr-only"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void onTake(file);
            e.target.value = "";
          }}
        />
      </label>
    </div>
  );
}

function SceneTakes({
  projectId,
  scene,
  editable,
  onChanged,
}: {
  projectId: string;
  scene: SceneNarrationOut;
  editable: boolean;
  onChanged: () => void;
}) {
  const toast = useToast();
  const upload = async (wav: Blob) => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/scenes/{scene_id}/recording", {
          params: { path: { project_id: projectId, scene_id: scene.scene_id } },
          headers: { "Idempotency-Key": idempotencyKey(), "Content-Type": "audio/wav" },
          body: wav as unknown as string,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t("voicePage.uploaded", { n: scene.position }));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const select = async (takeId: string) => {
    try {
      await call(() =>
        api.POST("/api/v1/narration/{take_id}/select", {
          params: { path: { take_id: takeId } },
          headers: { "Idempotency-Key": idempotencyKey() },
        }),
      );
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const selected = scene.takes.find((x) => x.selected);
  return (
    <Card
      title={t("storyboardPage.scene", { n: scene.position })}
      actions={
        <Badge tone={selected ? "ok" : "warn"}>
          {selected ? t("voicePage.hasTake") : t("voicePage.noTake")}
        </Badge>
      }
    >
      <p className="text-sm whitespace-pre-line" dir="auto">
        {scene.narration}
      </p>
      <p className="mt-1 text-xs text-muted">{t("voicePage.planned", { s: seconds(scene.planned_s) })}</p>
      <ul className="mt-2 space-y-2">
        {scene.takes.map((x) => (
          <li key={x.id} className="flex flex-wrap items-center gap-2 text-sm" data-testid={`take-${x.id}`}>
            <span className="min-w-40">
              {t("voicePage.take", { n: x.take })} ·{" "}
              {x.source === "TTS" ? (x.voice ?? t("voicePage.sources.TTS")) : t("voicePage.yourRecording")} ·{" "}
              {seconds(x.duration_s)}
            </span>
            <audio
              controls
              src={x.audio_url}
              className="h-8"
              aria-label={t("voicePage.takeLabel", { n: x.take })}
            />
            {x.selected ? (
              <Badge tone="ok">{t("voicePage.inUse")}</Badge>
            ) : (
              editable && <Button onClick={() => void select(x.id)}>{t("voicePage.useTake")}</Button>
            )}
          </li>
        ))}
      </ul>
      {editable && (
        <div className="mt-3">
          <Recorder onTake={upload} />
        </div>
      )}
    </Card>
  );
}

/** Page 15 — Voiceover Studio (Phase 8 step C): narration per scene with a licensed free voice or
 * your own recordings; you listen and press Use this narration. */
export function VoicePage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: ["narration", id],
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/projects/{project_id}/narration", { params: { path: { project_id: id } } }),
      ),
    refetchInterval: (q) => {
      const jobs = [q.state.data?.job, q.state.data?.voice.job];
      return jobs.some((j) => j && ["QUEUED", "RUNNING"].includes(j.status)) ? 3000 : false;
    },
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["narration", id] });
  const command = async (cmd: Command) => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/commands/{cmd}", {
          params: { path: { project_id: id, cmd } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: {},
        }),
      );
      toast(t(`voicePage.done.${cmd}`));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const data = query.data;
  const projectChannel = useRememberProject(id, Boolean(data));
  return (
    <div className="space-y-4" data-testid="page-voice">
      <GroupMenu page={getPage("voice")} projectId={id} />
      <PageTitle page={getPage("voice")} />
      <ProjectSwitcher id={id} page="voice" />
      <StepGuide id={id} />
      <OtherChannelNote projectChannel={projectChannel} />
      {query.isPending && <LoadingSkeleton />}
      {query.isError && (
        <ProjectProblem page="voice" id={id} error={query.error} onRetry={() => void query.refetch()} />
      )}
      {data && (
        <>
          <section
            aria-label={t("storyboardPage.summary")}
            data-testid="project-header"
            className="tf-card flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface p-4 text-sm"
          >
            <span className="font-semibold" dir="auto">
              {data.working_title}
            </span>
            <Badge tone="neutral">
              {hasKey(`content.projectState.${data.project_state}`)
                ? t(`content.projectState.${data.project_state}`)
                : data.project_state}
            </Badge>
            <span>{t("voicePage.summary", { missing: data.missing, total: seconds(data.total_s) })}</span>
            <span className="ms-auto flex flex-wrap gap-2">
              {data.editable && (
                <>
                  <Button onClick={() => void command("retry-voice")}>{t("voicePage.again")}</Button>
                  <Button
                    variant="primary"
                    disabled={data.missing > 0}
                    onClick={() => void command("finish-narration")}
                  >
                    {t("voicePage.finish")}
                  </Button>
                </>
              )}
              <Link className="text-accent underline" to={`/projects/${id}/visuals`}>
                {t("voicePage.toVisuals")}
              </Link>
            </span>
          </section>
          {data.stale_takes > 0 && (data.editable || data.can_revoice) && (
            <div
              role="status"
              data-testid="voice-stale"
              className="tf-card flex flex-wrap items-center gap-3 rounded-xl border border-warning bg-surface p-4 text-sm"
            >
              <span>
                {t(data.editable ? "voicePage.staleNow" : "voicePage.stalePast", {
                  n: String(data.stale_takes),
                })}
              </span>
              <Button
                variant="primary"
                data-testid="voice-stale-redo"
                onClick={() => void command(data.editable ? "retry-voice" : "redo-voice")}
              >
                {t(data.editable ? "voicePage.again" : "voicePage.redoVoice")}
              </Button>
            </div>
          )}
          {data.job && <JobProgress job={data.job} />}
          {data.voice.job && <JobProgress job={data.voice.job} />}
          <VideoVoice data={data} onChanged={refresh} />
          <VoiceSettings data={data} onChanged={refresh} />
          <MyVoice
            baseVoices={data.voice.voices
              .filter((x) => x.language === data.voice.language && !x.blocked)
              .map((x) => ({ id: x.id, label: x.label }))}
            baseVoiceId={data.voice.voice_id}
          />
          <MusicSection projectId={id} />
          <SoundStudio projectId={id} />
          <SoundStyleCard channelId={data.voice.channel_id} />
          <AmbienceSection />
          {data.scenes.length === 0 ? (
            <StateCard message={t("pages.voice.empty")} />
          ) : (
            <>
              <p className="text-sm text-muted">
                {data.editable ? t("voicePage.hint") : t("voicePage.locked")}
              </p>
              <ol className="space-y-3" data-testid="state-success">
                {data.scenes.map((s) => (
                  <li key={s.scene_id} data-testid={`narration-${String(s.position)}`}>
                    <SceneTakes projectId={id} scene={s} editable={data.editable} onChanged={refresh} />
                  </li>
                ))}
              </ol>
            </>
          )}
        </>
      )}
    </div>
  );
}
