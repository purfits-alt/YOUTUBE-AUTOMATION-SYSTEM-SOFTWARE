import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { JobProgress } from "../../components/JobProgress";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, type RecordingSessionOut, type VoiceProfileOut } from "../../lib/api/client";
import { encodeWav, MIC_CONSTRAINTS, mono } from "../../lib/wav";
import { useChannels } from "../../lib/useBackend";
import { inputCls, problemText } from "../channels/common";

export const PROFILES_KEY = ["voice-profiles"];

export function useVoiceProfiles() {
  return useQuery({
    queryKey: PROFILES_KEY,
    queryFn: () => call(() => api.GET("/api/v1/voice-profiles")),
    refetchInterval: (q) =>
      q.state.data?.some(
        (p) => p.state === "VERIFYING" || (p.job && ["QUEUED", "RUNNING"].includes(p.job.status)),
      )
        ? 3000
        : false,
  });
}

/** Live microphone only (ADR-0019): no file upload for voice-profile audio. */
export function useLiveRecorder(onWav: (wav: Blob) => Promise<void>) {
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
          await onWav(encodeWav(mono(decoded), decoded.sampleRate));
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
  return { supported, recording, start, stop };
}

function spaced(digits: string): string {
  return digits.split("").join(" ");
}

/** The result of the last consent check, with a remark for each test and what to do next. */
export function ConsentRemarks({ consent }: { consent: NonNullable<VoiceProfileOut["consent"]> }) {
  const accepted = consent.result === "ACCEPTED";
  const voiceOk = consent.speaker_similarity >= consent.threshold;
  const shown = consent.code_shown ?? "";
  const heard = consent.code_heard ?? "";
  return (
    <div
      className={`space-y-2 rounded-lg border-2 p-3 text-sm ${accepted ? "border-ok" : "border-danger"}`}
      data-testid="consent-remarks"
    >
      <p className="font-medium">{t(accepted ? "myVoice.remarks.accepted" : "myVoice.remarks.rejected")}</p>
      <ul className="space-y-1">
        <li data-testid="remark-code">
          {consent.code_matched ? "✓ " : "✗ "}
          {t(consent.code_matched ? "myVoice.remarks.codeOk" : "myVoice.remarks.codeWrong", {
            shown: spaced(shown),
            heard: heard ? spaced(heard) : t("myVoice.remarks.noDigits"),
          })}
        </li>
        <li data-testid="remark-voice">
          {voiceOk ? "✓ " : "✗ "}
          {t(voiceOk ? "myVoice.remarks.voiceOk" : "myVoice.remarks.voiceLow", {
            sim: consent.speaker_similarity.toFixed(2),
            min: consent.threshold.toFixed(2),
          })}
        </li>
      </ul>
      {!accepted && (
        <div>
          <p className="font-medium">{t("myVoice.remarks.whatNow")}</p>
          <ul className="list-disc pl-5">
            {!consent.code_matched && <li>{t("myVoice.remarks.tipCode")}</li>}
            {!voiceOk && <li>{t("myVoice.remarks.tipVoice")}</li>}
            <li>{t("myVoice.remarks.tipAgain")}</li>
          </ul>
        </div>
      )}
      <p className="text-xs text-muted">
        {t("myVoice.remarks.when", { at: new Date(consent.recorded_at).toLocaleString() })}
      </p>
    </div>
  );
}

