/**
 * Unit tests and the public demo only: imitates the Phase 7 content endpoints (ideas, calendar,
 * Replicate, projects, research, claims, script versions). The app itself talks to the real
 * FastAPI backend; the Python integration tests cover the real behaviour.
 */
import { http, HttpResponse, type HttpHandler } from "msw";
import type { components } from "../lib/api/schema";
import type {
  BriefOut,
  ClaimOut,
  IdeaOut,
  ProjectOut,
  RenderOut,
  ReplicateOut,
  TimelineOut,
  ValueAddOut,
  VersionOut,
  VersionSummaryOut,
} from "../lib/api/client";

const NOW = "2026-11-16T06:00:00Z";
const CHANNEL = "ch-1";
const PROJECT = "p-101";

function idea(overrides: Partial<IdeaOut>): IdeaOut {
  return {
    id: "i-1",
    channel_id: CHANNEL,
    state: "SUGGESTED",
    title: "I tested 5 free AI note apps for a week",
    angle: "Same notes, five apps, my own scores for speed and accuracy.",
    target_viewer: "Students",
    format: "LONG",
    pillar: "Free AI tools",
    trend_item_id: null,
    originality_notes: "My own week of tests",
    similarity_max: null,
    similar_to_id: null,
    similar_to_title: null,
    duplicate: false,
    maybe_same_idea: false,
    calendar_date: null,
    expires_at: null,
    source: "AGENT",
    based_on_youtube_video_id: null,
    variation_kind: null,
    similarity_to_source: null,
    packaging_promise: {
      title_idea: "I tested 5 free AI note apps",
      thumbnail_text_idea: "5 APPS, 1 WINNER",
      promise_statement: "See which free AI note app was fastest and most accurate in my own test.",
    },
    owner_value_add_prompt: "Which app did you keep using after the test, and why?",
    project_id: null,
    version: 1,
    created_at: NOW,
    updated_at: NOW,
    ...overrides,
  };
}

const longScript = {
  promise_delivery: {
    promise_statement: "Which free AI note app won",
    delivered_at_s: 5,
    text: "I tested five free AI note apps for a week.",
  },
  hook: {
    text: "I gave five free AI note apps the same messy lecture notes for a week. One of them quietly rewrote half my facts. Another saved me an hour every single day.",
    est_s: 12,
    technique: ["COLD_OPEN_STORY", "STAKES"],
  },
  sections: [
    {
      heading: "The test",
      text: "Same notes, same week, five apps. [[OWNER: why you started the test]]",
      fact_refs: ["c1"],
      beat: "SETUP",
    },
    {
      heading: "The surprise",
      text: "The fastest app was not the most accurate one.",
      fact_refs: [],
      beat: "REVEAL",
    },
    { heading: "What I kept", text: "[[OWNER: the app you kept and why]]", fact_refs: [], beat: "PAYOFF" },
  ],
  re_hooks: [
    { at_pct: 25, technique: "PROGRESS_MARKER", text: "That's app one. App two looks better than it is." },
    { at_pct: 50, technique: "TWIST", text: "And here's where it got weird." },
    { at_pct: 75, technique: "OPEN_LOOP", text: "Before the winner, look at this number." },
  ],
  open_loops: [{ id: "L1", opened_in_section: 0, closed_in_section: 2, text: "Which app won" }],
  payoff: "The winner, and the one setting that made it accurate.",
  cta: "If you try it this week, tell me which app you kept.",
  owner_slots: [
    { section_index: 0, prompt: "Why you started" },
    { section_index: 2, prompt: "The app you kept" },
  ],
  est_duration_s: 470,
  word_count: 1175,
};

type JobProgressOut = components["schemas"]["JobProgressOut"];
type OutliersOut = components["schemas"]["OutliersOut"];
type OutlierOut = components["schemas"]["OutlierOut"];

/** Channel Trending › Outliers (Phase 13 E): sample own videos ranked by their first-7-day views
 * against the channel median; also used by the e2e fixtures and the public demo. */
export function outliersMock(channelId: string, items?: OutlierOut[]): OutliersOut {
  const row = (o: Partial<OutlierOut> & Pick<OutlierOut, "youtube_video_id" | "views_7d" | "multiple">) => ({
    title: null,
    project_id: null,
    format: null,
    first_day: "2026-11-20",
    age_days: 30,
    views: o.views_7d * 3,
    engaged_views: Math.round(o.views_7d * 1.8),
    average_view_duration_s: 212,
    average_view_pct: 41.5,
    median_7d: 860,
    compared_with: 12,
    same_format: true,
    level:
      o.multiple >= 5
        ? ("BIG_OUTLIER" as const)
        : o.multiple >= 2
          ? ("OUTLIER" as const)
          : ("NORMAL" as const),
    ...o,
  });
  const list = items ?? [
    row({
      youtube_video_id: "abcDEF12345",
      title: "My 30-day student budget",
      project_id: "p-9",
      format: "LONG",
      first_day: "2026-11-02",
      views_7d: 4820,
      multiple: 5.6,
    }),
    row({
      youtube_video_id: "ghiJKL67890",
      title: "Why you wake up at 3 a.m.",
      project_id: "p-12",
      format: "LONG",
      views_7d: 2140,
      multiple: 2.5,
    }),
    row({ youtube_video_id: "mnoPQR13579", views_7d: 900, multiple: 1.0, same_format: false }),
  ];
  const ranked = list.filter((i) => i.level !== "NORMAL");
  return {
    channel_id: channelId,
    connected: true,
    permission: true,
    ready: list.length > 0,
    reason:
      list.length > 0
        ? null
        : "Outliers need at least 4 of your videos with 7 days of analytics counted from their first day; 1 so far.",
    last_day: "2026-12-19",
    outliers_this_month: ranked.filter((i) => i.first_day >= "2026-11-20").length,
    best_multiple: ranked.length > 0 ? Math.max(...ranked.map((i) => i.multiple)) : null,
    median_views_7d: list.length > 0 ? 2140 : null,
    too_early: 4,
    items: list,
  };
}
type ChannelArtOut = components["schemas"]["ChannelArtOut"];
type ArtOut = components["schemas"]["ArtOut"];
type AssetOut = components["schemas"]["AssetOut"];

/** A small drawn picture for the demo and unit tests (the real art is a PNG from the worker). */
function svg(w: number, h: number, bg: string, text: string, size: number): string {
  const body =
    `<svg xmlns="http://www.w3.org/2000/svg" width="${String(w)}" height="${String(h)}">` +
    `<rect width="100%" height="100%" fill="${bg}"/>` +
    `<text x="50%" y="50%" fill="#F8FAFC" font-family="sans-serif" font-weight="700" font-size="${String(size)}" text-anchor="middle" dominant-baseline="middle">${text}</text></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(body)}`;
}

const STYLES = {
  LOGO: ["Monogram ring", "Gradient", "Photo monogram"],
  BANNER: ["Photo centre", "Photo band", "Band · Hexagons"],
};

function art(role: "LOGO" | "BANNER" | "WATERMARK", variant: number, batch: number): ArtOut {
  const [w, h] = role === "LOGO" ? [800, 800] : role === "BANNER" ? [2560, 1440] : [150, 150];
  const bg = ["#0F172A", "#14532D", "#1E3A8A"][(variant - 1) % 3] ?? "#0F172A";
  return {
    id: `art-${role.toLowerCase()}-${String(batch)}-${String(variant)}`,
    role,
    batch,
    variant,
    style: role === "WATERMARK" ? "Your logo" : (STYLES[role][variant - 1] ?? ""),
    chosen: role === "WATERMARK",
    asset_id: `asset-${role.toLowerCase()}-${String(batch)}-${String(variant)}`,
    width: w,
    height: h,
    size_bytes: 48000,
    text_contrast: 17.85,
    licence: (STYLES[role as "LOGO"]?.[variant - 1] ?? "").startsWith("Photo")
      ? "Drawn by TubeForge from your blueprint; photo: Photo by Ana Lab on Pexels (Pexels License); font Source Sans Pro (SIL OFL 1.1)"
      : "Drawn by TubeForge from your blueprint; font Source Sans Pro (SIL OFL 1.1)",
    download_url: svg(w, h, bg, role === "BANNER" ? "Calm Science" : "CS", role === "BANNER" ? 220 : 300),
    created_at: NOW,
  };
}

function withPicks(a: ChannelArtOut): ChannelArtOut {
  const all = [...a.logos, ...a.banners];
  return {
    ...a,
    chosen_logo: a.logos.find((x) => x.chosen) ?? a.chosen_logo,
    chosen_banner: a.banners.find((x) => x.chosen) ?? a.chosen_banner,
    logos: all.filter((x) => x.role === "LOGO"),
    banners: all.filter((x) => x.role === "BANNER"),
  };
}
type PipelineOut = components["schemas"]["PipelineOut"];
type BoardItem = components["schemas"]["BoardItemOut"];

type StationRow = [key: string, label: string, who: "TUBEFORGE" | "OWNER", phase: number, states: string[]];
const FIRST: StationRow = ["research", "Research", "TUBEFORGE", 7, ["IDEA", "RESEARCHING"]];
/** The production line (mirror of tubeforge.api.v1.pipeline.STATIONS). */
const STATIONS: StationRow[] = [
  FIRST,
  ["research_review", "Check the research", "OWNER", 7, ["RESEARCH_REVIEW"]],
  ["script", "Script writing", "TUBEFORGE", 7, ["SCRIPTING"]],
  ["script_review", "Approve the script", "OWNER", 7, ["SCRIPT_REVIEW"]],
  ["storyboard", "Storyboard", "TUBEFORGE", 8, ["STORYBOARDING"]],
  ["visuals", "Visuals", "TUBEFORGE", 8, ["ASSET_GENERATION"]],
  ["voice", "Voice-over", "TUBEFORGE", 8, ["VOICEOVER"]],
  ["edit", "Video edit", "TUBEFORGE", 9, ["ASSEMBLY"]],
  ["cut_review", "Check the rough cut", "OWNER", 9, ["ROUGH_CUT_REVIEW", "EXTERNAL_EDITING"]],
  ["render", "Render", "TUBEFORGE", 9, ["RENDERING"]],
  ["package", "Thumbnail & SEO", "TUBEFORGE", 10, ["PACKAGING"]],
  ["audit", "Quality & policy checks", "TUBEFORGE", 11, ["QC_AUDIT", "BLOCKED"]],
  ["approval", "Approve publishing", "OWNER", 12, ["READY_FOR_APPROVAL", "APPROVED"]],
  ["upload", "Upload", "TUBEFORGE", 12, ["UPLOADING", "PROCESSING", "SCHEDULED", "PRIVATE_DONE"]],
  ["analytics", "Analytics", "TUBEFORGE", 13, ["PUBLISHED", "ANALYZING", "ARCHIVED"]],
];

/** Stations TubeForge can work today: every one up to the upload (Phase 12); analytics comes next. */
const BUILT = new Set(STATIONS.map(([key]) => key).filter((key) => key !== "analytics"));

function station(i: number, count = 0) {
  const [key, label, who, phase] = STATIONS[i] ?? FIRST;
  return { key, label, who, phase, ready: BUILT.has(key), count };
}

/** Where each station's work is seen (mirror of tubeforge.api.v1.pipeline.STATION_PAGE). */
const STATION_PAGE: Record<string, string> = {
  research: "script",
  research_review: "script",
  script: "script",
  script_review: "script",
  storyboard: "storyboard",
  visuals: "visuals",
  voice: "voice",
  edit: "studio",
  cut_review: "studio",
  render: "studio",
  package: "thumbnails",
  audit: "seo",
  approval: "/approvals",
  upload: "/uploads",
  analytics: "/uploads",
};

export function stationPage(key: string, projectId: string): string {
  const page = STATION_PAGE[key] ?? "script";
  return page.startsWith("/") ? page : `/projects/${projectId}/${page}`;
}

/** GET /projects/{id}/where: the step guide on every project page (owner report 2026-12-19). */
export function whereOut(projectId: string): components["schemas"]["ProjectWhereOut"] {
  const p = projectId === content.researching.id ? content.researching : content.project;
  const item = pipelineOut(null).projects.find((x) => x.id === p.id);
  const index = Math.max(
    0,
    STATIONS.findIndex(([key]) => key === item?.station),
  );
  const [key, label, who] = STATIONS[index] ?? FIRST;
  return {
    project_id: p.id,
    title: p.working_title,
    state: p.state,
    station: key,
    station_label: label,
    who,
    activity: item?.activity ?? "QUEUED",
    progress: item?.progress ?? null,
    page: stationPage(key, p.id),
    steps: STATIONS.map(([k, l, w], i) => ({
      key: k,
      label: l,
      who: w,
      status: i < index ? "done" : i === index ? "current" : i === index + 1 ? "next" : "later",
      ready: BUILT.has(k),
      page: stationPage(k, p.id),
    })),
  };
}

/** GET /pipeline from the mock projects (the real rules live in the API, ADR-0031). */
export function pipelineOut(channelId?: string | null): PipelineOut {
  const counts = STATIONS.map(() => 0);
  const all = [content.project, content.researching].filter((p) => !channelId || p.channel_id === channelId);
  const projects = all.map((p) => {
    const index = Math.max(
      0,
      STATIONS.findIndex(([, , , , states]) => states.includes(p.state)),
    );
    counts[index] = (counts[index] ?? 0) + 1;
    const [key, , who] = STATIONS[index] ?? FIRST;
    const progress = p.progress ?? null;
    const activity: PipelineOut["projects"][number]["activity"] = !BUILT.has(key)
      ? "NOT_BUILT"
      : who === "OWNER"
        ? "YOUR_TURN"
        : progress?.status === "RUNNING"
          ? "WORKING"
          : progress?.status === "FAILED"
            ? "STOPPED"
            : progress
              ? "QUEUED"
              : "STALLED";
    return {
      id: p.id,
      title: p.working_title,
      channel_id: p.channel_id,
      channel_name: "Calm Science",
      format: p.format,
      state: p.state,
      station: STATIONS[index]?.[0] ?? "research",
      activity,
      progress,
      next: index + 1 < STATIONS.length ? station(index + 1) : null,
      steps: STATIONS.map(([key], i) => ({
        key,
        status: i < index ? "done" : i === index ? "current" : i === index + 1 ? "next" : "later",
      })) as PipelineOut["projects"][number]["steps"],
      link: stationPage(STATIONS[index]?.[0] ?? "research", p.id),
      updated_at: p.updated_at,
    };
  });
  const busy = [content.researching.progress, ...content.jobs].some(
    (j) => j && (j.status === "RUNNING" || j.status === "QUEUED"),
  );
  // State board: the same buckets as tubeforge.api.v1.pipeline._board.
  const boards = STATIONS.map((_, i) => ({
    received_from: i > 0 ? (STATIONS[i - 1]?.[1] ?? null) : "Approved idea",
    forwards_to: STATIONS[i + 1]?.[1] ?? null,
    inbox: [] as BoardItem[],
    in_progress: [] as BoardItem[],
    attention: 0,
    complete: 0,
    forwarded: [] as BoardItem[],
  }));
  projects.forEach((item) => {
    const at = STATIONS.findIndex(([key]) => key === item.station);
    const entry: BoardItem = {
      id: item.id,
      title: item.title,
      activity: item.activity,
      pct: item.progress?.pct ?? null,
    };
    const card = boards[at];
    if (!card) return;
    if (["QUEUED", "YOUR_TURN", "NOT_BUILT", "PAUSED"].includes(item.activity)) card.inbox.push(entry);
    else card.in_progress.push(entry);
    boards.slice(0, at).forEach((b) => (b.complete += 1));
    boards[at - 1]?.forwarded.push(entry);
  });
  // A card per channel, counted over every channel's videos (the API does the same).
  const everyone = channelId ? pipelineOut(null).projects : projects;
  const card = (id: string, name: string, state: string) => {
    const mine = everyone.filter((p) => p.channel_id === id);
    const n = (a: string) => mine.filter((p) => p.activity === a).length;
    return {
      id,
      name,
      state,
      private_only: true,
      videos: mine.length,
      working: n("WORKING"),
      queued: n("QUEUED"),
      your_turn: n("YOUR_TURN"),
      attention: n("STALLED") + n("STOPPED") + n("WAITING") + n("BLOCKED"),
      next_phase: n("NOT_BUILT"),
      published: n("DONE"),
      paused: n("PAUSED"),
    };
  };
  return {
    channels: [card(CHANNEL, "Calm Science", "ACTIVE"), card("ch-2", "Urdu Kahaniyan", "ONBOARDING")],
    channel_id: channelId ?? null,
    stations: STATIONS.map((_, i) => ({ ...station(i, counts[i]), board: boards[i] ?? null })),
    projects,
    jobs: content.jobs,
    refresh_s: busy ? 3 : 20,
    built_phase: 12,
  };
}

