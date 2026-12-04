import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { JobProgress } from "../../components/JobProgress";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, type RecordingSessionOut, type VoiceProfileOut } from "../../lib/api/client";
import { encodeWav, MIC_CONSTRAINTS, mono } from "../../lib/wav";
import { problemText } from "../channels/common";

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

/** Voiceover Studio › My voice (Phase 8 step D, ADR-0019): your own voice profile from live samples
 * and a spoken consent; once READY, it can narrate in your voice. */
export function MyVoice() {
  const toast = useToast();
  const qc = useQueryClient();
  const profiles = useVoiceProfiles();
  const refresh = () => void qc.invalidateQueries({ queryKey: PROFILES_KEY });
  const create = async () => {
    try {
      await call(() => api.POST("/api/v1/voice-profiles", { body: { label: t("myVoice.defaultLabel") } }));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const command = async (id: string, cmd: "samples-done" | "disable" | "enable" | "delete") => {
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
      <div className="space-y-3 text-sm" data-testid="my-voice">
        <p className="text-muted">{t("myVoice.intro")}</p>
        {list.length === 0 && profiles.data && (
          <Button onClick={() => void create()}>{t("myVoice.create")}</Button>
        )}
        {list.map((p) => (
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
              {!p.clone_installed && <span className="text-xs text-muted">{t("myVoice.notInstalled")}</span>}
            </p>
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
            {p.state === "CONSENT_PENDING" && (
              <>
                <p>{t("myVoice.consentHint")}</p>
                <LiveTake profile={p} purpose="CONSENT" onDone={refresh} />
              </>
            )}
            {p.state === "VERIFYING" && <p>{t("myVoice.verifying")}</p>}
            {p.consent && (
              <p className="text-xs text-muted">
                {t("myVoice.consentResult", {
                  result: t(`myVoice.result.${p.consent.result}`),
                  code: p.consent.code_matched ? t("myVoice.codeOk") : t("myVoice.codeWrong"),
                  sim: p.consent.speaker_similarity.toFixed(2),
                  min: p.consent.threshold.toFixed(2),
                })}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              {p.state === "READY" && (
                <Button onClick={() => void command(p.id, "disable")}>{t("myVoice.disable")}</Button>
              )}
              {p.state === "DISABLED" && (
                <Button onClick={() => void command(p.id, "enable")}>{t("myVoice.enable")}</Button>
              )}
              {["READY", "DISABLED"].includes(p.state) && (
                <Button onClick={() => void command(p.id, "delete")}>{t("myVoice.delete")}</Button>
              )}
              {["RECORDING_SAMPLES", "CONSENT_PENDING"].includes(p.state) && (
                <Button data-testid="voice-start-over" onClick={() => void command(p.id, "delete")}>
                  {t("myVoice.startOver")}
                </Button>
              )}
              {p.state === "REJECTED" && (
                <Button onClick={() => void create()}>{t("myVoice.tryAgain")}</Button>
              )}
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
