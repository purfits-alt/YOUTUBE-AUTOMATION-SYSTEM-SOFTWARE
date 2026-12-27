/**
 * Answers for real pages whose data cannot exist in the e2e database (no worker runs there, so no
 * niche candidates, blueprints, trends or YouTube lookups are ever produced). Used by the
 * routes × states, axe and visual tests; the real flows are covered by the Python integration tests
 * and stateful.spec.ts. Shapes follow packages/shared/openapi.json.
 */
import {
  approvalMock,
  BLOCKED_AUDITS,
  captionsMock,
  content,
  editorsMock,
  narrationMock,
  packagingMock,
  pipelineOut,
  policyRows,
  rendersMock,
  scheduleMock,
  seoMock,
  storyboardMock,
  thumbnailsMock,
  timelineMock,
  uploadsMock,
  versionSummary,
} from "../../src/mocks/contentApi";

const NOW = "2026-11-10T06:00:00Z";

function stills() {
  return rendersMock("p-101").map((r) => ({ ...r, video_url: null }));
}
const FOOTER = "Estimates based on cited sources. Not a prediction of views, subscribers or earnings.";

const candidate = {
  id: "nc-1",
  report_id: "r-1",
  name: "Student budgets with real numbers",
  summary: "Explainers using the owner's own monthly budget.",
  language: "en",
  opportunity_score: "72.50",
  band: null,
  criteria: [
    {
      code: "AUDIENCE_DEMAND",
      value: 70,
      weight: 8,
      confidence: "MEDIUM",
      evidence: [
        {
          source_document_id: "d-1",
          url: "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/Budget/daily/2025111000/2026110900",
          title: "Pageviews · Budget · en.wikipedia",
          quote: "Average per day: 1200",
        },
      ],
      note: null,
    },
  ],
  originality_angles: ["Share your own budget"],
  inauthentic_risk: "MEDIUM",
  production_difficulty: "LOW",
  status: "SHORTLISTED",
  remarks: [
    { kind: "STRENGTH", code: "AUDIENCE_DEMAND", value: 70, confidence: "MEDIUM" },
    { kind: "WATCH", code: "PRODUCTION_FEASIBILITY", value: 90, confidence: "LOW" },
  ],
  footer: FOOTER,
};

const ideas = Array.from({ length: 50 }, (_, n) => ({
  title: `Idea number ${String(n + 1)}`,
  format: n % 3 === 0 ? "LONG" : "SHORT",
  pillar: "Budgeting basics",
  angle: "Own numbers",
}));

const strategy = {
  id: "st-1",
  niche_candidate_id: "nc-1",
  channel_id: null,
  version: 1,
  status: "PROPOSED",
  problems: [],
  approved_at: null,
  created_at: NOW,
  etag: "e1",
  blueprint: {
    schema_version: 1,
    niche: { candidate_id: "nc-1", name: "Student budgets with real numbers", language: "en" },
    name_ideas: Array.from({ length: 10 }, (_, n) => ({
      name: `Budget Lab ${String(n + 1)}`,
      reason: "Clear topic",
      availability_note: "Check availability on YouTube, social platforms and trademarks manually",
    })),
    description: "Real student budgets, explained simply.",
    brand: {
      tone: ["calm", "practical"],
      palette: [
        { hex: "#0F766E", role: "primary" },
        { hex: "#111827", role: "dark" },
        { hex: "#F9FAFB", role: "light" },
        { hex: "#FDE68A", role: "accent" },
      ],
      contrast_pair: { text: "#F9FAFB", background: "#111827", ratio: 17.74 },
      fonts: [{ family: "Inter", use: "BODY", licence: "OFL-1.1" }],
      logo_brief: "Piggy bank made of a grid.",
      banner_brief: "Teal banner with a budget sheet.",
    },
    positioning: "A student who shows their real budget, mistakes included.",
    target_audience: { description: "University students", needs: ["Simple budgets"] },
    pillars: [{ name: "Budgeting basics", description: "Basics" }],
    formats: [
      { name: "Walk-through", format: "LONG", description: "Screen recording", owner_role: "voice" },
      { name: "Tip", format: "SHORT", description: "One tip", owner_role: "voice" },
      { name: "Q&A", format: "LONG", description: "Questions", owner_role: "on-camera" },
    ],
    calendar_30d: [
      { day: 1, idea_ref: 1, format: "SHORT" },
      { day: 2, idea_ref: 0, format: "LONG" },
    ],
    ideas,
    growth_strategy: ["Answer common questions in Shorts and link the long explainer."],
    risks: [
      { risk: "Templated slideshows may look inauthentic", severity: "HIGH", mitigation: "Own narration" },
    ],
    footer: FOOTER,
  },
};

const trend = {
  id: "t-1",
  channel_id: null,
  topic: "Rent rises for students",
  summary: "Several sources report rent increases this week.",
  signal_strength: "2.40",
  confidence: "MEDIUM",
  detected_at: NOW,
  expires_at: "2026-11-17T06:00:00Z",
  status: "ACTIVE",
  sources: [],
};

const lookup = {
  id: "l-1",
  kind: "CHANNEL",
  query_key: "handle:@budgetbros",
  items: [
    {
      type: "channel",
      title: "Budget Bros",
      channel_id: "UCabcdefghijklmnopqrstuv",
      video_id: null,
      handle: "@budgetbros",
      channel_title: null,
      published_at: "2020-01-01T00:00:00Z",
      duration: null,
      description_excerpt: "Budget videos for students.",
      subscriber_count: 12000,
      video_count: 90,
      view_count: 1500000,
    },
  ],
  cached: true,
  fetched_at: NOW,
  expires_at: "2026-12-10T06:00:00Z",
  notice: "Public info about one channel or video — not combined with others. Kept for 30 days at most.",
};