type StoryboardOut = components["schemas"]["StoryboardOut"];
type SceneOut = components["schemas"]["SceneOut"];
type TemplateOut = components["schemas"]["TemplateOut"];

const str = (maxLength: number) => ({ type: "string", maxLength });
const lines = { type: "array", items: { type: "string" } };
/** A few registry templates (mirror of tubeforge_media.templates.REGISTRY). */
const TEMPLATES: TemplateOut[] = [
  { id: "kinetic_title", label: "Big title", treatment: "KINETIC_TEXT", use_for: "a short statement or the hook line", needs_media: false, fields: { text: str(80) } },
  { id: "lower_third", label: "Name strip", treatment: "TEMPLATE", use_for: "naming a term, person or place under the narration", needs_media: false, fields: { title: str(60), subtitle: str(80) } },
  { id: "bullet_reveal", label: "Bullet points", treatment: "TEMPLATE", use_for: "2–5 short points, tips or reasons", needs_media: false, fields: { title: str(60), items: lines } },
  { id: "bar_chart", label: "Bar chart", treatment: "CHART", use_for: "comparing 2–6 numbers stated in the brief", needs_media: false, fields: { title: str(60), labels: lines, values: { type: "array", items: { type: "number" } }, unit: str(8) } },
  { id: "number_counter", label: "Big number", treatment: "CHART", use_for: "one striking number from the brief", needs_media: false, fields: { value: str(14), label: str(60) } },
  { id: "ken_burns_photo", label: "Photo pan", treatment: "OWNER_MEDIA", use_for: "your own or licensed photo", needs_media: true, fields: { note: str(200) } },
]; // prettier-ignore

/** A small drawn-looking picture for the demo (the real one is a PNG keyframe from the worker). */
function picture(text: string): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 90"><rect width="160" height="90" fill="#1B1F3B"/><text x="80" y="50" fill="#F5F3EE" font-size="9" text-anchor="middle" font-family="sans-serif">${text}</text></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

function scene(position: number, narration: string, template: string, params: Record<string, unknown>, extra: Partial<SceneOut> = {}): SceneOut {
  const t = TEMPLATES.find((x) => x.id === template);
  return {
    id: `sc-${String(position)}`, position, narration, visual_instruction: "Key words on screen.", on_screen_text: null,
    duration_s: Math.round((narration.split(/\s+/).length * 60 * 10) / 150) / 10, style: "kinetic_text",
    is_hook: position === 1, pattern_interrupt: false, treatment: t?.treatment ?? null, template_id: template,
    template_label: t?.label ?? null, template_params: params, note: null, chart_claim_ids: [], stock_search_terms: [],
    visual_url: picture(String(params.text ?? params.title ?? params.value ?? template)), ...extra,
  };
} // prettier-ignore

export function storyboardMock(projectId: string): StoryboardOut {
  const scenes = [
    scene(1, "Your heart slows down at night. A late dinner can change that. Here is how much.", "number_counter", { value: "40–50", label: "beats per minute asleep" }, { visual_instruction: "Big number, slow heartbeat line", on_screen_text: "40–50 bpm", chart_claim_ids: ["c1"] }),
    scene(2, "Deep sleep is when the body recovers. It mostly happens early in the night.", "lower_third", { title: "Deep sleep", subtitle: "the body's repair time" }, { note: "a chart number is not in the cited brief claims" }),
    scene(3, "Here's where it got weird. Digestion keeps the body busy for hours.", "bullet_reveal", { title: "After a late meal", items: ["Higher heart rate", "Less deep sleep"] }, { pattern_interrupt: true, stock_search_terms: ["dinner table at night"] }),
    scene(4, "Try an earlier dinner for a week and see how you feel.", "kinetic_title", { text: "Try an earlier dinner" }),
  ]; // prettier-ignore
  return {
    project_id: projectId,
    project_state: "ASSET_GENERATION",
    working_title: "How late meals affect deep sleep",
    format: "LONG",
    target_duration_s: 480,
    version: 1,
    author_type: "AGENT",
    script_version_id: "v-1",
    created_at: NOW,
    total_duration_s: Math.round(scenes.reduce((a, s) => a + s.duration_s, 0) * 10) / 10,
    editable: true,
    pictures_editable: true,
    scenes,
    templates: TEMPLATES,
    job: null,
  };
}

type NarrationOut = components["schemas"]["NarrationOut"];
type VoiceOut = components["schemas"]["VoiceOut"];

/** A tiny silent WAV for the demo's audio players (the real takes come from the worker). */
const SILENT_WAV = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";

const voice = (id: string, label: string, language: string, extra: Partial<VoiceOut> = {}): VoiceOut => ({
  id,
  label,
  language,
  engine: id.startsWith("piper") ? "PIPER" : "KOKORO",
  licence: "Apache-2.0",
  licence_url: "https://huggingface.co/hexgrad/Kokoro-82M",
  commercial_use: "OK",
  listening_check: false,
  accepted: false,
  installed: true,
  blocked: null,
  preview_url: null,
  ...extra,
});

/** Mirror of voices.json "styles" (owner request 2026-11-28: documentary-style narration). */
const NARRATION_STYLES: NarrationOut["voice"]["styles"] = [
  { id: "NONE", label: "Natural (no style)", speed: 1, pause_s: 0.25, tip: "Speak as you normally would." },
  {
    id: "NATURE_DOCUMENTARY",
    label: "Nature documentary",
    speed: 0.88,
    pause_s: 0.7,
    tip: "Calm and warm, a little slower than normal, soft and close to the microphone; let each sentence land with a pause.",
  },
  { id: "EXPLAINER", label: "Explainer", speed: 1.05, pause_s: 0.3, tip: "Clear and friendly, steady pace." },
];

type VoiceProfileOut = components["schemas"]["VoiceProfileOut"];

export function voiceProfileMock(state: VoiceProfileOut["state"] = "RECORDING_SAMPLES"): VoiceProfileOut {
  return {
    id: "vp-1",
    label: "My voice",
    state,
    samples: 2,
    sample_seconds: 95,
    need_seconds: 180,
    consent: null,
    clone_installed: true,
    job: null,
    problem: null,
    recordings: [
      {
        id: "rec-1",
        kind: "SAMPLE",
        seconds: 50,
        recorded_at: NOW,
        audio_url: "/api/v1/voice-profiles/vp-1/recordings/rec-1/audio",
      },
      {
        id: "rec-2",
        kind: "SAMPLE",
        seconds: 45,
        recorded_at: NOW,
        audio_url: "/api/v1/voice-profiles/vp-1/recordings/rec-2/audio",
      },
    ],
    channels: [],
    install_command: "tubeforge.ps1 install-voice-clone",
  };
}

export function narrationMock(projectId: string): NarrationOut {
  const sb = storyboardMock(projectId);
  return {
    project_id: projectId,
    project_state: "VOICEOVER",
    working_title: sb.working_title,
    editable: true,
    video_voice: "CHANNEL",
    stale_takes: 0,
    can_revoice: false,
    voice: {
      channel_id: CHANNEL,
      language: "en",
      monetised: false,
      source: "TTS",
      voice_id: "kokoro:af_heart",
      speaking_rate: 1,
      saved: false,
      blocked: null,
      voices: [
        voice("kokoro:af_heart", "Heart (US English, female)", "en", { preview_url: SILENT_WAV }),
        voice("kokoro:bm_george", "George (UK English, male)", "en"),
        voice("piper:ur_PK-fasih-medium", "Fasih (Urdu, male)", "ur", {
          licence: "MIT (model card); dataset licence not stated",
          commercial_use: "UNVERIFIED",
          listening_check: true,
          blocked: "Fasih (Urdu, male) does not speak this channel's language.",
        }),
      ],
      style: "NONE",
      styles: NARRATION_STYLES,
      voice_profile_id: null,
      job: null,
    },
    scenes: sb.scenes.map((sc, i) => ({
      scene_id: sc.id,
      position: sc.position,
      narration: sc.narration,
      planned_s: sc.duration_s,
      takes:
        i === 2
          ? []
          : [
              {
                id: `take-${String(sc.position)}-1`,
                take: 1,
                source: "TTS",
                selected: true,
                duration_s: sc.duration_s,
                audio_url: SILENT_WAV,
                voice: "Heart (US English, female)",
                created_at: NOW,
              },
            ],
    })),
    missing: 1,
    total_s: 12.4,
    job: null,
  };
}

type TrackOut = components["schemas"]["TrackOut"];
const MOOD_LIST = [
  { id: "CALM_DOCUMENTARY", label: "Calm documentary" },
  { id: "INSPIRING", label: "Inspiring" },
  { id: "UPBEAT", label: "Upbeat" },
  { id: "SUSPENSE", label: "Suspense" },
  { id: "NEUTRAL", label: "Neutral background" },
  { id: "FEAR_HORROR", label: "Fear / horror" },
  { id: "HAPPY", label: "Happy" },
  { id: "SAD", label: "Sad" },
  { id: "EPIC", label: "Epic" },
];
export function trackMock(id = "mu-1", title = "Calm documentary bed"): TrackOut {
  return {
    id,
    title,
    mood: "CALM_DOCUMENTARY",
    source: "TUBEFORGE",
    licence: "Made by TubeForge (original music bed)",
    attribution: null,
    commercial_use_allowed: true,
    duration_s: 90,
    audio_url: SILENT_WAV,
  };
}

type AmbienceOut = components["schemas"]["AmbienceOut"];
const SOUND_LIST = [
  { id: "FOREST", label: "Forest (wind and birds)", group: "NATURE" },
  { id: "SONGBIRDS", label: "Birds: morning songbirds", group: "ANIMALS" },
  { id: "WATERFALL", label: "Waterfall", group: "WATER" },
  { id: "RAIN", label: "Rain", group: "WEATHER" },
  { id: "OCEAN", label: "Ocean waves", group: "WATER" },
  { id: "CAMPFIRE", label: "Campfire", group: "FIRE" },
];
export function ambienceMock(id = "sfx-1", title = "Rain", sound = "RAIN"): AmbienceOut {
  return {
    id,
    title,
    sound,
    source: "TUBEFORGE",
    licence: "Made by TubeForge (original ambience sound)",
    attribution: null,
    commercial_use_allowed: true,
    duration_s: 60,
    audio_url: SILENT_WAV,
  };
}

type SoundStyle = components["schemas"]["SoundStyle"];
type ProjectLayer = { asset_id: string; volume_db: number; scene_ids: string[] | null };
const SUGGESTED_STYLE: SoundStyle = { mood: "CALM_DOCUMENTARY", ambience: ["FOREST"], scene_sounds: true };
const SOUND_SCENES = [
  { id: "sc-1", position: 1, text: "We walk into the forest.", suggested: ["FOREST"] },
  { id: "sc-2", position: 2, text: "Then the rain starts.", suggested: ["RAIN"] },
  { id: "sc-3", position: 3, text: "Our budget grew.", suggested: [] },
];
function projectAmbience(): components["schemas"]["ProjectAmbienceOut"] {
  const layers = content.projectLayers ?? [];
  return {
    chosen: content.projectLayers !== null,
    cut_version: null,
    scenes: SOUND_SCENES,
    layers: layers.flatMap((l) => {
      const sound = content.ambience.find((x) => x.id === l.asset_id);
      return sound ? [{ sound, volume_db: l.volume_db, scene_ids: l.scene_ids, auto: false }] : [];
    }),
  };
}

interface ContentState {
  stockReady: boolean;
  ambience: AmbienceOut[];
  projectLayers: ProjectLayer[] | null;
  soundStyle: SoundStyle | null;
  stockFills: number;
  licensed: AssetOut[];
  tracks: TrackOut[];
  projectMusic: string | null;
  profiles: VoiceProfileOut[];
  narration: NarrationOut;
  narrationRequests: { kind: string; body: unknown }[];
  thumbnails: ThumbnailsOut;
  seo: SeoOut;
  seoRequests: { kind: string; body: unknown }[];
  packagingRequests: { kind: string; body: unknown }[];
  policyAudits: AuditOut[];
  approvals: ApprovalDetailOut[];
  captions: CaptionsOut;
  captionRequests: { kind: string; body: unknown }[];
  thumbRequests: { kind: string; body: unknown }[];
  commandRequests: { cmd: string; body: unknown }[];
  storyboard: StoryboardOut;
  sceneRequests: { scene: string; template_id: string; params: Record<string, unknown> }[];
  art: ChannelArtOut;
  artRequests: { tagline?: string | null; colours?: string[] | null }[];
  watermarkUploads: { type: string; confirmed: boolean }[];
  bannerDesigns: Record<string, unknown>[];
  artUploads: { role: string; confirmed: boolean; madeWith: string }[];
  researching: ProjectOut;
  jobs: JobProgressOut[];
  ideas: IdeaOut[];
  project: ProjectOut;
  versions: VersionOut[];
  briefs: BriefOut[];
  claims: ClaimOut[];
  valueAdd: ValueAddOut;
  replicate: ReplicateOut;
  generated: number;
  replicated: { youtube_video_id: string; kind: string }[];
  timeline: TimelineOut;
  renders: RenderOut[];
  timelineEdits: { kind: string; body: unknown }[];
  overrides: string[];
  editors: EditorOut[];
  editSessions: EditSessionOut[];
  returned: { file_name: string; declaration: unknown }[];
  uploads: UploadJobOut[];
  schedule: ScheduleRowOut[];
  uploadRequests: { kind: string; id: string; body: unknown }[];
}

type UploadJobOut = components["schemas"]["UploadJobOut"];
type ScheduleRowOut = components["schemas"]["ScheduleRowOut"];

/** Upload Manager / Publishing Scheduler sample (Phase 12): one video still waiting for the captions
 * permission, one scheduled and complete. */