function LiveTake({
  profile,
  purpose,
  onDone,
}: {
  profile: VoiceProfileOut;
  purpose: "SAMPLE" | "CONSENT";
  onDone: () => void;
}) {
  const toast = useToast();
  const [session, setSession] = useState<RecordingSessionOut | null>(null);
  const tokenRef = useRef("");
  const upload = async (wav: Blob) => {
    const path =
      purpose === "SAMPLE"
        ? "/api/v1/voice-profiles/{profile_id}/samples"
        : "/api/v1/voice-profiles/{profile_id}/consent";
    try {
      await call(() =>
        api.POST(path, {
          params: { path: { profile_id: profile.id } },
          headers: { "Content-Type": "audio/wav", "X-Recording-Token": tokenRef.current },
          body: wav as unknown as string,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t(purpose === "SAMPLE" ? "myVoice.sampleSaved" : "myVoice.consentSaved"));
      setSession(null);
      onDone();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const rec = useLiveRecorder(upload);
  const begin = async () => {
    try {
      const s = await call(() =>
        api.POST("/api/v1/voice-profiles/{profile_id}/recording-session", {
          params: { path: { profile_id: profile.id } },
          body: { purpose },
        }),
      );
      tokenRef.current = s.token;
      setSession(s);
      await rec.start();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  if (!rec.supported) return <p className="text-sm text-warn-text">{t("myVoice.noMic")}</p>;
  return (
    <div className="space-y-2 text-sm">
      {session && (
        <blockquote
          className="rounded-lg border border-line bg-surface-2 p-3 text-base"
          dir="auto"
          data-testid="read-aloud"
        >
          {session.prompt_text}
        </blockquote>
      )}
      {session?.one_time_code && (
        <div className="rounded-lg border-2 border-brand p-3" data-testid="consent-code">
          <p className="font-medium">{t("myVoice.codeNow")}</p>
          <p className="font-mono text-3xl font-bold tracking-[0.4em]">
            {session.one_time_code.split("").join(" ")}
          </p>
          <p className="text-muted">{t("myVoice.codeOnce")}</p>
        </div>
      )}
      {rec.recording ? (
        <Button variant="primary" onClick={rec.stop}>
          {t("myVoice.stopSave")}
        </Button>
      ) : (
        <Button onClick={() => void begin()}>
          {t(purpose === "SAMPLE" ? "myVoice.recordSample" : "myVoice.recordConsent")}
        </Button>
      )}
    </div>
  );
}

/** Where your voice is and the one thing to do next (owner 2026-12-26: the clone option was greyed
 * out with no hint why). */
export function voiceNextStep(p: VoiceProfileOut | undefined): string {
  if (!p) return t("myVoice.next.none");
  if (p.state === "RECORDING_SAMPLES") {
    return t("myVoice.next.RECORDING_SAMPLES", {
      have: minutes(p.sample_seconds),
      need: Math.round(p.need_seconds / 60),
    });
  }
  if (p.state === "CONSENT_PENDING" && !p.clone_installed) return t("myVoice.next.install");
  if (p.state === "VERIFYING" && p.job?.status !== "RUNNING" && p.job?.status !== "QUEUED") {
    return t("myVoice.next.stuck");
  }
  return t(`myVoice.next.${p.state}`);
}

export function goToMyVoice() {
  document.getElementById("my-voice-card")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

type ProfileCommand = "samples-done" | "disable" | "enable" | "delete" | "record-consent-again";
type Recording = VoiceProfileOut["recordings"][number];

function minutes(sec: number): string {
  return `${String(Math.floor(sec / 60))}:${String(Math.round(sec % 60)).padStart(2, "0")}`;
}

/** Listen to your own recordings (owner request 2026-12-26); a sample can be removed while recording. */
function Recordings({ profile, onChanged }: { profile: VoiceProfileOut; onChanged: () => void }) {
  const toast = useToast();
  const list = profile.recordings ?? [];
  if (list.length === 0) return null;
  let n = 0;
  const label = (r: Recording) => {
    if (r.kind === "SAMPLE") {
      n += 1;
      return t("myVoice.sampleN", { n, len: minutes(r.seconds) });
    }
    return t(r.kind === "CONSENT" ? "myVoice.consentRec" : "myVoice.previewRec", { len: minutes(r.seconds) });
  };
  const remove = async (r: Recording) => {
    try {
      await call(() =>
        api.DELETE("/api/v1/voice-profiles/{profile_id}/samples/{asset_id}", {
          params: { path: { profile_id: profile.id, asset_id: r.id } },
        }),
      );
      toast(t("myVoice.sampleRemoved"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <ul className="space-y-1" aria-label={t("myVoice.recordings")} data-testid="my-recordings">
      {list.map((r) => {
        const name = label(r);
        return (
          <li key={r.id} className="flex flex-wrap items-center gap-2">
            <span className="min-w-40">{name}</span>
            <audio
              controls
              preload="none"
              src={r.audio_url}
              className="h-8"
              aria-label={t("myVoice.play", { name })}
            />
            {r.kind === "SAMPLE" && profile.state === "RECORDING_SAMPLES" && (
              <Button onClick={() => void remove(r)}>{t("myVoice.removeSample")}</Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Ready: hear a sentence in your cloned voice, then use it for whole channels in one step. */
function UseMyVoice({
  profile,
  baseVoices,
  baseVoiceId,
  onChanged,
}: {
  profile: VoiceProfileOut;
  baseVoices: { id: string; label: string }[];
  baseVoiceId?: string | null | undefined;
  onChanged: () => void;
}) {
  const toast = useToast();
  const channels = useChannels().data?.items ?? [];
  const ready = profile.state === "READY";
  const using = new Set((profile.channels ?? []).map((c) => c.channel_id));
  const [picked, setPicked] = useState<string[]>([]);
  const [base, setBase] = useState(baseVoiceId ?? baseVoices[0]?.id ?? "");
  const busy = Boolean(profile.job && ["QUEUED", "RUNNING"].includes(profile.job.status));
  const hear = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/voice-profiles/{profile_id}/preview", {
          params: { path: { profile_id: profile.id } },
          body: { voice_id: base, text: "" },
        }),
      );
      toast(t("myVoice.previewQueued"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const apply = async () => {
    try {
      const results = await call(() =>
        api.POST("/api/v1/voice-profiles/{profile_id}/apply", {
          params: { path: { profile_id: profile.id } },
          body: { channel_ids: picked },
        }),
      );
      for (const r of results) toast(`${r.title}: ${r.message}`, r.applied ? "ok" : "danger");
      setPicked([]);
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <div className="space-y-3 rounded-lg bg-surface-2 p-3" data-testid="use-my-voice">
      <p className="font-medium">{t(ready ? "myVoice.readyTitle" : "myVoice.lockedTitle")}</p>
      {!ready && (
        <p className="text-warn-text" data-testid="use-my-voice-locked">
          {t("myVoice.lockedWhy", { state: t(`myVoice.state.${profile.state}`) })} {voiceNextStep(profile)}
        </p>
      )}
      {baseVoices.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-2">
            <span>{t("myVoice.startFrom")}</span>
            <select className={inputCls} value={base} onChange={(e) => setBase(e.target.value)}>
              {baseVoices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
          <Button disabled={!ready || !base || busy || !profile.clone_installed} onClick={() => void hear()}>
            {t("myVoice.hearClone")}
          </Button>
        </div>
      )}
      <fieldset className="space-y-1">
        <legend className="font-medium">{t("myVoice.applyTitle")}</legend>
        {channels.length === 0 && <p className="text-muted">{t("myVoice.noChannels")}</p>}
        {channels.map((c) => (
          <label key={c.id} className="flex items-center gap-2">
            <input
              type="checkbox"
              disabled={!ready || using.has(c.id)}
              checked={using.has(c.id) || picked.includes(c.id)}
              onChange={(e) =>
                setPicked((old) => (e.target.checked ? [...old, c.id] : old.filter((x) => x !== c.id)))
              }
            />
            <span>{c.name}</span>
            {using.has(c.id) && <Badge tone="ok">{t("myVoice.inUse")}</Badge>}
          </label>
        ))}
      </fieldset>
      <Button variant="primary" disabled={!ready || picked.length === 0} onClick={() => void apply()}>
        {t("myVoice.apply")}
      </Button>
      <p className="text-xs text-muted">{t("myVoice.applyHint")}</p>
    </div>
  );
}

/** Voiceover Studio › My voice (Phase 8 step D, ADR-0019): your own voice profile from live samples
 * and a spoken consent; once READY, it can narrate in your voice. Owner report 2026-12-26: the full
 * path is on one card — listen, install the clone tools, re-check, hear the clone, apply it. */
export function MyVoice({
  baseVoices = [],
  baseVoiceId,
}: {
  baseVoices?: { id: string; label: string }[];
  baseVoiceId?: string | null | undefined;
} = {}) {
  const toast = useToast();
  const qc = useQueryClient();
  const profiles = useVoiceProfiles();
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: PROFILES_KEY });
    void qc.invalidateQueries({ queryKey: ["narration"] });
  };
  const create = async () => {
    try {
      await call(() => api.POST("/api/v1/voice-profiles", { body: { label: t("myVoice.defaultLabel") } }));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const command = async (id: string, cmd: ProfileCommand) => {
    if (cmd === "delete" && !window.confirm(t("myVoice.confirmDelete"))) return;
    try {
      await call(() =>
        api.POST("/api/v1/voice-profiles/{profile_id}/commands/{cmd}", {
          params: { path: { profile_id: id, cmd } },
        }),
      );
      toast(t(`myVoice.done.${cmd}`));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const list = profiles.data ?? [];
  return (
    <Card title={t("myVoice.title")}>
      <div className="space-y-3 text-sm" data-testid="my-voice" id="my-voice-card">
        <p className="text-muted">{t("myVoice.intro")}</p>
        <ol
          className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted"
          aria-label={t("myVoice.stepsLabel")}
        >
          {(["1", "2", "3", "4"] as const).map((k) => (
            <li key={k}>{t(`myVoice.steps.${k}`)}</li>
          ))}
        </ol>
        {list.length === 0 && profiles.data && (
          <Button onClick={() => void create()}>{t("myVoice.create")}</Button>
        )}
        {list.map((p) => {
          const checking = p.job?.kind === "voice.verify" && p.job.status === "RUNNING";
          return (
            <div
              key={p.id}
              className="space-y-2 rounded-lg border border-line p-3"
              data-testid={`profile-${p.id}`}
            >
              <p className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{p.label}</span>
                <Badge tone={p.state === "READY" ? "ok" : p.state === "REJECTED" ? "danger" : "info"}>
                  {t(`myVoice.state.${p.state}`)}
                </Badge>
              </p>
              {!p.clone_installed && p.state !== "DISABLED" && (
                <div
                  className="rounded-lg border border-line bg-warn-soft p-3"
                  data-testid="clone-not-installed"
                >
                  <p className="font-medium text-warn-text">{t("myVoice.notInstalled")}</p>
                  <p>{t("myVoice.installHow")}</p>
                  <code className="mt-1 block break-all rounded bg-surface-2 p-2 text-xs">
                    {`powershell -ExecutionPolicy Bypass -File .\\tubeforge.ps1 install-voice-clone`}
                  </code>
                </div>
              )}
              {p.problem && (
                <p className="text-warn-text" data-testid="voice-problem">
                  {t("myVoice.problem", { why: p.problem })}
                </p>
              )}
              {p.job && <JobProgress job={p.job} compact />}
              {p.state === "RECORDING_SAMPLES" && (
                <>
                  <p>
                    {t("myVoice.progress", {
                      have: Math.floor(p.sample_seconds / 60),
                      secs: String(Math.round(p.sample_seconds % 60)).padStart(2, "0"),
                      need: Math.round(p.need_seconds / 60),
                      n: p.samples,
                    })}
                  </p>
                  <LiveTake profile={p} purpose="SAMPLE" onDone={refresh} />
                  <Button
                    disabled={p.sample_seconds < p.need_seconds}
                    onClick={() => void command(p.id, "samples-done")}
                  >
                    {t("myVoice.samplesDone")}
                  </Button>
                </>
              )}
              {p.state === "CONSENT_PENDING" && p.clone_installed && (
                <>
                  <p>{t("myVoice.consentHint")}</p>
                  <LiveTake profile={p} purpose="CONSENT" onDone={refresh} />
                </>
              )}
              {p.state === "VERIFYING" && <p>{t("myVoice.verifying")}</p>}
              {p.consent && <ConsentRemarks consent={p.consent} />}
              <Recordings profile={p} onChanged={refresh} />
              {p.state !== "DELETED" && (
                <UseMyVoice
                  profile={p}
                  baseVoices={baseVoices}
                  baseVoiceId={baseVoiceId}
                  onChanged={refresh}
                />
              )}
              <div className="flex flex-wrap gap-2">
                {p.state === "VERIFYING" && !checking && (
                  <Button
                    data-testid="voice-consent-again"
                    onClick={() => void command(p.id, "record-consent-again")}
                  >
                    {t("myVoice.consentAgain")}
                  </Button>
                )}
                {p.state === "READY" && (
                  <Button onClick={() => void command(p.id, "disable")}>{t("myVoice.disable")}</Button>
                )}
                {p.state === "DISABLED" && (
                  <Button onClick={() => void command(p.id, "enable")}>{t("myVoice.enable")}</Button>
                )}
                {["READY", "DISABLED"].includes(p.state) && (
                  <Button onClick={() => void command(p.id, "delete")}>{t("myVoice.delete")}</Button>
                )}
                {["RECORDING_SAMPLES", "CONSENT_PENDING", "VERIFYING", "REJECTED"].includes(p.state) && (
                  <Button data-testid="voice-start-over" onClick={() => void command(p.id, "delete")}>
                    {t("myVoice.startOver")}
                  </Button>
                )}
                {p.state === "REJECTED" && (
                  <Button
                    variant="primary"
                    data-testid="consent-retry"
                    onClick={() => void command(p.id, "record-consent-again")}
                  >
                    {t("myVoice.consentAgain")}
                  </Button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