/** page id → (API pathname → JSON body) for the success state. */
export const SUCCESS_FIXTURES: Record<string, Record<string, unknown>> = {
  niche: { "/api/v1/niches/candidates/nc-1": candidate, "/api/v1/strategies": [strategy] },
  branding: { "/api/v1/strategies/st-1": strategy, "/api/v1/niches/candidates/nc-1": candidate },
  trends: { "/api/v1/trends": [trend] },
  lookup: { "/api/v1/lookups/youtube": [lookup] },
  // Script Studio needs a project with research and a script; no worker writes them in e2e.
  script: {
    "/api/v1/projects/p-101": content.project,
    "/api/v1/projects/p-101/script/versions": content.versions.map(versionSummary),
    "/api/v1/projects/p-101/script/versions/1": content.versions[0],
    "/api/v1/projects/p-101/research": content.briefs,
    "/api/v1/projects/p-101/claims": content.claims,
    "/api/v1/projects/p-101/value-add": content.valueAdd,
  },
  // Scenes and their drawn pictures (Phase 8 step B): no worker cuts or draws them in e2e.
  storyboard: { "/api/v1/projects/p-101/storyboard": storyboardMock("p-101") },
  visuals: { "/api/v1/projects/p-101/storyboard": storyboardMock("p-101") },
  // Narration takes (Phase 8 step C): no worker speaks or cleans takes in e2e.
  voice: {
    "/api/v1/projects/p-101/narration": narrationMock("p-101"),
    "/api/v1/projects/p-101/music": { track: null, volume_db: -18 },
    // Sound studio and the channel's sound style (Phase 15S).
    "/api/v1/projects/p-101/ambience": { layers: [], chosen: false, cut_version: null, scenes: [] },
    "/api/v1/channels/ch-1/sound-style": {
      style: null,
      suggested: { mood: "CALM_DOCUMENTARY", ambience: [], scene_sounds: true },
    },
  },
  // A cut, its preview and a final that failed the quality check (Phase 9 step D): no worker
  // assembles or renders in e2e. No video files exist there, so the players are left out.
  studio: {
    "/api/v1/projects/p-101/timeline": timelineMock("p-101"),
    "/api/v1/projects/p-101/renders": stills(),
    // External editors (Phase 9 step E): one turned on, no hand-off open.
    "/api/v1/external-editors": editorsMock().map((e) => ({ ...e, enabled: e.code === "kdenlive" })),
    "/api/v1/external-edit-sessions": [],
    "/api/v1/projects/p-101": {
      ...content.project,
      state: "ROUGH_CUT_REVIEW",
      allowed_commands: ["approve-cut", "request-cut-changes", "pause", "cancel"],
    },
  },
  renders: { "/api/v1/renders": stills() },
  // Phase 12: no real upload happens in e2e (only the owner's demo uploads, to the test channel).
  uploads: { "/api/v1/uploads": { items: uploadsMock(), next_cursor: null } },
  schedule: { "/api/v1/schedule": scheduleMock() },
  // A package waiting for the owner (Phase 11 step F): no auditor passes one in e2e.
  approvals: {
    "/api/v1/approvals": { items: [approvalMock().approval], next_cursor: null, pending: 1 },
    "/api/v1/approvals/ap-1": approvalMock(),
    // The sample approval's channel is not a real one, so its playlists (Phase 12) come from here too.
    "/api/v1/channels/ch-1/playlists": [
      { id: "PLsleep", title: "Sleep science", privacy_status: "public", item_count: 4 },
    ],
  },
  // The final checks of a blocked video (Phase 11 step C): no auditor runs in e2e.
  policy: {
    "/api/v1/audits": {
      items: policyRows(BLOCKED_AUDITS),
      next_cursor: null,
      summary: { blocked: 1, warnings_30d: 1, overrides_30d: 0 },
    },
  },
  // Three checked variants (Phase 10 step A): no worker renders a final or draws thumbnails in e2e.
  thumbnails: { "/api/v1/projects/p-101/thumbnails": thumbnailsMock("p-101") },
  // A19's package and the AI-label assessment (Phase 10 step B): no worker writes them in e2e.
  seo: {
    "/api/v1/projects/p-101/seo": seoMock("p-101"),
    "/api/v1/projects/p-101/packaging": packagingMock(seoMock("p-101")),
  },
  // A20's captions with their sync check (Phase 10 step C): no worker times them in e2e.
  captions: { "/api/v1/projects/p-101/captions": captionsMock("p-101") },
  // One drawn logo with its rights record (Phase 8): the e2e database has no worker to draw it.
  assets: {
    "/api/v1/assets": {
      items: [
        {
          id: "as-1",
          channel_id: "ch-1",
          project_id: null,
          kind: "IMAGE",
          origin: "PROCEDURAL",
          mime_type: "image/png",
          size_bytes: 48000,
          width: 800,
          height: 800,
          created_at: NOW,
          rights_basis: "SYSTEM_GENERATED",
          licence: "Drawn by TubeForge from your blueprint; font Source Sans Pro (SIL OFL 1.1)",
          commercial_use_allowed: true,
          download_url: null,
        },
      ],
      next_cursor: null,
    },
  },
  // A video being researched (live %) and one waiting for the owner (ADR-0031).
  pipeline: { "/api/v1/pipeline": pipelineOut() },
};