export function uploadsMock(): UploadJobOut[] {
  const base = {
    channel_id: CHANNEL, privacy_status: "private", made_for_kids: false, contains_synthetic_media: false,
    is_test: false, bytes_total: 48_000_000, bytes_confirmed: 48_000_000, error_class: null,
    error_detail: null, created_at: NOW, updated_at: NOW,
  } as const; // prettier-ignore
  return [
    {
      ...base, id: "u-2", project_id: PROJECT, project_title: "Why octopuses dream", state: "COMPLETED",
      publish_at: "2026-12-20T13:00:00Z", youtube_video_id: "vid-9", processing_status: "succeeded",
      steps: [
        { name: "thumbnail", state: "DONE", error: null },
        { name: "captions", state: "WAITING_CONSENT", error: "YouTube needs your permission to add captions" },
        { name: "playlist", state: "SKIPPED", error: "no playlist was chosen" },
      ],
      can_retry_steps: true,
    },
    {
      ...base, id: "u-1", project_id: "p-test", project_title: "TubeForge test upload (private)", state: "COMPLETED",
      publish_at: null, youtube_video_id: "vid-1", processing_status: "uploaded", is_test: true,
      bytes_total: 11861, bytes_confirmed: 11861, steps: [], can_retry_steps: false,
    },
  ]; // prettier-ignore
}

export function scheduleMock(): ScheduleRowOut[] {
  return [
    {
      upload_id: "u-2", project_id: PROJECT, channel_id: CHANNEL, title: "Why octopuses dream",
      project_state: "SCHEDULED", privacy_status: "private", publish_at: "2026-12-20T13:00:00Z",
      youtube_video_id: "vid-9", upload_state: "COMPLETED", can_reschedule: true,
    },
  ]; // prettier-ignore
}

type ThumbnailsOut = components["schemas"]["ThumbnailsOut"];
type ThumbnailOut = components["schemas"]["ThumbnailOut"];
type ThumbCheck = components["schemas"]["CheckOut"];

const THUMB_PASS: ThumbCheck[] = [
  "DIMENSIONS",
  "FILE",
  "CONTRAST",
  "SMALL_SIZE",
  "WORDS",
  "FAKE_UI",
  "NUMBERS",
].map((code) => ({ code, status: "PASS", detail: "OK" }));

function thumbMock(n: number, text: string, layout: string, bg: string, extra: Partial<ThumbnailOut> = {}): ThumbnailOut {
  return {
    id: `th-${String(n)}`, batch: 1, aspect: "16:9", concept: `Variant ${String(n)}: ${text}`, overlay_text: text,
    source: "AGENT", layout, base: "FRAME", frame_time_s: 2.5,
    honesty_check: "Scene 2 shows the octopus changing colour while asleep.", promise_change: false,
    checks: THUMB_PASS, passed_checks: true, selected: false, image_url: svg(1920, 1080, bg, text, 150),
    width: 3840, height: 2160, size_bytes: 1_240_000, can_edit: true, created_at: NOW, ...extra,
  };
} // prettier-ignore

type CaptionsOut = components["schemas"]["CaptionsOut"];
type CaptionTrackOut = components["schemas"]["CaptionTrackOut"];
type CueIO = components["schemas"]["CueIO"];

const CUES: CueIO[] = [
  { start_s: 0.4, end_s: 3.1, text: "Last night in the lab,\nan octopus changed colour." },
  { start_s: 3.1, end_s: 6.2, text: "It was fast asleep." },
  { start_s: 7.0, end_s: 10.5, text: "Scientists think it may have been dreaming." },
  { start_s: 11.3, end_s: 14.8, text: "Here is what they saw." },
];

export function captionTrackMock(version = 1, extra: Partial<CaptionTrackOut> = {}): CaptionTrackOut {
  return {
    id: "cap-en", language: "en", rtl: false, format: "SRT", method: "SCRIPT_ALIGNED", version,
    owner_reviewed: false, needs_review: false, stale: false,
    sync: { status: "FAIL", tolerance_ms: 200, max_offset_ms: 420, checked: 3,
            failed: [{ cue: 4, scene: 3, code: "OFFSET", offset_ms: 420,
                       message: "Starts 420 ms after the voice in scene 3." }] },
    issues: [{ cue: 1, level: "WARN", code: "FAST", message: "Too many words for the time it is shown." }],
    cues: CUES, srt_url: "/api/v1/captions/cap-en/file?format=srt",
    vtt_url: "/api/v1/captions/cap-en/file?format=vtt", updated_at: NOW, ...extra,
  };
} // prettier-ignore

/** Page 18 sample: English captions made by A20, one caption late against the voice. */
export function captionsMock(projectId: string): CaptionsOut {
  return {
    project_id: projectId, project_state: "PACKAGING", format: "LONG", working_title: "Why octopuses dream",
    language: "en", duration_s: 470, can_generate: true, why_not: null, editable: true,
    tracks: [captionTrackMock()],
    limits: { line_max: 42, lines_max: 2, cue_min_s: 0.7, cue_max_s: 7, chars_per_s_max: 20,
              sync_tolerance_ms: 200 },
    job: null,
  };
} // prettier-ignore

type SeoOut = components["schemas"]["SeoOut"];
type PackageOut = components["schemas"]["PackageOut"];
type PackagingOut = components["schemas"]["PackagingOut"];

const SEO_DESCRIPTION = [
  "Why do octopuses change colour while they sleep? We follow one night in the lab.",
  "What scientists think it means, and what they still do not know.",
  "",
  "Chapters",
  "0:00 A colourful night",
  "1:10 What the lab saw",
  "3:20 Do octopuses dream?",
  "",
  "Sources",
  "- Sleep in Octopus insularis: https://example.org/octopus-sleep",
  "",
  "#octopus #science",
].join("\n");

function seoPackageMock(version = 1, extra: Partial<PackageOut> = {}): PackageOut {
  return {
    id: `seo-${String(version)}`, version, created_by_type: "AGENT", made_by: "AGENT",
    title_options: ["Why octopuses dream in colour", "What octopus sleep tells us", "Do octopuses dream?"],
    selected_title: null, description: SEO_DESCRIPTION,
    description_bytes: new TextEncoder().encode(SEO_DESCRIPTION).length,
    tags: ["octopus", "animal sleep", "marine biology", "dreams", "science explained"], tags_chars: 67,
    hashtags: ["#octopus", "#science"],
    chapters: [{ start_s: 0, title: "A colourful night" }, { start_s: 70, title: "What the lab saw" },
               { start_s: 200, title: "Do octopuses dream?" }],
    playlist_suggestions: ["Animal minds"], category_hint: "Science & Technology",
    made_for_kids_hint: { value: false, reason: "Made for curious adults." }, made_for_kids: null,
    default_language: "en",
    issues: [{ field: "title", level: "WARN", code: "NOT_CHOSEN", message: "Choose a title before the upload." }],
    dropped: ["Title 4: Misleading words: “you won't believe”."], created_at: NOW, ...extra,
  };
} // prettier-ignore

/** Page 17 sample: version 1 by A19, no label needed (TTS narration and motion graphics). */
type AuditOut = components["schemas"]["AuditOut"];
type FindingOut = AuditOut["findings"][number];
type AuditKind = AuditOut["kind"];
const AUDITOR: Record<AuditKind, string> = {
  COPYRIGHT: "A21_COPYRIGHT_AUDITOR", THUMBNAIL: "A21_COPYRIGHT_AUDITOR", QUALITY: "A23_QUALITY_AUDITOR",
  CONTENT: "A22_POLICY_AUDITOR", POLICY: "A22_POLICY_AUDITOR",
}; // prettier-ignore

function finding(
  f: Pick<FindingOut, "code" | "severity" | "overridable" | "message" | "remediation"> & Partial<FindingOut>,
): FindingOut {
  return { evidence: "", responsible_agent: "", affected_component: "", ...f };
}

function audit(kind: AuditKind, extra: Partial<AuditOut> = {}): AuditOut {
  return {
    id: `ar-${kind.toLowerCase()}`, kind, result: "PASSED", score: 100, critical: false, overridden: false,
    override_reason: null, can_override: false, why_not_override: null, subject_sha256: "", created_at: NOW,
    findings: [], ...extra,
  }; // prettier-ignore
}

/** A package blocked by A21 (music not cleared for a monetised channel) and by low originality (Phase 11). */
export const BLOCKED_AUDITS: PackagingOut["audits"] = [
  audit("COPYRIGHT", { result: "FAILED", score: 60, critical: true,
    why_not_override: "These must be fixed; they cannot be accepted with a reason: LICENCE_NONCOMMERCIAL.",
    findings: [finding({ code: "LICENCE_NONCOMMERCIAL", severity: "CRITICAL", overridable: false,
                 message: "A file is not cleared for commercial use on a monetised channel.",
                 evidence: "music bed “Night swim” (CC BY-NC 4.0)", responsible_agent: "A12_MUSIC_SELECTOR",
                 remediation: "Replace it with a file whose licence allows commercial use." })] }),
  audit("THUMBNAIL", { result: "WARNING", score: 85,
    findings: [finding({ code: "THUMBNAIL_READABILITY", severity: "WARNING", overridable: true,
                 message: "Hard to read on a phone (words): 7 words.", responsible_agent: "A16_THUMBNAIL_DESIGNER",
                 remediation: "Shorten or enlarge the text, or choose another thumbnail." })] }),
  audit("QUALITY"),
  audit("CONTENT", { result: "FAILED", score: 45, critical: true, can_override: true,
    findings: [
      finding({ code: "VALUE_ADD_MISSING", severity: "WARNING", overridable: true,
        message: "The video has nothing of yours in it: no opinion, experience, data, examples or footage.",
        responsible_agent: "A07_SCRIPT_WRITER",
        remediation: "Add your own experience or examples in the Owner parts of Script Studio." }),
      finding({ code: "ORIGINALITY_LOW", severity: "CRITICAL", overridable: true,
        message: "Originality is 58; this channel needs 70.", evidence: "stock share 72 %, template reuse 0.4",
        remediation: "Add your own input or voice, vary the pictures, or use less stock footage." }),
    ] }),
  audit("POLICY"),
]; // prettier-ignore

/** Every final check passed (Phase 11 step B). */
export const PASSED_AUDITS: PackagingOut["audits"] = (
  ["COPYRIGHT", "THUMBNAIL", "QUALITY", "CONTENT", "POLICY"] as const
).map((kind) => audit(kind)); // prettier-ignore

type AuditRowOut = components["schemas"]["AuditRowOut"];
type AuditDetailOut = components["schemas"]["AuditDetailOut"];

/** Page 29 sample (Phase 11 step C): the blocked project's latest checks. */
export function policyRows(audits: AuditOut[]): AuditRowOut[] {
  return audits.map((a) => ({
    id: a.id, project_id: PROJECT, project_title: "Why octopuses dream", project_state: "BLOCKED", channel_id: "ch-1",
    channel_name: "Deep Sea Notes", audit_type: a.kind, result: a.result, score: a.score, critical: a.critical,
    overridden: a.overridden, created_at: a.created_at,
  })); // prettier-ignore
}

export function policyDetail(a: AuditOut): AuditDetailOut {
  return {
    project_id: PROJECT, project_title: "Why octopuses dream", project_state: "BLOCKED",
    channel_name: "Deep Sea Notes", auditor_agent: AUDITOR[a.kind], report: a, min_reason: 20,
    accepted: a.override_reason ? { reason: a.override_reason, by: "Owner", created_at: NOW, carried: false } : null,
  }; // prettier-ignore
}

type ApprovalDetailOut = components["schemas"]["ApprovalDetailOut"];

/** Page 22 sample (Phase 11 step F): a package that passed every final check, waiting for the owner. */
export function approvalMock(): ApprovalDetailOut {
  return {
    approval: {
      id: "ap-1", subject_type: "UPLOAD_PACKAGE", subject_label: "Publish to YouTube", subject_id: "p-102",
      title: "How deep is the ocean, really?", channel_id: "ch-1", channel_name: "Deep Sea Notes",
      state: "PENDING", requested_at: NOW, expires_at: "2026-11-30T06:00:00Z", decided_at: null, comment: null,
    },
    subject_sha256: "a".repeat(64), project_state: "READY_FOR_APPROVAL",
    package: {
      format: "LONG", title: "How deep is the ocean, really? I measured it with my own data",
      description: "Three trenches, one map I drew myself, and the numbers behind them.\n\n0:00 Intro\n1:10 The trenches",
      tags: ["ocean", "science"], final_asset_id: null, final_url: null, duration_s: 486, thumbnail_id: null,
      thumbnail_url: null, made_for_kids: false, contains_synthetic_media: false,
      synthetic_reason: "Narration is my own voice; pictures are drawn.",
    },
    audits: (["COPYRIGHT", "THUMBNAIL", "QUALITY", "CONTENT", "POLICY"] as const).map((k) => audit(k)),
    stale: false, can_decide: true, why_not: null, decide_href: null, private_only: false, choices: null,
  }; // prettier-ignore
}

export function seoMock(projectId: string): SeoOut {
  return {
    project_id: projectId, project_state: "PACKAGING", format: "LONG", working_title: "Why octopuses dream",
    duration_s: 470, can_generate: true, why_not: null, editable: true, package: seoPackageMock(), versions: 1,
    disclosure: {
      recommended_value: false, owner_confirmed_value: null, confirmed_at: null, created_at: NOW,
      reasons: [
        { element: "Narration by a text-to-speech voice", realistic: false, trigger: false,
          rule_ref: "YouTube Help 14328491: a generic synthetic voice that depicts no real person" },
        { element: "Motion graphics, charts and on-screen text drawn by TubeForge", realistic: false,
          trigger: false, rule_ref: "YouTube Help 14328491: clearly unrealistic or animated content" },
      ],
    },
    limits: { title_max: 100, title_good: 70, description_max_bytes: 5000, tags_max_chars: 500,
              hashtags_good: 3, hashtags_max: 15, chapters_min: 3, chapter_min_s: 10 },
    job: null,
  }; // prettier-ignore
}

/** Page 17 checklist, worked out from the sample SEO state: thumbnails, captions and chapters are done. */
export function packagingMock(seo: SeoOut, audits: PackagingOut["audits"] = []): PackagingOut {
  const base = `/projects/${seo.project_id}`;
  const pkg = seo.package;
  const kids = pkg?.made_for_kids ?? null;
  const ai = seo.disclosure?.owner_confirmed_value ?? null;
  const title = pkg?.selected_title ?? "";
  const items: PackagingOut["items"] = [
    { code: "thumbnails", ok: true, detail: "3 of 3 thumbnails passed their checks.", link: `${base}/thumbnails` },
    { code: "thumbnail_chosen", ok: true, detail: "Chosen.", link: `${base}/thumbnails` },
    { code: "title", ok: Boolean(title) && title.length <= 100, detail: title ? `“${title}”` : "Choose one title.", link: `${base}/seo` },
    { code: "chapters", ok: true, detail: "Chapters are valid.", link: `${base}/seo` },
    { code: "captions", ok: true, detail: "In time with the voice.", link: `${base}/captions` },
    { code: "made_for_kids", ok: kids !== null, detail: kids === null ? "Not decided yet." : kids ? "Yes, made for kids." : "No, not made for kids.", link: `${base}/seo` },
    { code: "ai_label", ok: ai !== null, detail: ai === null ? `Not confirmed yet. TubeForge suggests: ${seo.disclosure?.recommended_value ? "show the label" : "no label"}. In the “AI-content label” card below, press Use this suggestion (or choose yourself), then Confirm.` : `${ai ? "Label" : "No label"}: ${seo.disclosure?.owner_reason ?? ""}`, link: `${base}/seo` },
  ]; // prettier-ignore
  const ready = items.every((i) => i.ok);
  const state = seo.project_state;
  return {
    project_id: seo.project_id, project_state: state, items, ready,
    can_submit: state === "PACKAGING" && ready,
    can_reopen: state === "QC_AUDIT" || state === "BLOCKED" || state === "READY_FOR_APPROVAL",
    note: state === "QC_AUDIT" ? "Sent to the final checks. Until they finish you can open it again."
      : state === "BLOCKED" ? "The final checks found problems (below). Open it again, fix them, and send it again."
      : state === "READY_FOR_APPROVAL" ? "Every final check passed. The video waits for your approval to publish." : null,
    audits, originality_score: audits.length > 0 ? (state === "BLOCKED" ? 58 : 76) : null, min_originality_score: 70,
  }; // prettier-ignore
}

/** Page 16 sample: a project at packaging with one batch of three variants. */
export function thumbnailsMock(projectId: string): ThumbnailsOut {
  return {
    project_id: projectId, project_state: "PACKAGING", format: "LONG", working_title: "Why octopuses dream",
    thumbnail_text: "Octopus dreams", can_generate: true, why_not: null, selected_id: null, job: null,
    thumbnails: [
      thumbMock(1, "Octopus dreams", "LEFT_TEXT", "#1B1F3B"),
      thumbMock(2, "Colours in sleep", "SPLIT", "#0E3B43"),
      thumbMock(3, "Do they dream?", "CENTER", "#3B1B2F", {
        source: "CODE", base: "PROCEDURAL", frame_time_s: null,
        checks: [...THUMB_PASS.filter((c) => c.code !== "SMALL_SIZE"),
          { code: "SMALL_SIZE", status: "WARN", detail: "Letters only 8.2 px tall on a phone list (9 px or more reads well): use fewer words." }],
      }),
    ],
  }; // prettier-ignore
}

function initial(): ContentState {
  const storyboard = storyboardMock(PROJECT);
  const project: ProjectOut = {
    id: PROJECT,
    channel_id: CHANNEL,
    idea_id: "i-3",
    parent_project_id: null,
    format: "LONG",
    state: "SCRIPT_REVIEW",
    resume_to_state: null,
    working_title: "Why octopuses dream",
    packaging_promise: {
      title_idea: "Why octopuses dream",
      thumbnail_text_idea: "THEY DREAM?",
      promise_statement: "What scientists saw when sleeping octopuses changed colour, and what it may mean.",
    },
    target_duration_s: 480,
    render_profile: { profile: "LONG_1080" },
    locked_script_version_id: null,
    originality_score: null,
    is_test: false,
    first: false,
    version: 1,
    created_at: NOW,
    updated_at: NOW,
    allowed_commands: ["approve-script", "request-script-changes", "redo-research", "pause", "cancel"],
    checks: [
      { code: "no_contradicted_claims", ok: true, message: null },
      { code: "owner_value_add", ok: false, message: "Add your own value: 0 of 1 owner fields filled." },
      { code: "duration_fits_format", ok: true, message: null },
    ],
  };
  const researchJob: JobProgressOut = {
    id: "jp-1",
    kind: "content.research",
    label: "Research",
    entity_type: "video_project",
    entity_id: "p-102",
    project_id: "p-102",
    status: "RUNNING",
    pct: 35,
    stage: "Reading articles (4 of 9)",
    message: null,
    hint: null,
    eta_s: 75,
    queued_at: NOW,
    started_at: NOW,
    updated_at: NOW,
    finished_at: null,
    link: "/projects/p-102/script",
  };
  const researching: ProjectOut = {
    ...project,
    id: "p-102",
    idea_id: null,
    state: "RESEARCHING",
    working_title: "Run a code assistant on your own PC",
    packaging_promise: null,
    allowed_commands: ["retry-research", "pause", "cancel"],
    checks: [],
    progress: researchJob,
  };
  const jobs: JobProgressOut[] = [
    {
      ...researchJob,
      id: "jp-2",
      kind: "content.ideas",
      label: "New ideas",
      entity_type: "channel",
      entity_id: CHANNEL,
      project_id: null,
      status: "QUEUED",
      pct: 0,
      stage: "Waiting for a free worker",
      eta_s: null,
      started_at: null,
      link: `/channels/${CHANNEL}/ideas`,
    },
  ];
  const version: VersionOut = {
    id: "sv-1",
    version: 1,
    author_type: "AGENT",
    author_id: "A11_SCRIPTWRITING",
    word_count: 1175,
    est_duration_s: 470,
    content_sha256: "a".repeat(64),
    locked: false,
    fact_check: "DONE",
    created_at: NOW,
    body: longScript,
    plain_text: "I gave five free AI note apps the same messy lecture notes for a week…",
    findings: [],
    hook_s: 12.4,
  };
  return {
    ideas: [
      idea({}),
      idea({
        id: "i-2",
        title: "How I budget as a student in 2026",
        state: "SHORTLISTED",
        source: "OWNER",
        duplicate: true,
        similarity_max: "0.91",
        similar_to_id: "i-9",
        similar_to_title: "My student budget for 2026, explained",
      }),
      idea({
        id: "i-3",
        title: "Why octopuses dream",
        state: "IN_PRODUCTION",
        calendar_date: "2026-11-20",
        project_id: PROJECT,
        format: "LONG",
      }),
    ],
    storyboard,
    tracks: [trackMock()],
    ambience: [ambienceMock()],
    projectLayers: null,
    soundStyle: null,
    projectMusic: null,
    profiles: [],
    narration: narrationMock(PROJECT),
    narrationRequests: [],
    thumbnails: thumbnailsMock(PROJECT),
    seo: seoMock(PROJECT),
    seoRequests: [],
    packagingRequests: [],
    policyAudits: BLOCKED_AUDITS,
    approvals: [approvalMock()],
    captions: captionsMock(PROJECT),
    captionRequests: [],
    thumbRequests: [],
    commandRequests: [],
    sceneRequests: [],
    stockReady: true,
    stockFills: 0,
    licensed: [
      {
        id: "as-clip-1", channel_id: CHANNEL, project_id: "p-101", kind: "VIDEO_CLIP",
        origin: "STOCK_MANUAL_IMPORT", mime_type: "video/mp4", size_bytes: 18_400_000, width: 1920, height: 1080,
        created_at: NOW, rights_basis: "STOCK_PAID_LICENCE", licence: "Storyblocks subscription licence",
        commercial_use_allowed: true, credit: null, source_url: "https://www.storyblocks.com",
        has_proof: false, download_url: null,
      },
    ], // prettier-ignore
    art: {
      channel_id: CHANNEL,
      channel_name: "Calm Science",
      blueprint: {
        strategy_id: "st-1",
        status: "APPROVED",
        palette: ["#0F172A", "#F8FAFC", "#22C55E", "#38BDF8"],
        default_tagline: "Calm science, explained in plain words",
      },
      logos: [],
      banners: [],
      chosen_logo: null,
      chosen_banner: null,
      watermark: null,
      job: null,
    },
    artRequests: [],
    watermarkUploads: [],
    bannerDesigns: [],
    artUploads: [],
    project,
    researching,
    jobs,
    versions: [version],
    briefs: [
      {
        id: "b-1",
        version: 1,
        status: "APPROVED",
        created_at: NOW,
        content: {
          summary:
            "Researchers filmed sleeping octopuses changing colour in patterns similar to awake hunting.",
          open_questions: ["No source says whether this is dreaming in the human sense."],
          claims: [
            { id: "c1", text: "Sleeping octopuses show active colour changes.", verdict: "SUPPORTED" },
          ],
        },
      },
    ],
    claims: [
      {
        id: "cl-1",
        subject_type: "RESEARCH_BRIEF",
        subject_id: "b-1",
        claim_text: "c1: Sleeping octopuses show active colour changes.",
        verdict: "SUPPORTED",
        explanation: "The source describes it.",
        sources: [
          { id: "d-1", url: "https://en.wikipedia.org/wiki/Octopus", title: "Octopus — Wikipedia (en)" },
        ],
        owner_override_reason: null,
        overridden_at: null,
      },
      {
        id: "cl-2",
        subject_type: "SCRIPT_VERSION",
        subject_id: "sv-1",
        claim_text: "All octopuses dream every night.",
        verdict: "CONTRADICTED",
        explanation: "The source only reports one species in a lab.",
        sources: [
          { id: "d-1", url: "https://en.wikipedia.org/wiki/Octopus", title: "Octopus — Wikipedia (en)" },
        ],
        owner_override_reason: null,
        overridden_at: null,
      },
    ],
    valueAdd: {
      own_opinion: null,
      own_experience: null,
      own_data: null,
      own_examples: null,
      owner_voice: "NONE",
      owner_footage: false,
      owner_photos: false,
      score: "0.00",
      filled_fields: [],
      min_chars: 30,
      updated_at: null,
    },
    replicate: {
      winners: [
        {
          youtube_video_id: "abcDEF12345",
          title: "My 30-day student budget",
          project_id: "p-9",
          first_day: "2026-11-02",
          views: 4820,
          multiple: 3.4,
          level: "OUTLIER",
        },
      ],
      variations: [
        idea({
          id: "i-4",
          title: "My student budget, one year later",
          source: "REPLICATE",
          variation_kind: "UPDATE",
          similarity_to_source: "0.48",
        }),
      ],
    },
    generated: 0,
    replicated: [],
    timeline: timelineMock(PROJECT),
    renders: rendersMock(PROJECT),
    timelineEdits: [],
    overrides: [],
    editors: editorsMock(),
    editSessions: [],
    returned: [],
    uploads: uploadsMock(),
    schedule: scheduleMock(),
    uploadRequests: [],
  };
}

type EditorOut = components["schemas"]["EditorOut"];
type EditSessionOut = components["schemas"]["EditSessionOut"];

function editor(code: string, name: string, extra: Partial<EditorOut> = {}): EditorOut {
  return {
    code,
    name,
    kind: "DESKTOP",
    supports_video: true,
    supports_thumbnail: false,
    launch_type: "EXE",
    exe_path: null,
    url: null,
    enabled: false,
    licence_notes: null,
    watermark_on_free_plan: false,
    custom: false,
    flagged_library: {},
    ...extra,
  };
}

/** External editors sample (Phase 9 step E, ADR-0021): all off until the owner turns one on. */
export function editorsMock(): EditorOut[] {
  return [
    editor("capcut", "CapCut", {
      licence_notes: "Library music and effects may not be licensed for monetised YouTube videos.",
      watermark_on_free_plan: false,
      flagged_library: {
        MUSIC: "CapCut library music",
        SOUND_EFFECT: "CapCut sound effects",
        EFFECT: "CapCut effects",
      },
    }),
    editor("canva", "Canva", {
      kind: "WEB",
      launch_type: "URL",
      url: "https://www.canva.com/",
      supports_thumbnail: true,
      flagged_library: { MUSIC: "Canva library music" },
    }),
    editor("inshot", "InShot", { kind: "MOBILE", launch_type: "MANUAL", watermark_on_free_plan: true }),
    editor("kdenlive", "Kdenlive", { licence_notes: "Open source and free; no watermark." }),
  ];
}

export function editSessionMock(
  projectId: string,
  ed: EditorOut,
  extra: Partial<EditSessionOut> = {},
): EditSessionOut {
  const folder = `D:\\YOUTUBE AUTOMATION SYSTEM SOFTWARE\\data\\handoff\\${projectId}\\s-1`;
  return {
    id: "s-1",
    project_id: projectId,
    subject: "VIDEO",
    state: "HANDED_OFF",
    editor: ed,
    handoff_path: folder,
    return_path: `${folder}\\return`,
    ready: true,
    files: [],
    has_proof: false,
    declaration: null,
    render_id: null,
    started_at: NOW,
    returned_at: null,
    ...extra,
  };
}

/** Video Studio sample (Phase 9 step D): a cut of three scenes, ready for review. */
export function timelineMock(projectId: string): TimelineOut {
  const scene = (position: number, kind: string, narration: string, start: number, dur: number) => ({
    clip_id: `clip-v-${String(position)}`,
    position,
    kind,
    start_s: start,
    duration_s: dur,
    shots: Math.max(1, Math.round(dur / 5)),
    transition: position === 1 ? "cut" : "fade",
    motion: kind === "picture" ? "zoom_in" : "none",
    overlay_text: position === 1 ? "THEY DREAM?" : "",
    narration,
    narration_clip_id: `clip-a-${String(position)}`,
    narration_s: dur - 0.4,
  });
  return {
    project_id: projectId,
    project_state: "ROUGH_CUT_REVIEW",
    format: "LONG",
    editable: true,
    current: {
      version: 2,
      duration_s: 31.5,
      note: "Assembled from the storyboard",
      created_by_type: "AGENT",
      created_by_id: "A16",
      content_sha256: "0".repeat(64),
      created_at: NOW,
    },
    timeline: { tracks: [{}, {}, {}, {}, { burn_in: true }] },
    scenes: [
      scene(1, "video", "Octopuses sleep, and sometimes their colours flicker.", 0, 9.5),
      scene(2, "picture", "Scientists filmed it in the lab.", 9.5, 10),
      scene(3, "picture", "Some think it is a kind of dream.", 19.5, 12),
    ],
    problems: [],
    job: null,
  };
}

function renderMock(projectId: string, kind: string, id: string, extra: Partial<RenderOut> = {}): RenderOut {
  return {
    id,
    project_id: projectId,
    project_title: "Why octopuses dream",
    kind,
    state: "SUCCEEDED",
    timeline_version: 2,
    width: kind === "PROXY" ? 960 : 1920,
    height: kind === "PROXY" ? 540 : 1080,
    attempt: 1,
    segments_done: 3,
    segments_total: 3,
    start_now: false,
    allowed_commands: [],
    error_detail: null,
    output_asset_id: `asset-${id}`,
    video_url: `/api/v1/assets/asset-${id}/download`,
    qc_report: null,
    quality: null,
    editor_name: null,
    is_master: kind === "FINAL",
    can_delete: false,
    delete_blocked: null,
    created_at: NOW,
    started_at: NOW,
    finished_at: NOW,
    ...extra,
  };
}

export function rendersMock(projectId: string): RenderOut[] {
  return [
    renderMock(projectId, "FINAL", "r-final", {
      state: "QC_FAILED",
      allowed_commands: ["retry"],
      quality: {
        report_id: "ar-1",
        result: "FAILED",
        score: 70,
        critical: false,
        created_at: NOW,
        can_override: true,
        override_blocked: null,
        overrides: [],
        findings: [
          {
            code: "SILENCE_GAP",
            severity: "WARNING",
            message: "There is a silent gap of 4.2 s that the cut did not plan.",
            evidence: "02:10.0–02:14.2",
            remediation: "Shorten the scene or add music under it, then render again.",
            auto_fixable: false,
            overridable: true,
          },
          {
            code: "FROZEN_PICTURE",
            severity: "WARNING",
            message: "The picture does not move for 3.6 s.",
            evidence: "04:01.0–04:04.6",
            remediation: "Give the picture a motion, or use a video clip.",
            auto_fixable: false,
            overridable: true,
          },
        ],
      },
    }),
    renderMock(projectId, "PROXY", "r-proxy", { can_delete: true }),
    renderMock(projectId, "PROXY", "r-next", {
      state: "QUEUED",
      allowed_commands: ["start-now", "cancel"],
      segments_done: 0,
      output_asset_id: null,
      video_url: null,
      started_at: null,
      finished_at: null,
      timeline_version: 3,
    }),
  ];
}

/** The list form of a script version (no body, text or findings). */
/** Mirror of tubeforge.content.scripts.open_owner_slots: [[OWNER: …]] places still empty. */
export function openOwnerSlots(body: Record<string, unknown>) {
  const b = body as {
    hook?: { text?: string };
    promise_delivery?: { text?: string };
    sections?: { text?: string }[];
    payoff?: string;
    cta?: string;
  };
  const fields: [string, string][] = [
    ["hook", b.hook?.text ?? ""],
    ["promise_delivery", b.promise_delivery?.text ?? ""],
    ...(b.sections ?? []).map((s, i): [string, string] => [`sections.${String(i)}`, s.text ?? ""]),
    ["payoff", b.payoff ?? ""],
    ["cta", b.cta ?? ""],
  ];
  return fields.flatMap(([field, text]) =>
    [...text.matchAll(/\[\[OWNER:[^\]]*\]\]/g)].map((m) => ({
      field,
      marker: m[0],
      prompt: m[0].slice("[[OWNER:".length, -2).trim(),
    })),
  );
}

export function versionSummary(v: VersionOut): VersionSummaryOut {
  return {
    id: v.id,
    version: v.version,
    author_type: v.author_type,
    author_id: v.author_id,
    word_count: v.word_count,
    est_duration_s: v.est_duration_s,
    content_sha256: v.content_sha256,
    locked: v.locked,
    fact_check: v.fact_check,
    created_at: v.created_at,
  };
}

export let content = initial();

export function resetContentApi(): void {
  content = initial();
}

const problem = (status: number, code: string, detail: string) =>
  HttpResponse.json(
    { title: code, status, code, detail },
    { status, headers: { "Content-Type": "application/problem+json" } },
  );

const STOCK_TERMS = [
  {
    name: "pexels" as const, label: "Pexels",
    terms: {
      licence_name: "Pexels License", licence_url: "https://www.pexels.com/license/",
      api_terms_url: "https://www.pexels.com/api/documentation/",
      summary: "Free to use, also commercially. Attribution is not required but appreciated.",
      not_allowed: ["Selling unaltered copies (for example as a poster or print)", "Putting it on other stock or wallpaper sites"],
      credit_line: "Photos and videos provided by Pexels", credit_url: "https://www.pexels.com",
    },
  },
  {
    name: "pixabay" as const, label: "Pixabay",
    terms: {
      licence_name: "Pixabay Content License", licence_url: "https://pixabay.com/service/license-summary/",
      api_terms_url: "https://pixabay.com/api/docs/",
      summary: "Free to use, also commercially. Attribution is not required.",
      not_allowed: ["Selling or sharing it unchanged, on its own (standalone)", "Bulk copying; training AI models with it"],
      credit_line: "Images and videos from Pixabay", credit_url: "https://pixabay.com",
    },
  },
]; // prettier-ignore

export const contentHandlers: HttpHandler[] = [
  http.get("/api/v1/uploads", () => HttpResponse.json({ items: content.uploads, next_cursor: null })),
  http.post("/api/v1/uploads/:id/retry-steps", ({ params }) => {
    content.uploadRequests.push({ kind: "retry", id: String(params.id), body: null });
    content.uploads = content.uploads.map((u) =>
      u.id === params.id
        ? {
            ...u,
            can_retry_steps: false,
            steps: (u.steps ?? []).map((st) =>
              st.state === "WAITING_CONSENT" ? { ...st, state: "RETRY" } : st,
            ),
          }
        : u,
    );
    return HttpResponse.json(
      content.uploads.find((u) => u.id === params.id),
      { status: 202 },
    );
  }),
  http.get("/api/v1/schedule", () => HttpResponse.json(content.schedule)),
  http.post("/api/v1/uploads/:id/reschedule", async ({ params, request }) => {
    const body = (await request.json()) as { publish_at: string };
    content.uploadRequests.push({ kind: "reschedule", id: String(params.id), body });
    if (new Date(body.publish_at).getTime() < Date.now() + 15 * 60 * 1000)
      return problem(409, "REFUSED_SCHEDULE", "The new time must be at least 15 minutes ahead.");
    content.schedule = content.schedule.map((r) =>
      r.upload_id === params.id ? { ...r, publish_at: body.publish_at } : r,
    );
    return HttpResponse.json(content.schedule.find((r) => r.upload_id === params.id));
  }),
  http.get("/api/v1/channels/:id/playlists", () =>
    HttpResponse.json([{ id: "PLsleep", title: "Sleep science", privacy_status: "public", item_count: 4 }]),
  ),
  http.get("/api/v1/projects/:id/captions", () => HttpResponse.json(content.captions)),
  http.post("/api/v1/projects/:id/captions/generate", async ({ request }) => {
    content.captionRequests.push({ kind: "generate", body: await request.json() });
    return HttpResponse.json({ job_id: 33 }, { status: 202 });
  }),
  http.put("/api/v1/captions/:cid", async ({ request }) => {
    const body = (await request.json()) as { base_version: number; cues: CueIO[] };
    content.captionRequests.push({ kind: "save", body });
    const current = content.captions.tracks[0];
    if (!current) return problem(409, "NOT_ALLOWED", "There are no captions yet.");
    if (body.base_version !== current.version)
      return problem(409, "NOT_ALLOWED", "A newer version was saved.");
    const errors = body.cues.flatMap((c, i) => {
      const prev = body.cues[i - 1];
      if (c.end_s <= c.start_s) return [{ field: `cue.${String(i + 1)}`, code: "TIMES", message: "The end must come after the start." }];
      if (prev && c.start_s < prev.end_s)
        return [{ field: `cue.${String(i + 1)}`, code: "OVERLAP", message: "This caption starts before the one above ends." }];
      return [];
    }); // prettier-ignore
    if (errors.length > 0)
      return HttpResponse.json(
        { title: "Fix these first", status: 422, code: "CAPTION_RULES", detail: errors[0]?.message, errors },
        { status: 422, headers: { "Content-Type": "application/problem+json" } },
      );
    const next = captionTrackMock(current.version + 1, {
      cues: body.cues, method: "OWNER_EDITED", owner_reviewed: true, issues: [],
      sync: { status: "PASS", tolerance_ms: 200, max_offset_ms: 80, checked: 3, failed: [] },
    }); // prettier-ignore
    content.captions = { ...content.captions, tracks: [next] };
    return HttpResponse.json(content.captions, { status: 201 });
  }),
  http.post("/api/v1/captions/:cid/review", async ({ request }) => {
    content.captionRequests.push({ kind: "review", body: await request.json() });
    const current = content.captions.tracks[0];
    if (!current) return problem(409, "NOT_ALLOWED", "There are no captions yet.");
    content.captions = { ...content.captions, tracks: [{ ...current, owner_reviewed: true }] };
    return HttpResponse.json(content.captions);
  }),
  http.get("/api/v1/projects/:id/seo", () => HttpResponse.json(content.seo)),
  http.post("/api/v1/projects/:id/seo/generate", async ({ request }) => {
    content.seoRequests.push({ kind: "generate", body: await request.json() });
    return HttpResponse.json({ job_id: 32 }, { status: 202 });
  }),
  http.put("/api/v1/projects/:id/seo", async ({ request }) => {
    const body = (await request.json()) as {
      base_version: number;
      selected_title: string | null;
      title_options: string[];
      description: string;
      tags: string[];
      hashtags: string[];
      chapters: { start_s: number; title: string }[];
    };
    content.seoRequests.push({ kind: "save", body });
    const current = content.seo.package;
    if (!current) return problem(409, "NOT_ALLOWED", "There is no title and description yet.");
    if (body.base_version !== current.version)
      return problem(409, "NOT_ALLOWED", "A newer version was saved.");
    const errors = [
      ...(body.selected_title && body.selected_title.length > 100
        ? [{ field: "title", code: "TOO_LONG", message: `${String(body.selected_title.length)} characters; YouTube allows 100.` }]
        : []),
      ...(body.chapters.length > 0 && body.chapters[0]?.start_s !== 0
        ? [{ field: "chapters", code: "NO_ZERO", message: "The first chapter must start at 0:00." }]
        : []),
    ]; // prettier-ignore
    if (errors.length > 0)
      return HttpResponse.json(
        { title: "Fix these first", status: 422, code: "SEO_RULES", detail: errors[0]?.message, errors },
        { status: 422, headers: { "Content-Type": "application/problem+json" } },
      );
    const next = seoPackageMock(current.version + 1, {
      ...body, created_by_type: "OWNER", made_by: "OWNER", issues: [], dropped: [],
      description_bytes: new TextEncoder().encode(body.description).length,
    }); // prettier-ignore
    content.seo = { ...content.seo, package: next, versions: content.seo.versions + 1 };
    return HttpResponse.json(content.seo, { status: 201 });
  }),
  http.post("/api/v1/projects/:id/seo/made-for-kids", async ({ request }) => {
    const body = (await request.json()) as { made_for_kids: boolean };
    content.packagingRequests.push({ kind: "kids", body });
    const pkg = content.seo.package;
    if (!pkg) return problem(409, "NOT_ALLOWED", "Make the title and description first.");
    content.seo = { ...content.seo, package: { ...pkg, made_for_kids: body.made_for_kids } };
    return HttpResponse.json(content.seo);
  }),
  http.get(
    "/api/v1/projects/:id/disclosure",
    () =>
    HttpResponse.json({
      project_id: content.seo.project_id, disclosure: content.seo.disclosure,
      reason_min: 10, override_reason_min: 20,
    }), // prettier-ignore
  ),
  http.post("/api/v1/projects/:id/disclosure/confirm", async ({ request }) => {
    const body = (await request.json()) as { value: boolean; reason: string };
    content.packagingRequests.push({ kind: "ai", body });
    const d = content.seo.disclosure;
    if (!d) return problem(409, "NOT_ALLOWED", "TubeForge has not checked the video for AI content yet.");
    if (body.reason.length < (d.recommended_value && !body.value ? 20 : 10))
      return problem(409, "NOT_ALLOWED", "Write a longer reason.");
    content.seo = {
      ...content.seo,
      disclosure: { ...d, owner_confirmed_value: body.value, owner_reason: body.reason, confirmed_at: NOW },
    };
    return HttpResponse.json(content.seo);
  }),
  http.get("/api/v1/projects/:id/packaging", () =>
    HttpResponse.json(
      packagingMock(
        content.seo,
        content.seo.project_state === "BLOCKED"
          ? BLOCKED_AUDITS
          : content.seo.project_state === "READY_FOR_APPROVAL"
            ? PASSED_AUDITS
            : [],
      ),
    ),
  ),
  http.post("/api/v1/projects/:id/packaging/submit", () => {
    content.packagingRequests.push({ kind: "submit", body: null });
    if (!packagingMock(content.seo).can_submit)
      return problem(409, "NOT_ALLOWED", "Finish the open items first.");
    content.seo = { ...content.seo, project_state: "QC_AUDIT", editable: false };
    return HttpResponse.json(packagingMock(content.seo));
  }),
  http.post("/api/v1/projects/:id/packaging/reopen", () => {
    content.packagingRequests.push({ kind: "reopen", body: null });
    if (!["QC_AUDIT", "BLOCKED", "READY_FOR_APPROVAL"].includes(content.seo.project_state))
      return problem(409, "NOT_ALLOWED", "Nothing to open again.");
    content.seo = { ...content.seo, project_state: "PACKAGING", editable: true };
    return HttpResponse.json(packagingMock(content.seo));
  }),
  http.get("/api/v1/approvals", ({ request }) => {
    const all = new URL(request.url).searchParams.get("state") === "ALL";
    const rows = content.approvals.filter((a) => all || a.approval.state === "PENDING");
    const pending = content.approvals.filter((a) => a.approval.state === "PENDING").length;
    return HttpResponse.json({ items: rows.map((a) => a.approval), next_cursor: null, pending });
  }),
  http.get("/api/v1/approvals/:aid", ({ params }) => {
    const a = content.approvals.find((x) => x.approval.id === params.aid);
    return a ? HttpResponse.json(a) : problem(404, "NOT_FOUND", "No such approval request.");
  }),
  http.post("/api/v1/approvals/:aid/decision", async ({ params, request }) => {
    const a = content.approvals.find((x) => x.approval.id === params.aid);
    if (!a) return problem(404, "NOT_FOUND", "No such approval request.");
    if (a.approval.state !== "PENDING") return problem(409, "NOT_PENDING", "Already decided.");
    const body = (await request.json()) as components["schemas"]["ApprovalDecisionIn"];
    if (body.decision === "APPROVE" && body.upload_choices?.made_for_kids !== a.package?.made_for_kids)
      return problem(409, "NOT_ALLOWED", "Made for kids differs from the package; change it in packaging.");
    const state = { APPROVE: "APPROVED", REQUEST_CHANGES: "CHANGES_REQUESTED", REJECT: "REJECTED" } as const;
    const next: ApprovalDetailOut = {
      ...a,
      approval: { ...a.approval, state: state[body.decision], decided_at: NOW, comment: body.comment ?? null },
      project_state: body.decision === "APPROVE" ? "APPROVED" : "PACKAGING",
      can_decide: false,
      choices: body.upload_choices
        ? { ...body.upload_choices, publish_at: body.upload_choices.publish_at ?? null,
            notify_subscribers: body.upload_choices.notify_subscribers ?? false }
        : null,
    }; // prettier-ignore
    content.approvals = content.approvals.map((x) => (x.approval.id === a.approval.id ? next : x));
    return HttpResponse.json(next);
  }),
  http.get("/api/v1/audits", ({ request }) => {
    const q = new URL(request.url).searchParams;
    const items = policyRows(content.policyAudits).filter(
      (r) => (!q.get("result") || r.result === q.get("result")) && (!q.get("audit_type") || r.audit_type === q.get("audit_type")),
    ); // prettier-ignore
    const overrides = content.policyAudits.filter((a) => a.overridden).length;
    const blocked = content.policyAudits.some((a) => a.result === "FAILED" && !a.overridden) ? 1 : 0;
    return HttpResponse.json({
      items,
      next_cursor: null,
      summary: { blocked, warnings_30d: 1, overrides_30d: overrides },
    });
  }),
  http.get("/api/v1/audit-reports/:rid", ({ params }) => {
    const a = content.policyAudits.find((x) => x.id === params.rid);
    return a ? HttpResponse.json(policyDetail(a)) : problem(404, "NOT_FOUND", "No such check.");
  }),
  http.post("/api/v1/audit-reports/:rid/override", async ({ params, request }) => {
    const { reason } = (await request.json()) as { reason: string };
    content.packagingRequests.push({ kind: "override", body: { id: params.rid, reason } });
    if (reason.trim().length < 20)
      return problem(400, "VALIDATION_ERROR", "Give a reason of at least 20 characters.");
    const a = content.policyAudits.find((x) => x.id === params.rid);
    if (!a?.can_override)
      return problem(409, "NOT_ALLOWED", a?.why_not_override ?? "This check cannot be accepted.");
    const next = { ...a, overridden: true, can_override: false, override_reason: reason.trim() };
    content.policyAudits = content.policyAudits.map((x) => (x.id === a.id ? next : x));
    return HttpResponse.json(policyDetail(next));
  }),
  http.get("/api/v1/projects/:id/thumbnails", () => HttpResponse.json(content.thumbnails)),
  http.post("/api/v1/projects/:id/thumbnails/generate", async ({ request }) => {
    content.thumbRequests.push({ kind: "generate", body: await request.json() });
    content.thumbnails = {
      ...content.thumbnails,
      job: {
        id: "jp-th",
        kind: "content.thumbnails",
        label: "Thumbnails",
        entity_type: "project",
        entity_id: content.thumbnails.project_id,
        project_id: content.thumbnails.project_id,
        status: "QUEUED",
        pct: 0,
        stage: "Waiting for a free worker",
        eta_s: null,
        message: null,
        queued_at: NOW,
        started_at: null,
        finished_at: null,
        updated_at: NOW,
        link: null,
      },
    };
    return HttpResponse.json({ job_id: 31 }, { status: 202 });
  }),
  http.post("/api/v1/projects/:id/thumbnails", ({ request }) => {
    const q = new URL(request.url).searchParams;
    if (q.get("confirm_owned") !== "true")
      return problem(422, "CONFIRM_OWNERSHIP", "Confirm that you made this picture or own the rights.");
    content.thumbRequests.push({ kind: "upload", body: Object.fromEntries(q.entries()) });
    const text = q.get("overlay_text") ?? "";
    const row = thumbMock(90 + content.thumbnails.thumbnails.length, text, "LEFT_TEXT", "#334155", {
      batch: Math.max(...content.thumbnails.thumbnails.map((x) => x.batch)) + 1,
      source: "OWNER", base: null, layout: null, frame_time_s: null, can_edit: false, honesty_check: "",
    }); // prettier-ignore
    content.thumbnails = { ...content.thumbnails, thumbnails: [row, ...content.thumbnails.thumbnails] };
    return HttpResponse.json(row, { status: 201 });
  }),
  http.post("/api/v1/thumbnails/:tid/edit", async ({ params, request }) => {
    const body = (await request.json()) as { overlay_text: string; layout: string };
    content.thumbRequests.push({ kind: "edit", body: { id: params.tid, ...body } });
    const src = content.thumbnails.thumbnails.find((x) => x.id === params.tid);
    if (!src) return problem(404, "NOT_FOUND", "No such thumbnail.");
    const row = { ...src, id: `${src.id}-e${String(content.thumbRequests.length)}`, source: "EDIT",
      overlay_text: body.overlay_text, layout: body.layout, selected: false,
      image_url: svg(1920, 1080, "#1B1F3B", body.overlay_text, 150) }; // prettier-ignore
    content.thumbnails = { ...content.thumbnails, thumbnails: [row, ...content.thumbnails.thumbnails] };
    return HttpResponse.json(row, { status: 201 });
  }),
  http.post("/api/v1/thumbnails/:tid/select", ({ params }) => {
    const pick = content.thumbnails.thumbnails.find((x) => x.id === params.tid);
    if (!pick) return problem(404, "NOT_FOUND", "No such thumbnail.");
    if (!pick.passed_checks) return problem(409, "CHECKS_FAILED", "A check failed.");
    content.thumbnails = {
      ...content.thumbnails,
      selected_id: pick.id,
      thumbnails: content.thumbnails.thumbnails.map((x) => ({ ...x, selected: x.id === pick.id })),
    };
    return HttpResponse.json({ ...pick, selected: true });
  }),
  http.get("/api/v1/channels/:id/ideas", ({ request }) => {
    const state = new URL(request.url).searchParams.get("state");
    return HttpResponse.json({
      items: content.ideas.filter((i) => !state || i.state === state),
      next_cursor: null,
    });
  }),
  http.post("/api/v1/channels/:id/ideas/generate", () => {
    content.generated += 1;
    return HttpResponse.json({ job_id: 21, status: "QUEUED" }, { status: 202 });
  }),
  http.post("/api/v1/channels/:id/ideas/replicate", async ({ request }) => {
    const body = (await request.json()) as { youtube_video_id: string; kind: string };
    if (!content.replicate.winners.some((w) => w.youtube_video_id === body.youtube_video_id))
      return problem(404, "NOT_FOUND", "That video is not one of this channel's own videos.");
    content.replicated.push(body);
    return HttpResponse.json({ job_id: 22, status: "QUEUED" }, { status: 202 });
  }),
  http.post("/api/v1/channels/:id/ideas", async ({ request }) => {
    const body = (await request.json()) as { title: string; angle: string; format: "LONG" | "SHORT" };
    if (/guarantee/i.test(body.title + body.angle))
      return problem(
        422,
        "FORBIDDEN_PHRASE",
        "“guaranteed” makes a promise TubeForge cannot keep. Please reword it.",
      );
    const created = idea({
      id: `i-${String(content.ideas.length + 10)}`,
      ...body,
      source: "OWNER",
      packaging_promise: null,
    });
    content.ideas = [created, ...content.ideas];
    return HttpResponse.json(created, { status: 201 });
  }),
  http.get("/api/v1/channels/:id/replicate", () => HttpResponse.json(content.replicate)),
  http.get("/api/v1/channels/:id/outliers", ({ params }) =>
    HttpResponse.json(outliersMock(String(params.id))),
  ),
  http.post("/api/v1/ideas/:id/commands/:cmd", async ({ params, request }) => {
    const body = (await request.json().catch(() => ({}))) as {
      date?: string | null;
      override_reason?: string | null;
    };
    const found = content.ideas.find((i) => i.id === params.id);
    if (!found) return problem(404, "NOT_FOUND", "No such idea.");
    if (
      params.cmd === "approve" &&
      found.duplicate &&
      !(body.override_reason && body.override_reason.length >= 20)
    )
      return problem(
        409,
        "GUARD_FAILED",
        "Too similar to an existing idea (0.91 ≥ 0.85); give a reason to override.",
      );
    const next: Record<string, IdeaOut["state"]> = {
      shortlist: "SHORTLISTED",
      schedule: "SCHEDULED",
      approve: "IN_PRODUCTION",
      discard: "DISCARDED",
    };
    const updated: IdeaOut = {
      ...found,
      state: next[String(params.cmd)] ?? found.state,
      calendar_date: params.cmd === "schedule" ? (body.date ?? null) : found.calendar_date,
      project_id: params.cmd === "approve" ? PROJECT : found.project_id,
    };
    content.ideas = content.ideas.map((i) => (i.id === found.id ? updated : i));
    const project_id = params.cmd === "approve" ? PROJECT : null;
    return HttpResponse.json(
      { idea: updated, transition_id: 1, project_id, job_ids: project_id ? [23] : [] },
      { status: project_id ? 202 : 200 },
    );
  }),
  http.get("/api/v1/calendar", () =>
    HttpResponse.json({
      items: content.ideas
        .filter((i) => i.calendar_date)
        .map((i) => ({
          id: i.id,
          date: i.calendar_date,
          channel_id: i.channel_id,
          title: i.title,
          format: i.format,
          state: i.state,
          project_id: i.project_id,
          project_state: i.project_id ? content.project.state : null,
        })),
    }),
  ),
  http.patch("/api/v1/calendar/items/:id", async ({ params, request }) => {
    const { date } = (await request.json()) as { date: string };
    content.ideas = content.ideas.map((i) => (i.id === params.id ? { ...i, calendar_date: date } : i));
    const it = content.ideas.find((i) => i.id === params.id);
    return HttpResponse.json({ ...it, date, project_state: null });
  }),
  http.get("/api/v1/projects", ({ request }) => {
    if (new URL(request.url).searchParams.get("state") === "CANCELLED") {
      // A cancelled video of another channel (owner report 2027-01-02: listed from every channel).
      const gone = (id: string) => ({
        ...content.researching,
        id,
        state: "CANCELLED",
        allowed_commands: ["reopen"],
      });
      const cancelled = content.commandRequests.some((r) => r.cmd === "reopen")
        ? []
        : [
            { ...gone("p-cancelled"), working_title: "Understanding RAG" },
            { ...gone("p-cancelled-2"), channel_id: "ch-other", working_title: "Cooking basics" },
          ];
      return HttpResponse.json({ items: cancelled, next_cursor: null });
    }
    return HttpResponse.json({ items: [content.project, content.researching], next_cursor: null });
  }),
  http.get("/api/v1/projects/:id/where", ({ params }) => HttpResponse.json(whereOut(String(params.id)))),
  http.get("/api/v1/projects/:id", ({ params }) =>
    HttpResponse.json(params.id === content.researching.id ? content.researching : content.project),
  ),
  http.get("/api/v1/channels/:id/channel-art", () => HttpResponse.json(content.art)),
  http.post("/api/v1/channels/:id/channel-art/generate", async ({ request }) => {
    const body = (await request.json()) as { tagline?: string | null; colours?: string[] | null };
    content.artRequests.push(body);
    const batch = (content.art.logos[0]?.batch ?? 0) + 1;
    content.art = withPicks({
      ...content.art,
      logos: [1, 2, 3].map((v) => art("LOGO", v, batch)),
      banners: [1, 2, 3].map((v) => art("BANNER", v, batch)),
    });
    return HttpResponse.json({ job_id: 7 }, { status: 202 });
  }),
  http.post("/api/v1/channels/:id/channel-art/:artId/choose", ({ params }) => {
    const pick = [...content.art.logos, ...content.art.banners].find((a) => a.id === params.artId);
    if (!pick) return problem(404, "NOT_FOUND", "No such logo or banner for this channel.");
    const mark = (list: ArtOut[]) =>
      list.map((a) => (a.role === pick.role ? { ...a, chosen: a.id === pick.id } : a));
    content.art = withPicks({
      ...content.art,
      logos: mark(content.art.logos),
      banners: mark(content.art.banners),
    });
    return HttpResponse.json(content.art);
  }),
  http.post("/api/v1/channels/:id/channel-art/design", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    if (!body.confirm)
      return problem(422, "CONFIRM_OWNERSHIP", "Tick the box to confirm you chose this photo.");
    content.bannerDesigns.push(body);
    const batch = (content.art.banners[0]?.batch ?? 0) + 1;
    const mine = { ...art("BANNER", 1, batch), style: `Your design · ${String(body.layout)}`, chosen: true };
    content.art = { ...content.art, banners: [mine], chosen_banner: mine };
    return HttpResponse.json({ job_id: 9 }, { status: 202 });
  }),
  http.post("/api/v1/channels/:id/channel-art/upload", ({ request }) => {
    const q = new URL(request.url).searchParams;
    const confirmed = q.get("confirm_rights") === "true";
    if (!confirmed)
      return problem(422, "CONFIRM_OWNERSHIP", "Tick the box to confirm you may use this design.");
    content.artUploads.push({ role: q.get("role") ?? "", confirmed, madeWith: q.get("made_with") ?? "" });
    return HttpResponse.json({ job_id: 10 }, { status: 202 });
  }),
  http.post("/api/v1/channels/:id/watermark", ({ request }) => {
    const confirmed = new URL(request.url).searchParams.get("confirm_owned") === "true";
    if (!confirmed)
      return problem(422, "CONFIRM_OWNERSHIP", "Only your own brand logo can become the watermark.");
    content.watermarkUploads.push({ type: request.headers.get("Content-Type") ?? "", confirmed });
    content.art = { ...content.art, watermark: art("WATERMARK", 1, 1) };
    return HttpResponse.json({ job_id: 8 }, { status: 202 });
  }),
  http.get("/api/v1/assets", () => {
    const items: AssetOut[] = [...content.art.logos, ...content.art.banners].map((a) => ({
      id: a.asset_id,
      channel_id: CHANNEL,
      project_id: null,
      kind: "IMAGE",
      origin: "PROCEDURAL",
      mime_type: "image/png",
      size_bytes: a.size_bytes,
      width: a.width,
      height: a.height,
      created_at: NOW,
      rights_basis: "SYSTEM_GENERATED",
      licence: a.licence,
      commercial_use_allowed: true,
      credit: null,
      source_url: null,
      has_proof: false,
      download_url: a.download_url,
    }));
    return HttpResponse.json({ items: [...items, ...content.licensed], next_cursor: null });
  }),
  http.post("/api/v1/assets/:id/licence-proof", ({ params }) => {
    const asset = content.licensed.find((a) => a.id === params.id);
    if (!asset) return problem(404, "NOT_FOUND", "No such file with a rights record.");
    asset.has_proof = true;
    return HttpResponse.json(asset);
  }),
  http.get("/api/v1/pipeline", ({ request }) =>
    HttpResponse.json(pipelineOut(new URL(request.url).searchParams.get("channel_id"))),
  ),
  http.get("/api/v1/projects/:id/timeline", ({ params }) =>
    HttpResponse.json({ ...content.timeline, project_id: String(params.id) }),
  ),
  http.post("/api/v1/projects/:id/timeline/edits", async ({ request }) => {
    const body = (await request.json()) as {
      base_version: number;
      ops: { op: string; burn_in?: boolean }[];
    };
    if (body.base_version !== content.timeline.current?.version)
      return problem(409, "VERSION_CONFLICT", "The cut changed meanwhile. Reload it first.");
    content.timelineEdits.push({ kind: "edits", body });
    const cur = content.timeline.current;
    const caps = body.ops.find((o) => o.op === "set_captions");
    const timeline = caps
      ? { tracks: [{}, {}, {}, {}, { burn_in: Boolean(caps.burn_in) }] }
      : content.timeline.timeline;
    if (cur)
      content.timeline = { ...content.timeline, timeline, current: { ...cur, version: cur.version + 1 } };
    return HttpResponse.json(content.timeline, { status: 201 });
  }),
  http.post("/api/v1/projects/:id/timeline/shots", async ({ request }) => {
    content.timelineEdits.push({ kind: "shots", body: await request.json() });
    return HttpResponse.json({ job_id: 32 }, { status: 202 });
  }),
  http.post("/api/v1/projects/:id/timeline/instruction", async ({ request }) => {
    content.timelineEdits.push({ kind: "instruction", body: await request.json() });
    return HttpResponse.json({ job_id: 31 }, { status: 202 });
  }),
  http.get("/api/v1/projects/:id/renders", () => HttpResponse.json(content.renders)),
  http.post("/api/v1/projects/:id/renders", async ({ params, request }) => {
    const body = (await request.json()) as { kind: string };
    const r = renderMock(String(params.id), body.kind, `r-${String(content.renders.length + 1)}`, {
      state: "QUEUED",
      allowed_commands: ["start-now", "cancel"],
      segments_done: 0,
      video_url: null,
    });
    content.renders = [r, ...content.renders];
    return HttpResponse.json(r, { status: 202 });
  }),
  http.get("/api/v1/renders", ({ request }) => {
    const active = new URL(request.url).searchParams.get("active") === "true";
    const busy = [
      "QUEUED",
      "WAITING_RESOURCES",
      "RUNNING",
      "SEGMENT_DONE",
      "CONCATENATING",
      "QC_CHECK",
      "RETRYING",
    ];
    return HttpResponse.json(
      active ? content.renders.filter((r) => busy.includes(r.state)) : content.renders,
    );
  }),
  http.post("/api/v1/renders/:id/commands/:cmd", ({ params }) => {
    const r = content.renders.find((x) => x.id === params.id);
    if (!r) return problem(404, "NOT_FOUND", "No such render.");
    const next: Partial<RenderOut> =
      params.cmd === "cancel"
        ? { state: "CANCELLED", allowed_commands: ["retry"] }
        : params.cmd === "start-now"
          ? { state: "RUNNING", start_now: true, allowed_commands: ["cancel"] }
          : { state: "QUEUED", allowed_commands: ["start-now", "cancel"] };
    content.renders = content.renders.map((x) => (x.id === r.id ? { ...x, ...next } : x));
    return HttpResponse.json({ ...r, ...next });
  }),
  http.delete("/api/v1/renders/:id", ({ params }) => {
    const r = content.renders.find((x) => x.id === params.id);
    if (!r) return problem(404, "NOT_FOUND", "No such render.");
    if (!r.can_delete) return problem(409, "NOT_DELETABLE", r.delete_blocked ?? "This render is kept.");
    content.renders = content.renders.filter((x) => x.id !== r.id);
    return HttpResponse.json({ id: r.id, freed_bytes: 42_000_000 });
  }),
  http.post("/api/v1/renders/:id/override", async ({ params, request }) => {
    const { reason } = (await request.json()) as { reason: string };
    if (reason.trim().length < 20)
      return problem(400, "VALIDATION_ERROR", "Give a reason of at least 20 characters.");
    content.overrides.push(reason);
    content.renders = content.renders.map((x) =>
      x.id === params.id && x.quality
        ? {
            ...x,
            state: "SUCCEEDED",
            quality: {
              ...x.quality,
              can_override: false,
              override_blocked: null,
              overrides: [{ id: "ov-1", reason, created_at: NOW }],
            },
          }
        : x,
    );
    content.project = { ...content.project, state: "PACKAGING", allowed_commands: ["pause", "cancel"] };
    return HttpResponse.json(content.renders.find((x) => x.id === params.id));
  }),
  http.get("/api/v1/external-editors", () => HttpResponse.json(content.editors)),
  http.patch("/api/v1/external-editors/:code", async ({ params, request }) => {
    const body = (await request.json()) as Partial<EditorOut>;
    const found = content.editors.find((e) => e.code === params.code);
    if (!found) return problem(404, "NOT_FOUND", "No such editor.");
    const next = { ...found, ...body };
    content.editors = content.editors.map((e) => (e.code === found.code ? next : e));
    return HttpResponse.json(next);
  }),
  http.post("/api/v1/external-editors", async ({ request }) => {
    const body = (await request.json()) as Partial<EditorOut> & { name: string };
    const next = editor(`custom:${body.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`, body.name, {
      ...body,
      enabled: true,
      custom: true,
    });
    content.editors = [...content.editors, next];
    return HttpResponse.json(next, { status: 201 });
  }),
  http.post("/api/v1/projects/:id/external-edit", async ({ params, request }) => {
    const { editor_code } = (await request.json()) as { editor_code: string };
    const ed = content.editors.find((e) => e.code === editor_code && e.enabled);
    if (!ed) return problem(409, "NOT_ALLOWED", "Enable it in Settings first.");
    const session = editSessionMock(String(params.id), ed);
    content.editSessions = [session];
    content.project = {
      ...content.project,
      state: "EXTERNAL_EDITING",
      allowed_commands: ["pause", "cancel"],
    };
    content.timeline = { ...content.timeline, project_state: "EXTERNAL_EDITING", editable: false };
    return HttpResponse.json(session, { status: 202 });
  }),
  http.get("/api/v1/external-edit-sessions", () => HttpResponse.json(content.editSessions)),
  http.put("/api/v1/external-edit-sessions/:sid/upload", ({ request }) => {
    const name = new URL(request.url).searchParams.get("name") ?? "edit.mp4";
    content.editSessions = content.editSessions.map((x) => ({
      ...x,
      files: [{ name, size_bytes: 52_000_000, modified_at: NOW, stable: true }],
    }));
    return HttpResponse.json(content.editSessions[0]);
  }),
  http.put("/api/v1/external-edit-sessions/:sid/proof", () => {
    content.editSessions = content.editSessions.map((x) => ({ ...x, has_proof: true }));
    return HttpResponse.json(content.editSessions[0]);
  }),
  http.post("/api/v1/external-edit-sessions/:sid/open", () => HttpResponse.json({ opened: false })),
  http.post("/api/v1/external-edit-sessions/:sid/return", async ({ request }) => {
    const body = (await request.json()) as {
      file_name: string;
      declaration: { app: string; assets: { kind: string; name: string }[] };
    };
    const s = content.editSessions[0];
    if (!s) return problem(404, "NOT_FOUND", "No such session.");
    const flagged = body.declaration.assets.filter((a) => a.kind in s.editor.flagged_library);
    if (flagged.length && !s.has_proof)
      return problem(
        409,
        "BLOCKED_LIBRARY_ITEM",
        `On a monetised channel these need licence proof: ${flagged.map((a) => a.name).join(", ")}.`,
      );
    content.returned.push(body);
    const r = renderMock(s.project_id, "FINAL", `r-ext-${String(content.returned.length)}`, {
      state: "QC_CHECK",
      editor_name: s.editor.name,
      is_master: false,
    });
    content.renders = [r, ...content.renders];
    content.editSessions = [{ ...s, state: "RETURNED", render_id: r.id }];
    content.project = { ...content.project, state: "RENDERING" };
    content.timeline = { ...content.timeline, project_state: "RENDERING", editable: false };
    return HttpResponse.json(r, { status: 202 });
  }),
  http.post("/api/v1/external-edit-sessions/:sid/cancel", () => {
    content.editSessions = content.editSessions.map((x) => ({ ...x, state: "CANCELLED" }));
    content.project = { ...content.project, state: "ROUGH_CUT_REVIEW" };
    content.timeline = { ...content.timeline, project_state: "ROUGH_CUT_REVIEW", editable: true };
    return HttpResponse.json(content.editSessions[0]);
  }),
  http.post("/api/v1/projects/:id/use-built-in-final", () => {
    content.renders = content.renders.map((x) => ({ ...x, is_master: x.kind === "FINAL" && !x.editor_name }));
    return HttpResponse.json(content.renders.find((x) => x.is_master));
  }),
  http.patch("/api/v1/projects/:id", async ({ request }) => {
    if (request.headers.get("If-Match") !== `"${content.project.version}"`)
      return problem(412, "VERSION_CONFLICT", "Reload and try again.");
    const body = (await request.json()) as Partial<ProjectOut>;
    const refusal = content.project.script_refusal;
    content.project = {
      ...content.project,
      ...body,
      version: content.project.version + 1,
      // like the API: a refusal counts as answered once the title or promise changed
      ...(refusal ? { script_refusal: { ...refusal, changed: true } } : {}),
    };
    return HttpResponse.json(content.project);
  }),
  // Do this video first (owner request 2027-01-02): one video at a time goes to the front.
  http.post("/api/v1/projects/:id/first", async ({ request }) => {
    const { first } = (await request.json()) as { first: boolean };
    content.project = { ...content.project, first };
    return HttpResponse.json({ project: content.project, jobs_first: first ? 3 : 0 });
  }),
  http.post("/api/v1/projects/:id/commands/:cmd", async ({ params, request }) => {
    const text = await request.text();
    content.commandRequests.push({
      cmd: String(params.cmd),
      body: text ? (JSON.parse(text) as unknown) : null,
    });
    const note = text ? (JSON.parse(text) as { note?: string }).note : undefined;
    if (params.cmd === "retry-script" && content.project.script_refusal?.changed === false && !note?.trim())
      return problem(409, "SCRIPT_REFUSED_UNCHANGED", "Change the title or promise, or type a note.");
    if (params.cmd === "redo-research") {
      content.project = {
        ...content.project,
        state: "RESEARCHING",
        allowed_commands: ["retry-research", "pause", "cancel"],
        checks: [],
      };
      return HttpResponse.json(
        { project: content.project, transition_id: 13, job_ids: [79] },
        { status: 202 },
      );
    }
    if (
      params.cmd === "choose-fix-path" ||
      params.cmd === "request-cut-changes" ||
      params.cmd === "reopen-cut"
    ) {
      content.project = {
        ...content.project,
        state: "ROUGH_CUT_REVIEW",
        allowed_commands: ["approve-cut", "request-cut-changes", "pause", "cancel"],
      };
      content.timeline = { ...content.timeline, project_state: "ROUGH_CUT_REVIEW", editable: true };
      return HttpResponse.json({ project: content.project, transition_id: 11, job_ids: [] });
    }
    if (params.cmd === "approve-cut") {
      content.project = {
        ...content.project,
        state: "RENDERING",
        allowed_commands: ["choose-fix-path", "pause", "cancel"],
      };
      content.timeline = { ...content.timeline, project_state: "RENDERING", editable: false };
      return HttpResponse.json({ project: content.project, transition_id: 12, job_ids: [] });
    }
    if (params.cmd === "finish-narration") {
      if (content.narration.missing > 0)
        return problem(409, "GUARD_FAILED", "Some scenes have no narration.");
      content.narration = { ...content.narration, project_state: "ASSEMBLY", editable: false };
      return HttpResponse.json({
        project: { ...content.project, state: "ASSEMBLY" },
        transition_id: 9,
        job_ids: [],
      });
    }
    if (params.cmd === "redo-voice") {
      content.narration = {
        ...content.narration,
        project_state: "VOICEOVER",
        editable: true,
        can_revoice: false,
      };
      return HttpResponse.json(
        { project: { ...content.project, state: "VOICEOVER" }, transition_id: 13, job_ids: [79] },
        { status: 202 },
      );
    }
    if (params.cmd === "retry-storyboard" || params.cmd === "retry-visuals" || params.cmd === "retry-voice")
      return HttpResponse.json(
        { project: content.project, transition_id: null, job_ids: [78] },
        { status: 202 },
      );
    if (params.cmd === "approve-script" && content.project.checks?.some((c) => !c.ok))
      return problem(409, "GUARD_FAILED", "Add your own value: 0 of 1 owner fields filled.");
    if (params.cmd === "approve-script") {
      content.project = {
        ...content.project,
        state: "STORYBOARDING",
        allowed_commands: ["pause", "cancel"],
        checks: [],
      };
      content.versions = content.versions.map((v, i) => (i === 0 ? { ...v, locked: true } : v));
    }
    return HttpResponse.json({ project: content.project, transition_id: 2, job_ids: [] });
  }),
  http.get("/api/v1/music", () => HttpResponse.json({ moods: MOOD_LIST, tracks: content.tracks })),
  http.post("/api/v1/music/beds", async ({ request }) => {
    content.narrationRequests.push({ kind: "bed", body: await request.json() });
    return HttpResponse.json({ job_id: 90, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  http.post("/api/v1/music", ({ request }) => {
    const q = new URL(request.url).searchParams;
    if (q.get("confirm") !== "true")
      return problem(422, "CONFIRM", "Tick the box to confirm where the music comes from.");
    const track = {
      ...trackMock(`mu-${String(content.tracks.length + 1)}`, q.get("title") ?? "Track"),
      source: q.get("source") ?? "OWN",
      attribution: q.get("attribution_text"),
    };
    content.tracks = [track, ...content.tracks];
    content.narrationRequests.push({ kind: "music", body: Object.fromEntries(q.entries()) });
    return HttpResponse.json(track, { status: 201 });
  }),
  http.get("/api/v1/ambience", () => HttpResponse.json({ sounds: SOUND_LIST, items: content.ambience })),
  http.post("/api/v1/ambience/make", async ({ request }) => {
    content.narrationRequests.push({ kind: "ambience", body: await request.json() });
    return HttpResponse.json({ job_id: 91, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  http.post("/api/v1/ambience", ({ request }) => {
    const q = new URL(request.url).searchParams;
    const item = {
      ...ambienceMock(`sfx-${content.ambience.length + 1}`, q.get("title") ?? "Sound", q.get("sound") ?? ""),
    };
    const added: AmbienceOut = {
      ...item,
      source: q.get("source") ?? "OWN",
      licence: "YouTube Audio Library (free for YouTube videos)",
      attribution: q.get("attribution_text"),
    };
    content.ambience = [added, ...content.ambience];
    content.narrationRequests.push({ kind: "ambience-import", body: Object.fromEntries(q.entries()) });
    return HttpResponse.json(added, { status: 201 });
  }),
  http.get("/api/v1/projects/:id/ambience", () => HttpResponse.json(projectAmbience())),
  http.put("/api/v1/projects/:id/ambience", async ({ request }) => {
    const body = (await request.json()) as { layers: ProjectLayer[] };
    content.projectLayers = body.layers;
    content.narrationRequests.push({ kind: "layers", body });
    return HttpResponse.json({ ...projectAmbience(), cut_version: 4 });
  }),
  http.get("/api/v1/channels/:id/sound-style", () =>
    HttpResponse.json({ style: content.soundStyle, suggested: SUGGESTED_STYLE }),
  ),
  http.put("/api/v1/channels/:id/sound-style", async ({ request }) => {
    const body = (await request.json()) as { style: SoundStyle | null };
    content.soundStyle = body.style;
    content.narrationRequests.push({ kind: "style", body });
    return HttpResponse.json({ style: content.soundStyle, suggested: SUGGESTED_STYLE });
  }),
  http.get("/api/v1/projects/:id/music", () =>
    HttpResponse.json({
      track: content.tracks.find((x) => x.id === content.projectMusic) ?? null,
      volume_db: -18,
    }),
  ),
  http.put("/api/v1/projects/:id/music", async ({ request }) => {
    const body = (await request.json()) as { asset_id: string | null };
    content.projectMusic = body.asset_id;
    return HttpResponse.json({
      track: content.tracks.find((x) => x.id === body.asset_id) ?? null,
      volume_db: -18,
    });
  }),
  http.get("/api/v1/voice-profiles", () => HttpResponse.json(content.profiles)),
  http.post("/api/v1/voice-profiles", () => {
    content.profiles = [{ ...voiceProfileMock(), samples: 0, sample_seconds: 0 }];
    content.narrationRequests.push({ kind: "profile", body: null });
    return HttpResponse.json(content.profiles[0], { status: 201 });
  }),
  http.post("/api/v1/voice-profiles/:id/recording-session", async ({ request }) => {
    const { purpose } = (await request.json()) as { purpose: "SAMPLE" | "CONSENT" };
    return HttpResponse.json({
      token: `tok-${purpose}`,
      prompt_text:
        purpose === "SAMPLE"
          ? "The morning light crept over the hills, and one by one the birds began to sing."
          : "I am the owner. This is my own voice, recorded live. My code is 4 7 1 9 2 0 3 8.",
      one_time_code: purpose === "CONSENT" ? "47192038" : null,
      expires_at: NOW,
    });
  }),
  http.post("/api/v1/voice-profiles/:id/commands/:cmd", ({ params }) => {
    const next: Record<string, VoiceProfileOut["state"]> = {
      "samples-done": "CONSENT_PENDING",
      disable: "DISABLED",
      enable: "READY",
      delete: "DELETED",
      "record-consent-again": "CONSENT_PENDING",
    };
    content.profiles = content.profiles
      .map((p) => ({ ...p, state: next[String(params.cmd)] ?? p.state }))
      .filter((p) => p.state !== "DELETED");
    content.narrationRequests.push({ kind: "profile-command", body: params.cmd });
    return HttpResponse.json(content.profiles[0] ?? voiceProfileMock("DELETED"));
  }),
  http.delete("/api/v1/voice-profiles/:id/samples/:asset", ({ params }) => {
    content.profiles = content.profiles.map((p) => ({
      ...p,
      recordings: p.recordings.filter((r) => r.id !== params.asset),
      samples: p.samples - 1,
    }));
    content.narrationRequests.push({ kind: "sample-removed", body: params.asset });
    return HttpResponse.json(content.profiles[0]);
  }),
  http.post("/api/v1/voice-profiles/:id/preview", async ({ request }) => {
    content.narrationRequests.push({ kind: "clone-preview", body: await request.json() });
    return HttpResponse.json({ job_id: "job-preview" }, { status: 202 });
  }),
  http.post("/api/v1/voice-profiles/:id/apply", async ({ request }) => {
    const body = (await request.json()) as { channel_ids: string[] };
    content.narrationRequests.push({ kind: "clone-apply", body });
    content.profiles = content.profiles.map((p) => ({
      ...p,
      channels: body.channel_ids.map((id) => ({ channel_id: id, title: "My channel" })),
    }));
    return HttpResponse.json(
      body.channel_ids.map((id) => ({
        channel_id: id,
        title: "My channel",
        applied: true,
        message: "Narrated in your voice.",
      })),
    );
  }),
  http.put("/api/v1/projects/:id/voice", async ({ request }) => {
    const body = (await request.json()) as { use: "CHANNEL" | "OWNER_CLONE" };
    content.narrationRequests.push({ kind: "video-voice", body });
    content.narration = { ...content.narration, video_voice: body.use };
    return HttpResponse.json(content.narration);
  }),
  http.get("/api/v1/projects/:id/narration", ({ params }) =>
    HttpResponse.json({ ...content.narration, project_id: String(params.id) }),
  ),
  http.put("/api/v1/channels/:id/voice", async ({ request }) => {
    const body = (await request.json()) as {
      source: "TTS" | "OWNER_RECORDING";
      voice_id?: string;
      speaking_rate: number;
    };
    content.narrationRequests.push({ kind: "voice", body });
    content.narration = {
      ...content.narration,
      voice: {
        ...content.narration.voice,
        source: body.source,
        voice_id: body.voice_id ?? null,
        speaking_rate: body.speaking_rate,
        saved: true,
      },
    };
    return HttpResponse.json(content.narration.voice);
  }),
  http.post("/api/v1/channels/:id/voice/preview", async ({ request }) => {
    content.narrationRequests.push({ kind: "preview", body: await request.json() });
    return HttpResponse.json({ job_id: 81, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  http.post("/api/v1/voices/:voiceId/listening-check", async ({ params, request }) => {
    const body = (await request.json()) as { accepted: boolean };
    content.narrationRequests.push({ kind: "check", body: { voice: params.voiceId, ...body } });
    const v = content.narration.voice.voices.find((x) => x.id === params.voiceId);
    return HttpResponse.json({ ...v, accepted: body.accepted });
  }),
  http.post("/api/v1/projects/:id/scenes/:sceneId/recording", async ({ params, request }) => {
    const bytes = new Uint8Array(await request.arrayBuffer());
    const riff = String.fromCharCode(...bytes.slice(0, 4));
    if (riff !== "RIFF") return problem(415, "UNSUPPORTED_TYPE", "Send the take as a WAV file.");
    content.narrationRequests.push({
      kind: "recording",
      body: { scene: params.sceneId, bytes: bytes.length },
    });
    content.narration = {
      ...content.narration,
      missing: 0,
      scenes: content.narration.scenes.map((sc) =>
        sc.scene_id === params.sceneId
          ? {
              ...sc,
              takes: [
                ...sc.takes.map((x) => ({ ...x, selected: false })),
                {
                  id: `take-${String(sc.position)}-own`,
                  take: sc.takes.length + 1,
                  source: "OWNER_RECORDING",
                  selected: true,
                  duration_s: 3.2,
                  audio_url: SILENT_WAV,
                  voice: null,
                  created_at: NOW,
                },
              ],
            }
          : sc,
      ),
    };
    return HttpResponse.json({ job_id: 82, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  http.post("/api/v1/narration/:takeId/select", ({ params }) => {
    content.narrationRequests.push({ kind: "select", body: params.takeId });
    let chosen: NarrationOut["scenes"][number]["takes"][number] | null = null;
    content.narration = {
      ...content.narration,
      scenes: content.narration.scenes.map((sc) => {
        if (!sc.takes.some((x) => x.id === params.takeId)) return sc;
        const takes = sc.takes.map((x) => ({ ...x, selected: x.id === params.takeId }));
        chosen = takes.find((x) => x.selected) ?? null;
        return { ...sc, takes };
      }),
    };
    return HttpResponse.json(chosen);
  }),
  http.get("/api/v1/projects/:id/storyboard", ({ params }) =>
    HttpResponse.json({ ...content.storyboard, project_id: String(params.id) }),
  ),
  http.put("/api/v1/projects/:id/storyboard", async ({ request }) => {
    const body = (await request.json()) as {
      based_on_version: number;
      scenes: { id: string; visual_instruction: string; on_screen_text: string | null; style: string }[];
    };
    if (body.based_on_version !== content.storyboard.version)
      return problem(412, "VERSION_CONFLICT", "Reload the latest storyboard first.");
    if (body.scenes.some((e) => /guarantee/i.test(e.on_screen_text ?? "")))
      return problem(422, "SCENE_INVALID", "On-screen text makes a promise TubeForge cannot keep.");
    const edits = new Map(body.scenes.map((e) => [e.id, e]));
    content.storyboard = {
      ...content.storyboard,
      version: (content.storyboard.version ?? 0) + 1,
      author_type: "OWNER",
      scenes: content.storyboard.scenes.map((s) => ({ ...s, ...(edits.get(s.id) ?? {}) })),
    };
    return HttpResponse.json(content.storyboard);
  }),
  http.post("/api/v1/projects/:id/scenes/:sceneId/media", ({ params, request }) => {
    const q = new URL(request.url).searchParams;
    if (q.get("confirm") !== "true")
      return problem(422, "SCENE_INVALID", "Tick the box to confirm where the file comes from.");
    content.sceneRequests.push({
      scene: String(params.sceneId),
      template_id: q.get("template_id") ?? "",
      params: Object.fromEntries(q.entries()),
    });
    return HttpResponse.json({ job_id: 91, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  // Phase 8 step D4: free stock (sample answers; previews are blank so the demo never contacts Pexels).
  http.get("/api/v1/stock/providers", () =>
    HttpResponse.json({
      free: STOCK_TERMS.map((x, i) => ({
        needs_key: true,
        key_url: x.name === "pexels" ? "https://www.pexels.com/api/" : "https://pixabay.com/api/docs/",
        kinds: ["photo", "video"],
        ...x,
        enabled: i === 0 && content.stockReady,
        has_key: i === 0 && content.stockReady,
      })),
      paid: [{ code: "shutterstock:stock", label: "Shutterstock", configured: false }],
    }),
  ),
  http.get("/api/v1/stock/search", ({ request }) => {
    const q = new URL(request.url).searchParams;
    const kind = (q.get("kind") ?? "photo") as "photo" | "video";
    const items = ["Desert dunes at dawn", "Rocks in golden light", "Night sky over the valley"].map(
      (d, i) => ({
        provider: "pexels" as const, kind, id: String(1000 + i), page_url: `https://www.pexels.com/photo/${1000 + i}/`,
        author: ["Joey Farina", "Ana Ruiz", "Sam Lee"][i] ?? "", author_url: null, preview_url: "",
        width: 1920, height: 1080, description: d, duration_s: kind === "video" ? 12 : null,
        credit: `${kind === "video" ? "Video" : "Photo"} by ${["Joey Farina", "Ana Ruiz", "Sam Lee"][i]} on Pexels`,
      }),
    ); // prettier-ignore
    return HttpResponse.json({
      provider: "pexels", kind, query: q.get("q") ?? "", page: Number(q.get("page") ?? 1), total: 3,
      cached: false, items, credit_line: "Photos and videos provided by Pexels", credit_url: "https://www.pexels.com",
    }); // prettier-ignore
  }),
  http.post("/api/v1/stock/:provider/connect", async ({ params, request }) => {
    const body = (await request.json()) as { secret: string };
    const term = STOCK_TERMS.find((x) => x.name === params.provider) ?? STOCK_TERMS[0];
    const working = body.secret.startsWith("good");
    if (working) content.stockReady = true;
    return HttpResponse.json({
      provider: { ...term, enabled: true, has_key: true, needs_key: true, key_url: "", kinds: ["photo", "video"] },
      working,
      message: working ? `${term?.label ?? ""} works: a test search found 8000 photos.` : "The provider refused the API key. Check the key in Providers.",
    }); // prettier-ignore
  }),
  http.post("/api/v1/projects/:id/stock-fill", () => {
    if (!content.stockReady) return problem(409, "STOCK_OFF", "Connect Pexels or Pixabay first.");
    content.stockFills += 1;
    return HttpResponse.json({ job_id: 93, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  http.post("/api/v1/projects/:id/scenes/:sceneId/stock", async ({ params, request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    if (body.confirm !== true)
      return problem(422, "SCENE_INVALID", "Tick the box to confirm you chose this item.");
    content.sceneRequests.push({
      scene: String(params.sceneId),
      template_id: String(body.template_id),
      params: body,
    });
    return HttpResponse.json({ job_id: 92, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  http.put("/api/v1/projects/:id/scenes/:sceneId/visual", async ({ params, request }) => {
    const body = (await request.json()) as { template_id: string; params: Record<string, unknown> };
    if (TEMPLATES.find((x) => x.id === body.template_id)?.needs_media)
      return problem(422, "SCENE_INVALID", "This template needs your own photo or clip.");
    content.sceneRequests.push({ scene: String(params.sceneId), ...body });
    const label = TEMPLATES.find((x) => x.id === body.template_id)?.label ?? null;
    content.storyboard = {
      ...content.storyboard,
      scenes: content.storyboard.scenes.map((s) =>
        s.id === params.sceneId
          ? {
              ...s,
              template_id: body.template_id,
              template_label: label,
              template_params: body.params,
              note: "chosen by you",
            }
          : s,
      ),
    };
    return HttpResponse.json({ job_id: 77, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  http.get("/api/v1/projects/:id/research", () => HttpResponse.json(content.briefs)),
  http.get("/api/v1/projects/:id/claims", () => HttpResponse.json(content.claims)),
  http.post("/api/v1/claims/:id/override", async ({ params, request }) => {
    const { reason } = (await request.json()) as { reason: string };
    content.claims = content.claims.map((c) =>
      c.id === params.id ? { ...c, owner_override_reason: reason, overridden_at: NOW } : c,
    );
    return HttpResponse.json(content.claims.find((c) => c.id === params.id));
  }),
  http.get("/api/v1/projects/:id/value-add", () => HttpResponse.json(content.valueAdd)),
  http.put("/api/v1/projects/:id/value-add", async ({ request }) => {
    const body = (await request.json()) as Partial<ValueAddOut>;
    const filled = (["own_experience", "own_opinion", "own_data", "own_examples"] as const).filter(
      (k) => (body[k] ?? "").length >= 30,
    );
    content.valueAdd = {
      ...content.valueAdd,
      ...body,
      filled_fields: filled,
      score: filled.length ? "25.00" : "0.00",
    };
    content.project = {
      ...content.project,
      checks: (content.project.checks ?? []).map((c) =>
        c.code === "owner_value_add"
          ? { ...c, ok: filled.length > 0, message: filled.length ? null : c.message }
          : c,
      ),
    };
    return HttpResponse.json(content.valueAdd);
  }),
  http.get("/api/v1/projects/:id/script/versions", () =>
    HttpResponse.json([...content.versions].sort((a, b) => b.version - a.version).map(versionSummary)),
  ),
  http.get("/api/v1/projects/:id/script/versions/:n", ({ params }) => {
    const v = content.versions.find((x) => x.version === Number(params.n));
    if (!v) return HttpResponse.json(v);
    const { _part_options: stored, ...body } = v.body as Record<string, unknown> & {
      _part_options?: Record<string, { kind: string; text: string }[]>;
    };
    const open = openOwnerSlots(body);
    const part_options = Object.fromEntries(
      Object.entries(stored ?? {}).filter(([m]) => open.some((o) => o.marker === m)),
    );
    return HttpResponse.json({ ...v, body, owner_slots: open, part_options });
  }),
  // Suggestions for one owner part: written at once here (the worker's A11 run in the real app).
  http.post("/api/v1/projects/:id/script/versions/:n/part-options", async ({ params, request }) => {
    const { marker } = (await request.json()) as { marker: string };
    const v = content.versions.find((x) => x.version === Number(params.n));
    if (!v || !openOwnerSlots(v.body).some((o) => o.marker === marker))
      return problem(409, "NOT_EDITABLE", "That part is not empty in this version.");
    const body = v.body as Record<string, unknown> & { _part_options?: Record<string, unknown> };
    v.body = {
      ...body,
      _part_options: {
        ...(body._part_options ?? {}),
        [marker]: [
          { kind: "FILL_IN", text: "I kept ___ because ___." },
          { kind: "QUESTION", text: "Which app would you keep?" },
          { kind: "NEUTRAL", text: "The app you keep is usually the one you open every day." },
        ],
      },
    };
    return HttpResponse.json({ job_id: 9, transition_id: null, status: "QUEUED" }, { status: 202 });
  }),
  http.post("/api/v1/projects/:id/script/versions", async ({ request }) => {
    const { body, based_on_version } = (await request.json()) as {
      body: Record<string, unknown>;
      based_on_version: number;
    };
    const latest = Math.max(...content.versions.map((v) => v.version));
    if (based_on_version !== latest)
      return problem(412, "VERSION_CONFLICT", `Version ${String(latest)} is the latest.`);
    const created: VersionOut = {
      ...(content.versions[0] as VersionOut),
      id: `sv-${String(latest + 1)}`,
      version: latest + 1,
      author_type: "OWNER",
      author_id: "owner",
      fact_check: "PENDING",
      body,
    };
    content.versions = [...content.versions, created];
    return HttpResponse.json({ ...created, owner_slots: openOwnerSlots(body) }, { status: 201 });
  }),
  http.get("/api/v1/projects/:id/script/diff", ({ request }) => {
    const q = new URL(request.url).searchParams;
    return HttpResponse.json({
      a: Number(q.get("a")),
      b: Number(q.get("b")),
      lines: ["--- v1", "+++ v2", "+A new line"],
    });
  }),
  http.post("/api/v1/projects/:id/script/regenerate", () =>
    HttpResponse.json({ job_id: 24, transition_id: 3, status: "QUEUED" }, { status: 202 }),
  ),
];
