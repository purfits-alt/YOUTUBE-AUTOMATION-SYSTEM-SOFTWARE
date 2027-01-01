/**
 * Unit tests (Vitest + msw/node) and the public demo build (`build:demo`, mocks/demo.ts): imitates the
 * real endpoints so components can run without a server. The normal build talks to the real backend.
 * Contract tests (Python + Playwright e2e) cover the real implementation.
 */
import { http, HttpResponse, type HttpHandler } from "msw";
import type {
  AgentOut,
  AgentRunOut,
  BackupsOut,
  ChannelOut,
  Controls,
  Me,
  NotificationOut,
  NotifyChannelOut,
  NotifyDeliveryOut,
  NotifyGmailOut,
  NotifySettingsOut,
  OAuthClientOut,
  PostureOut,
  Problem,
  ProviderOut,
  Schemas,
  SettingsOut,
  StepOut,
  UploadJobOut,
} from "../lib/api/client";

type AnalyticsOut = Schemas["AnalyticsOut"];
type GrowthOut = Schemas["GrowthOut"];
type CommentItem = Schemas["CommentSuggestionOut"];
type CommentsOut = Schemas["CommentsOut"];
type GrowthSuggestionOut = Schemas["GrowthSuggestionOut"];
type UsersOut = Schemas["TeamOut"];
type UserOut = Schemas["TeamMemberOut"];
type TeamStatusOut = Schemas["TeamStatusOut"];

/** The owner's PC (Admin edition): open, nothing to paste. */
export const ADMIN_PC: TeamStatusOut = {
  edition: "admin",
  licensed: true,
  pc_code: null,
  code: null,
  message: null,
  licence: null,
  has_account: false,
};
/** An Admin-edition copy without the owner's Admin key (owner, 2026-12-27). */
export const FOREIGN_ADMIN_PC: TeamStatusOut = {
  ...ADMIN_PC,
  licensed: false,
  code: "NOT_THE_ADMIN_PC",
  message: "This copy of TubeForge is not the owner's Admin PC (its Admin key is 0000-1111-2222-3333).",
};
/** A new Admin PC (C3, D-18) before the owner's Admin licence: locked, shows its code. */
export const NEW_ADMIN_PC: TeamStatusOut = {
  ...ADMIN_PC,
  licensed: false,
  pc_code: "QX7KM-M3YL3-4YAQJ-7IHK2",
  code: "NO_ADMIN_KEY",
  message: "This PC is not the owner's Admin PC. A new, separate Admin PC opens with an Admin licence.",
};
/** A worker PC (Team edition) before its licence (Phase 15T T2). */
export const LOCKED_PC: TeamStatusOut = {
  edition: "team",
  licensed: false,
  pc_code: "BIWKM-M3YL3-4YAQJ-7IHK2",
  code: "LICENCE_REQUIRED",
  message: "This PC has no licence yet. Send this PC's code to your Admin and paste the licence they send.",
  licence: null,
  has_account: false,
};

/** A team member (Phase 15T T1): only the pages and parts of Settings their role allows. */
export const AUTHOR_ME: Me = {
  user: {
    id: "u-2",
    email: "author@example.com",
    display_name: "Aisha",
    timezone: "Asia/Karachi",
    mfa_enabled: false,
  },
  roles: ["AUTHOR"],
  permissions: ["dashboard.view", "channel.view", "content.view", "content.edit", "emergency.activate"],
  mfa_enabled: false,
  mfa_passed: true,
  reauth_valid_until: null,
};

export function usersMock(): UsersOut {
  const admin: UserOut = {
    id: "u-1",
    email: "owner@example.com",
    display_name: "Owner",
    role: "OWNER",
    admin: true,
    channels: [],
    two_step: true,
    last_login_at: "2026-12-27T07:00:00Z",
    created_at: "2026-11-08T09:00:00Z",
  };
  return {
    items: [admin],
    channels: [
      { id: "ch-1", name: "Calm Science" },
      { id: "ch-2", name: "Rainforest Wildlife" },
    ],
    admin_key: "4F2A-91C0-7D3B-E6A8",
    roles: [
      {
        name: "OWNER",
        description: "Admin: all permissions and every channel",
        permissions: [],
        team: false,
      },
      { name: "EDITOR", description: "Makes, approves and publishes", permissions: [], team: true },
      { name: "AUTHOR", description: "Makes videos and adds channels", permissions: [], team: true },
      { name: "SUBSCRIBER", description: "Makes videos on given channels", permissions: [], team: true },
    ],
  };
}

const OWNER: Me = {
  user: {
    id: "u-1",
    email: "owner@example.com",
    display_name: "Owner",
    timezone: "Asia/Karachi",
    mfa_enabled: false,
  },
  roles: ["OWNER"],
  permissions: [
    "dashboard.view",
    "emergency.activate",
    "emergency.clear",
    "publishing.control",
    "security.view",
    "settings.manage",
  ],
  mfa_enabled: false,
  mfa_passed: true,
  reauth_valid_until: null,
};

/** A made-up master-key fingerprint (16 hex digits) for the Backups card. */
const DATA_BACKUPS = "D:\\YOUTUBE AUTOMATION SYSTEM SOFTWARE\\data\\backups";
const SAMPLE_PRINT = "a1b2c3d4" + "e5f60718";

interface State {
  agents: AgentOut[];
  runs: AgentRunOut[];
  providers: ProviderOut[];
  channels: ChannelOut[];
  steps: StepOut[];
  clients: OAuthClientOut[];
  notifications: NotificationOut[];
  upload: UploadJobOut | null;
  uploadPolls: number;
  signedIn: boolean;
  me: Me;
  users: UsersOut;
  userRequests: unknown[];
  team: TeamStatusOut;
  brand: Schemas["BrandOut"];
  adminLicences: Schemas["AdminLicencesOut"];
  invitations: Schemas["InvitationsOut"];
  teamHub: Schemas["HubSettingsOut"];
  /** Phase 15T T5: this member PC's client portal, and the Admin's channel requests. */
  myPortal: Schemas["MyPortalOut"];
  portalRequests: Schemas["PortalChannelOut"][];
  controls: Controls;
  reauthUntil: number;
  settings: SettingsOut;
  /** Analytics Dashboard (Phase 13 B): what the channel's analytics answer looks like. */
  analytics: "ready" | "permission" | "notConnected" | "empty";
  analyticsRefreshes: number;
  /** Growth & Optimization Center (Phase 13 C): what the suggestions answer looks like. */
  growth: "ready" | "permission" | "notReady";
  growthItems: GrowthSuggestionOut[];
  growthRuns: number;
  /** Comment Assistant (Phase 13 D): switched on, permission, waiting suggestions. */
  comments: "on" | "off" | "permission";
  commentItems: CommentItem[];
  /** Notification Center (Phase 14): channels, event matrix, quiet hours and the delivery log. */
  notify: NotifySettingsOut;
  /** Gmail alerts (ADR-0053): the Gmail-only Google client and the connected accounts. */
  gmail: NotifyGmailOut;
  backups: BackupsOut;
  deliveries: NotifyDeliveryOut[];
  commentRuns: number;
}

export function testSettings(): SettingsOut {
  return initial().settings;
}

const STEP_CODES: StepOut["step_code"][] = [
  "CREATE_GOOGLE_ACCOUNT",
  "CREATE_CHANNEL",
  "VERIFY_PHONE",
  "BRAND_CHANNEL",
  "CREATE_GCP_PROJECT",
  "ENABLE_APIS",
  "CONSENT_SCREEN",
  "OAUTH_CLIENT",
  "PRIVACY_POLICY",
  "CONNECT",
  "TEST_UPLOAD",
];

export function testChannel(overrides: Partial<ChannelOut> = {}): ChannelOut {
  return {
    id: "ch-1",
    name: "Calm Science",
    state: "CONNECTED",
    youtube_channel_id: "UC" + "a".repeat(22),
    youtube_handle: "@calmscience",
    content_language: "en",
    audience_timezone: "UTC",
    operating_mode: "MANUAL",
    private_only_mode: true,
    is_test_channel: true,
    is_monetised: false,
    local_only: false,
    successful_private_test_uploads: 0,
    privacy_policy_url: null,
    oauth_status: "ACTIVE",
    oauth_expiring_soon: false,
    version: 1,
    created_at: "2026-11-08T00:00:00Z",
    updated_at: "2026-11-08T00:00:00Z",
    ...overrides,
  };
}

export function testAgent(overrides: Partial<AgentOut> = {}): AgentOut {
  return {
    agent_code: "T00_HELLO",
    name: "Hello test agent",
    kind: "TEST",
    is_auditor: false,
    enabled: true,
    paused: false,
    runnable: true,
    version: "1.0.0",
    prompt_version: "v1.0",
    provider_chain: ["gemini:gemini-3.5-flash-lite", "ollama:qwen2.5:1.5b"],
    default_chain: ["gemini:gemini-3.5-flash-lite", "groq:openai/gpt-oss-20b", "ollama:qwen2.5:1.5b"],
    limits: { calls_per_day: 20, tokens_per_day: 20000, max_runtime_s: 60 },
    updated_at: "2026-11-09T00:00:00Z",
    etag: "e1",
    stats_24h: { runs: 0, success_pct: null, p50_ms: null, tokens: 0 },
    ...overrides,
  };
}

export function testProvider(overrides: Partial<ProviderOut> = {}): ProviderOut {
  return {
    code: "gemini:gemini-3.5-flash-lite",
    family: "gemini",
    capability: "LLM",
    tier: "F",
    enabled: true,
    paid_activation_step: 0,
    licence: "Gemini API terms",
    licence_url: null,
    commercial_use: "YES",
    data_use_training: true,
    published_limits: { placeholder: true },
    limits: [{ metric: "REQUESTS", period: "DAY", limit_value: 200 }],
    has_key: false,
    needs_key: true,
    available: true,
    verified_at: "2026-11-09",
    verified_url: "https://ai.google.dev/gemini-api/docs/pricing",
    reverify_due: false,
    notes: null,
    ...overrides,
  };
}

function initial(): State {
  return {
    agents: [
      testAgent(),
      testAgent({
        agent_code: "A32_COST_MONITOR",
        name: "Cost monitor",
        kind: "DETERMINISTIC",
        is_auditor: true,
        runnable: false,
        provider_chain: [],
        etag: "e2",
      }),
    ],
    runs: [],
    providers: [
      testProvider(),
      testProvider({
        code: "ollama:qwen2.5:1.5b",
        family: "ollama",
        tier: "L",
        has_key: true,
        needs_key: false,
        data_use_training: false,
        limits: [],
      }),
      testProvider({
        code: "gemini:gemini-3.1-pro-preview",
        tier: "P",
        enabled: false,
        notes: "Paid.",
        limits: [],
      }),
    ],
    channels: [testChannel()],
    steps: STEP_CODES.map((code) => ({
      step_code: code,
      status: code === "CONNECT" ? "DONE" : "TODO",
      completed_at: null,
      notes: null,
      system: code === "CONNECT" || code === "TEST_UPLOAD",
    })),
    clients: [],
    notifications: [
      {
        id: "n-1",
        channel_id: "ch-1",
        event_type: "oauth.expiring",
        severity: "CRITICAL",
        title: "YouTube needs you to sign in again",
        body: "Calm Science: access to YouTube stopped working.",
        link: "/channels/ch-1/onboarding",
        created_at: "2026-11-08T09:00:00Z",
        read_at: null,
      },
    ],
    upload: null,
    uploadPolls: 0,
    signedIn: true,
    me: OWNER,
    users: usersMock(),
    userRequests: [],
    team: ADMIN_PC,
    brand: { name: null, has_logo: false, logo_type: null, editable: true },
    adminLicences: { owner_pc: true, this_pc: null, items: [] },
    invitations: { items: [], sender: "owner@gmail.com", sender_problem: null },
    teamHub: {
      enabled: false,
      address: null,
      detected: "100.101.102.103",
      port: 8766,
      message: "The Team hub is off (Settings › Team hub). Nothing to start.",
    },
    myPortal: { linked: true, channels: [] },
    portalRequests: [],
    controls: {
      emergency_stop: { active: false, reason: null, since: null, by: null },
      publishing_kill_switch: false,
      kill_switches: [],
    },
    reauthUntil: 0,
    analytics: "ready",
    analyticsRefreshes: 0,
    growth: "ready",
    growthItems: growthSuggestionsMock(),
    growthRuns: 0,
    comments: "on",
    commentItems: commentSuggestionsMock(),
    notify: notifySettingsMock(),
    gmail: gmailMock(),
    backups: backupsMock(),
    deliveries: [],
    commentRuns: 0,
    settings: {
      night_render_start: "01:00",
      night_render_end: "07:00",
      quiet_hours_start: "23:00",
      quiet_hours_end: "08:00",
      owner_timezone: "Asia/Karachi",
      disk_budget_gb: 200,
      settings: {},
      version: 1,
      updated_at: "2026-11-08T00:00:00Z",
    },
  };
}

let state = initial();

/** Requests the Users card sent (Phase 15T T1 tests). */
export function userRequests(): unknown[] {
  return state.userRequests;
}

export function resetTestApi(overrides: Partial<State> = {}): void {
  state = { ...initial(), ...overrides };
}

function problem(status: number, code: string, title: string, detail: string) {
  const body: Problem = { title, status, code, detail, request_id: "req-test" };
  return HttpResponse.json(body, { status, headers: { "Content-Type": "application/problem+json" } });
}

const posture: PostureOut = {
  security: {
    generated_at: "2026-11-08T02:10:00Z",
    worst: "WARN",
    checks: [
      { code: "TOTP", status: "OK", title: "Two-factor sign-in", detail: "On for every owner.", fix: "" },
      {
        code: "KEYRING",
        status: "OK",
        title: "Master key",
        detail: "Readable in Windows Credential Manager.",
        fix: "",
      },
      {
        code: "BACKUPS",
        status: "INFO",
        title: "Backups",
        detail: "No backup yet. The backup command comes in Phase 15.",
        fix: "",
      },
      {
        code: "WINDOWS",
        status: "WARN",
        title: "Windows",
        detail: "Windows 10 gets security updates only with Extended Security Updates.",
        fix: "Turn on Extended Security Updates, or move to Windows 11.",
      },
    ],
  },
  system: {
    generated_at: "2026-11-08T09:20:00Z",
    agents_checked: 6,
    jobs_running: 1,
    chain_ok: true,
    chain_checked: 2,
    anomalies: [],
  },
};

/** Sample A27 suggestions (Phase 13 C): a retention dip against a re-hook, and a topic with an idea. */
export function growthSuggestionsMock(): GrowthSuggestionOut[] {
  const base = {
    experiment: null,
    idea: null,
    idea_id: null,
    project_id: null,
    state: "NEW" as const,
    created_at: "2026-12-14T11:20:00Z",
    decided_at: null,
  };
  return [
    {
      ...base,
      id: "gs-1",
      kind: "HOOK",
      suggestion:
        "Move the first re-hook earlier: viewers leave around 31% of the morning-routine video, just before it.",
      evidence: [
        {
          fact_id: "F2",
          metric: "audience drop at 31% of 'How a calm morning routine changes your focus'",
          value: "-9.5 points of viewers",
          comparison: "nearest re-hook at 35% (open loop); a typical step on this video loses 1.2 points",
        },
      ],
      experiment: "In the next script, place a re-hook at about 25% and compare the curve.",
      project_id: "p-101",
    },
    {
      ...base,
      id: "gs-2",
      kind: "TOPIC",
      suggestion: "Make another sleep-science video: it is your best video by views in its first 7 days.",
      evidence: [
        {
          fact_id: "F7",
          metric: "views in the first 7 days of 'Why you wake up at 3 a.m.'",
          value: "2,140",
          comparison: "median of your videos: 860",
        },
      ],
      idea: {
        title: "The 90-minute sleep cycle, explained",
        angle: "Follow one night hour by hour.",
        format: "LONG",
      },
    },
  ];
}

/** Sample A28 comment suggestions (Phase 13 D): a question with a reply draft, and spam. */
export function commentSuggestionsMock(): CommentItem[] {
  const base = {
    youtube_video_id: "vid-1",
    video_title: "How a calm morning routine changes your focus",
    published_at: "2026-12-19T10:00:00Z",
    like_count: 2,
    state: "NEW" as const,
    executed_action: null,
    executed_reply: null,
    last_error: null,
    fetched_at: "2026-12-20T11:50:00Z",
    expires_at: "2027-01-19T11:50:00Z",
    decided_at: null,
  };
  return [
    {
      ...base,
      id: "cs-1",
      youtube_comment_id: "Ugx-1",
      author: "@sleepyreader",
      text: "Does the 10-minute walk work in winter too?",
      comment_kind: "QUESTION",
      suggestion_kind: "REPLY",
      suggested_reply: "Yes! A short walk in daylight helps in winter too, even on a cloudy day.",
      reason: "A direct question about the video.",
    },
    {
      ...base,
      id: "cs-2",
      youtube_comment_id: "Ugx-2",
      author: "@prize-bot",
      text: "Free giveaway!! Claim your prize at my channel",
      comment_kind: "SPAM",
      suggestion_kind: "MARK_SPAM",
      suggested_reply: null,
      reason: "Prize bait that sends viewers away.",
    },
  ];
}

/** A Comment Assistant answer (shape: CommentsOut); also used by the e2e fixtures. */
export function commentsMock(
  channelId: string,
  access: State["comments"] = "on",
  items: CommentItem[] = commentSuggestionsMock(),
): CommentsOut {
  return {
    channel_id: channelId,
    enabled: access === "on",
    connected: true,
    permission: access !== "permission",
    last_fetched_at: access === "on" ? "2026-12-20T11:50:00Z" : null,
    items: access === "on" ? items : [],
  };
}

/** A Growth & Optimization Center answer (shape: GrowthOut); also used by the e2e fixtures. */
export function growthMock(
  channelId: string,
  access: State["growth"] = "ready",
  items: GrowthSuggestionOut[] = growthSuggestionsMock(),
): GrowthOut {
  return {
    channel_id: channelId,
    permission: access !== "permission",
    ready: access === "ready",
    reason:
      access === "ready"
        ? null
        : "Suggestions need at least 3 videos with 7 days of analytics each (1 so far).",
    last_run_at: access === "ready" && items.length > 0 ? "2026-12-14T11:20:00Z" : null,
    items: access === "ready" ? items : [],
  };
}

/** A sample Analytics Dashboard answer (shape: AnalyticsOut); also used by the e2e fixtures. */
export function analyticsMock(
  channelId: string,
  days = 28,
  access: State["analytics"] = "ready",
): AnalyticsOut {
  const end = new Date("2026-12-18T00:00:00Z");
  const daily =
    access === "ready"
      ? Array.from({ length: days }, (_, i) => {
          const d = new Date(end.getTime() - (days - 1 - i) * 86_400_000);
          const views = 120 + ((i * 37) % 90) + i * 6;
          return {
            date: d.toISOString().slice(0, 10),
            views,
            engaged_views: Math.round(views * 0.62),
            watch_minutes: views * 3.1,
            subscribers_net: (i % 4) - 1 + 2,
          };
        })
      : [];
  const views = daily.reduce((a, d) => a + d.views, 0);
  const minutes = daily.reduce((a, d) => a + d.watch_minutes, 0);
  const totals = {
    views,
    engaged_views: daily.reduce((a, d) => a + (d.engaged_views ?? 0), 0),
    watch_hours: Math.round((minutes / 60) * 10) / 10,
    average_view_duration_s: views ? Math.round((minutes * 600) / views) / 10 : 0,
    subscribers_gained: daily.length * 3,
    subscribers_lost: daily.length,
    likes: Math.round(views * 0.04),
    comments: Math.round(views * 0.006),
    shares: Math.round(views * 0.003),
  };
  const share = (n: number) => Math.round(n * views);
  return {
    channel_id: channelId,
    connected: access !== "notConnected",
    permission: access === "ready" || access === "empty",
    days,
    start: daily[0]?.date ?? null,
    end: daily[daily.length - 1]?.date ?? null,
    last_fetched_at: access === "ready" ? "2026-12-19T10:41:00Z" : null,
    totals,
    previous:
      access === "ready"
        ? { ...totals, views: Math.round(views * 0.85), likes: Math.round(totals.likes * 0.9) }
        : null,
    daily,
    traffic_sources:
      access === "ready"
        ? [
            { source: "YT_SEARCH", views: share(0.41), share_pct: 41 },
            { source: "RELATED_VIDEO", views: share(0.33), share_pct: 33 },
            { source: "SUBSCRIBER", views: share(0.17), share_pct: 17 },
            { source: "EXT_URL", views: share(0.09), share_pct: 9 },
          ]
        : [],
    top_videos:
      access === "ready"
        ? [
            {
              youtube_video_id: "vid00000001",
              title: "How a calm morning routine changes your focus",
              project_id: "p-101",
              views: share(0.46),
              engaged_views: share(0.3),
              watch_minutes: share(0.46) * 3.4,
              average_view_duration_s: 204,
              average_view_pct: 48.5,
              likes: share(0.02),
              comments: share(0.003),
            },
            {
              youtube_video_id: "vid00000002",
              title: null,
              project_id: null,
              views: share(0.21),
              engaged_views: share(0.12),
              watch_minutes: share(0.21) * 2.6,
              average_view_duration_s: 156,
              average_view_pct: 37.2,
              likes: share(0.008),
              comments: share(0.001),
            },
          ]
        : [],
  };
}

const unauth = () => problem(401, "UNAUTHENTICATED", "Not signed in", "Please sign in.");

function notifyChannel(channel: NotifyChannelOut["channel"]): NotifyChannelOut {
  const labels = { TELEGRAM: "Telegram", EMAIL: "E-mail", SEMRS: "SEMRS push (cs.semrs.com)" } as const;
  return { channel, label: labels[channel], connected: false, verified: false, summary: null };
}

/** Notification Center settings as the API returns them before any channel is set up (Phase 14). */
export function notifySettingsMock(): NotifySettingsOut {
  const channels = (["TELEGRAM", "EMAIL", "SEMRS"] as const).map(notifyChannel);
  const route = (channel: NotifyChannelOut["channel"], severity: string, digest: "NONE" | "DAILY") => ({
    channel,
    enabled: severity !== "INFO" || channel === "TELEGRAM",
    digest: severity === "CRITICAL" ? ("NONE" as const) : digest,
    custom: false,
    locked: severity === "CRITICAL",
  });
  const event = (
    event_type: string,
    group: string,
    label: string,
    severity: "INFO" | "WARNING" | "CRITICAL",
  ) => ({
    event_type,
    group,
    label,
    severity,
    routes: [
      route("TELEGRAM", severity, severity === "INFO" ? "DAILY" : "NONE"),
      route("EMAIL", severity, "DAILY"),
      route("SEMRS", severity, "NONE"),
    ],
  });
  return {
    quiet_hours: { start: "23:00", end: "08:00", timezone: "Asia/Karachi" },
    digest_time: "09:00",
    channels,
    events: [
      event("growth.ready", "Growth", "Growth suggestions ready", "INFO"),
      event("render.failed", "Video", "Video failed", "WARNING"),
      event("oauth.revoked", "Channels", "Channel needs re-authorisation", "CRITICAL"),
    ],
  };
}

export function gmailMock(): NotifyGmailOut {
  return {
    client: null,
    youtube_client_separate: true,
    accounts: [],
    scopes: [
      "openid",
      "https://www.googleapis.com/auth/userinfo.email",
      "https://www.googleapis.com/auth/gmail.send",
    ],
    redirect_uri: "http://127.0.0.1:8765/oauth/callback",
  };
}

export function backupsMock(): BackupsOut {
  return {
    items: [
      {
        id: "b-1",
        kind: "DB",
        label: "DAILY",
        file_name: "db-daily-20261225-220000.dump",
        status: "OK",
        size_bytes: 12_582_912,
        started_at: "2026-12-25T22:00:00Z",
        finished_at: "2026-12-25T22:00:20Z",
        error: null,
        key_fingerprint: SAMPLE_PRINT,
        restore_tested_at: null,
        restore_ok: null,
        restore_checks: [],
        path: `${DATA_BACKUPS}\\db-daily-20261225-220000.dump`,
        copy_path: null,
        copy_error: null,
        restore_command: `powershell -ExecutionPolicy Bypass -File .\\tubeforge.ps1 restore -File "${DATA_BACKUPS}\\db-daily-20261225-220000.dump"`,
        copy_restore_command: null,
      },
    ],
    folder: DATA_BACKUPS,
    folder_is_default: true,
    default_folder: DATA_BACKUPS,
    folder_connected: true,
    copy_folder: null,
    copy_folder_connected: null,
    keep: null,
    keep_choices: [5, 7, 10, 15, 20],
    found: [
      {
        source: "main",
        file_name: "db-manual-20261101-090000.dump",
        path: `${DATA_BACKUPS}\\db-manual-20261101-090000.dump`,
        size_bytes: 7_340_032,
        modified_at: "2026-11-01T04:00:00Z",
      },
    ],
    last_ok_at: "2026-12-25T22:00:00Z",
    next_daily_at: "2026-12-26T22:00:00Z",
    key_fingerprint: SAMPLE_PRINT,
    key_exported_at: null,
    keeps: "14 daily + 8 weekly; other copies are never removed",
  };
}

function gmailResult(message: string, ok = true) {
  return HttpResponse.json({ ok, message, gmail: state.gmail });
}

function setNotifyChannel(ch: NotifyChannelOut): NotifyChannelOut {
  state.notify = {
    ...state.notify,
    channels: state.notify.channels.map((c) => (c.channel === ch.channel ? ch : c)),
  };
  return ch;
}

export const testApiHandlers: HttpHandler[] = [
  http.get("/api/v1/auth/me", () => (state.signedIn ? HttpResponse.json(state.me) : unauth())),
  http.get("/api/v1/team/status", () => HttpResponse.json(state.team)),
  http.post("/api/v1/team/activate", async ({ request }) => {
    const body = (await request.json()) as Schemas["ActivateIn"];
    state.userRequests.push({ kind: "activate", body });
    if (!body.licence.startsWith("TFL1.")) {
      return problem(
        422,
        "LICENCE_INVALID",
        "The licence did not open this PC",
        "This is not a TubeForge licence.",
      );
    }
    state.team = { ...state.team, licensed: true, code: null, message: null, has_account: true };
    return HttpResponse.json(state.team);
  }),
  http.post("/api/v1/team/admin-activate", async ({ request }) => {
    const body = (await request.json()) as Schemas["ActivateIn"];
    state.userRequests.push({ kind: "admin-activate", body });
    if (!body.licence.startsWith("TFA1.")) {
      return problem(
        422,
        "ADMIN_LICENCE_INVALID",
        "The Admin licence did not open this PC",
        "This is not a TubeForge Admin licence.",
      );
    }
    state.team = { ...state.team, licensed: true, code: null, message: null, has_account: true };
    return HttpResponse.json(state.team);
  }),
  http.get("/api/v1/brand", () => HttpResponse.json(state.brand)),
  http.get("/api/v1/brand/logo", () => new HttpResponse(null, { status: 404 })),
  http.put("/api/v1/brand", async ({ request }) => {
    const body = (await request.json()) as Schemas["BrandIn"];
    state.userRequests.push({ kind: "brand", body });
    state.brand = { ...state.brand, name: body.name ?? null };
    return HttpResponse.json(state.brand);
  }),
  http.put("/api/v1/brand/logo", () => {
    state.brand = { ...state.brand, has_logo: true, logo_type: "image/png" };
    return HttpResponse.json(state.brand);
  }),
  http.delete("/api/v1/brand/logo", () => {
    state.brand = { ...state.brand, has_logo: false, logo_type: null };
    return HttpResponse.json(state.brand);
  }),
  http.get("/api/v1/invitations", () => HttpResponse.json(state.invitations)),
  http.post("/api/v1/invitations", async ({ request }) => {
    const body = (await request.json()) as Schemas["InvitationIn"];
    state.userRequests.push({ kind: "invite", body });
    const invitation: Schemas["InvitationOut"] = {
      id: `inv-${String(state.userRequests.length)}`,
      user_id: "u-9",
      email: body.email,
      display_name: body.display_name,
      role: body.role,
      channels: [],
      code_hint: "7KQ2",
      licence_days: body.licence_days ?? null,
      created_at: "2026-12-28T09:00:00Z",
      expires_at: "2027-01-04T09:00:00Z",
      sent_at: null,
      accepted_at: null,
      pc_name: null,
      pc_code: null,
      licence_id: null,
      status: "INVITED",
    };
    state.invitations = { ...state.invitations, items: [invitation, ...state.invitations.items] };
    const out: Schemas["InvitationCodeOut"] = {
      invitation,
      code: ["TFI", "ABCD", "EFGH", "JKMN", "7KQ2"].join("-"),
      email: { to: body.email, subject: "[TubeForge] Your invitation", text: "Hello, your code is below." },
    };
    return HttpResponse.json(out, { status: 201 });
  }),
  http.post("/api/v1/invitations/:id/send", ({ params }) => {
    state.userRequests.push({ kind: "invite-send", id: params.id });
    const items = state.invitations.items.map((i) =>
      i.id === params.id ? { ...i, sent_at: "2026-12-28T09:01:00Z" } : i,
    );
    state.invitations = { ...state.invitations, items };
    const invitation = items.find((i) => i.id === params.id) ?? null;
    return HttpResponse.json({ ok: true, message: "Sent from owner@gmail.com.", invitation });
  }),
  http.post("/api/v1/invitations/:id/cancel", ({ params }) => {
    state.userRequests.push({ kind: "invite-cancel", id: params.id });
    const items = state.invitations.items.map((i) =>
      i.id === params.id ? { ...i, status: "CANCELLED" } : i,
    );
    state.invitations = { ...state.invitations, items };
    return HttpResponse.json(items.find((i) => i.id === params.id));
  }),
  http.post("/api/v1/invitations/accept", async ({ request }) => {
    const body = (await request.json()) as Schemas["AcceptIn"];
    state.userRequests.push({ kind: "invite-accept", body });
    if (!body.reply.trim().startsWith("TFR1.")) {
      return problem(422, "REPLY_INVALID", "Reply code", "That is not a whole reply code.");
    }
    const first = state.invitations.items[0];
    if (!first)
      return problem(404, "INVITATION_UNKNOWN", "Unknown invitation", "No invitation has that code.");
    const invitation: Schemas["InvitationOut"] = {
      ...first,
      status: "ACCEPTED",
      pc_name: "BILAL-PC",
      pc_code: "BIWKM-M3YL3-4YAQJ-7IHK2",
      licence_id: "l-inv",
    };
    state.invitations = { ...state.invitations, items: [invitation, ...state.invitations.items.slice(1)] };
    const issued: Schemas["IssuedOut"] = {
      licence: {
        id: "l-inv",
        pc_code: "BIWKM-M3YL3-4YAQJ-7IHK2",
        role: first.role,
        channels: [],
        issued_at: "2026-12-28T09:10:00Z",
        expires_at: null,
        revoked_at: null,
        status: "ACTIVE",
        saved: true,
      },
      token: ["TFL1", "invited", "sample"].join("."),
      file_name: "bilal.tflicence",
    };
    const out: Schemas["AcceptedOut"] = {
      invitation,
      issued,
      email: { to: first.email, subject: "[TubeForge] Your licence", text: "Paste the licence below." },
    };
    return HttpResponse.json(out);
  }),
  http.post("/api/v1/invitations/:id/approve", ({ params }) => {
    state.userRequests.push({ kind: "invite-approve", id: params.id });
    const found = state.invitations.items.find((i) => i.id === params.id);
    if (!found || found.status !== "REPLIED")
      return problem(409, "NO_REPLY", "No answer yet", "Their PC has not answered through the hub yet.");
    const invitation: Schemas["InvitationOut"] = { ...found, status: "ACCEPTED", licence_id: "l-hub" };
    state.invitations = {
      ...state.invitations,
      items: state.invitations.items.map((i) => (i.id === found.id ? invitation : i)),
    };
    const issued: Schemas["IssuedOut"] = {
      licence: {
        id: "l-hub",
        pc_code: found.pc_code ?? "",
        role: found.role,
        channels: [],
        issued_at: "2026-12-28T09:10:00Z",
        expires_at: null,
        revoked_at: null,
        status: "ACTIVE",
        saved: true,
      },
      token: ["TFL1", "hub", "sample"].join("."),
      file_name: "bilal.tflicence",
    };
    return HttpResponse.json({
      invitation,
      issued,
      email: { to: found.email, subject: "[TubeForge] Your licence", text: "Paste the licence below." },
    } satisfies Schemas["AcceptedOut"]);
  }),
  http.get("/api/v1/team/hub", () => HttpResponse.json(state.teamHub)),
  http.put("/api/v1/team/hub", async ({ request }) => {
    const body = (await request.json()) as Schemas["HubSettingsIn"];
    state.userRequests.push({ kind: "hub-set", body });
    const on = body.enabled && state.teamHub.detected !== null;
    state.teamHub = {
      ...state.teamHub,
      enabled: on,
      address: on ? `${state.teamHub.detected}:8766` : state.teamHub.address,
      message: on
        ? `The Team hub listens on ${state.teamHub.detected}:8766 (Tailscale only).`
        : "The Team hub is off (Settings › Team hub). Nothing to start.",
    };
    return HttpResponse.json(state.teamHub);
  }),
  http.post("/api/v1/team/hub-join", async ({ request }) => {
    const body = (await request.json()) as Schemas["HubJoinIn"];
    state.userRequests.push({ kind: "hub-join", body });
    if (!body.hub.trim().startsWith("100.")) {
      return problem(
        422,
        "HUB_ADDRESS_INVALID",
        "Not a Tailscale address",
        "A hub address is this Admin PC's Tailscale address: 100.x.y.z, or a name ending in .ts.net.",
      );
    }
    state.team = {
      ...state.team,
      hub: {
        address: null,
        last_checkin_at: null,
        last_ok_at: null,
        problem: null,
        locks_at: null,
        join: {
          hub: `${body.hub.trim()}:8766`,
          status: "WAITING",
          sent_at: "2026-12-28T09:00:00Z",
          last_poll_at: null,
          problem: null,
          licence: null,
        },
      },
    };
    return HttpResponse.json(state.team);
  }),
  // Phase 15T T5: client portals.
  http.get("/api/v1/team/portal", () => HttpResponse.json(state.myPortal)),
  http.post("/api/v1/team/portal/:id/send", ({ params }) => {
    state.userRequests.push({ kind: "portal-send", id: params.id });
    state.myPortal = {
      ...state.myPortal,
      channels: state.myPortal.channels.map((c) =>
        c.id === params.id ? { ...c, status: "PENDING", sent_at: "2026-12-28T10:00:00Z", problem: null } : c,
      ),
    };
    return HttpResponse.json(state.myPortal);
  }),
  http.get("/api/v1/team/channel-requests", () =>
    HttpResponse.json({
      items: state.portalRequests,
      pending: state.portalRequests.filter((r) => r.status === "PENDING").length,
    }),
  ),
  http.get("/api/v1/users/:id/portal", ({ params }) => {
    const mine = state.portalRequests.filter((r) => r.user_id === params.id);
    const live = mine.filter((r) => r.status === "APPROVED");
    return HttpResponse.json({
      user_id: params.id,
      display_name: mine[0]?.user_name ?? "Member",
      channels: mine,
      earnings_month: live.reduce((a, r) => a + (r.earnings_month ?? 0), 0),
      earnings_lifetime: live.reduce((a, r) => a + (r.earnings_lifetime ?? 0), 0),
      views_28d: live.reduce((a, r) => a + (r.views_28d ?? 0), 0),
      pc: {
        pc_code: "ABCD-EFGH-IJKL-MNOP-QRST",
        status: "ACTIVE",
        last_seen_at: "2026-12-28T09:00:00Z",
        last_version: "1.0.0",
      },
    });
  }),
  http.post("/api/v1/team/channel-requests/:id/:action", async ({ params, request }) => {
    const row = state.portalRequests.find((r) => r.id === params.id);
    if (!row)
      return HttpResponse.json({ code: "NOT_FOUND", title: "Not found", status: 404 }, { status: 404 });
    if (params.action === "approve") {
      const body = (await request.json()) as { owner_confirmed: boolean };
      if (!row.connected_here) {
        return HttpResponse.json(
          {
            code: "CONNECT_FIRST",
            title: "Connect the channel on this PC first",
            status: 409,
            detail: `Open Channels › Add channel, sign in with your own Google account and pick “${row.title}”.`,
          },
          { status: 409 },
        );
      }
      if (!body.owner_confirmed) {
        return HttpResponse.json(
          { code: "OWNER_TICK", title: "Confirm you are an Owner", status: 422 },
          { status: 422 },
        );
      }
    }
    const status = { approve: "APPROVED", reject: "REJECTED", remove: "REMOVED" }[String(params.action)] as
      "APPROVED" | "REJECTED" | "REMOVED";
    Object.assign(row, {
      status,
      decided_at: "2026-12-28T10:00:00Z",
      owner_confirmed: params.action === "approve",
    });
    return HttpResponse.json(row);
  }),
  http.post("/api/v1/team/hub-check", () => {
    state.userRequests.push({ kind: "hub-check" });
    const join = state.team.hub?.join;
    if (state.team.hub && join && join.status === "WAITING") {
      state.team = {
        ...state.team,
        hub: {
          ...state.team.hub,
          join: {
            ...join,
            status: "READY",
            licence: ["TFL1", "hub", "sample"].join("."),
            last_poll_at: join.sent_at,
          },
        },
      };
    }
    return HttpResponse.json(state.team);
  }),
  http.post("/api/v1/licences/:id/send", ({ params }) => {
    state.userRequests.push({ kind: "licence-send", id: params.id });
    return HttpResponse.json({ ok: true, message: "Sent from owner@gmail.com.", invitation: null });
  }),
  http.post("/api/v1/team/reply-code", async ({ request }) => {
    const body = (await request.json()) as Schemas["ReplyIn"];
    state.userRequests.push({ kind: "reply-code", body });
    if (!/^TFI-?/i.test(body.code.trim())) {
      return problem(422, "INVITE_CODE_INVALID", "Invitation code", "Check the invitation code.");
    }
    return HttpResponse.json({
      reply: ["TFR1", "sample-reply"].join("."),
      pc_code: state.team.pc_code ?? "",
      pc_name: "BILAL-PC",
    });
  }),
  http.get("/api/v1/admin-licences", () => HttpResponse.json(state.adminLicences)),
  http.post("/api/v1/admin-licences", async ({ request }) => {
    const body = (await request.json()) as Schemas["AdminLicenceIn"];
    state.userRequests.push({ kind: "admin-licence", body });
    const licence: Schemas["AdminLicenceOut"] = {
      id: `al-${String(state.userRequests.length)}`,
      email: body.email,
      display_name: body.display_name,
      brand_name: body.brand_name ?? null,
      pc_code: body.pc_code.toUpperCase(),
      issued_at: "2026-12-27T09:00:00Z",
      expires_at: "2027-12-27T09:00:00Z",
      revoked_at: null,
      status: "ACTIVE",
    };
    state.adminLicences = { ...state.adminLicences, items: [licence, ...state.adminLicences.items] };
    const out: Schemas["AdminIssuedOut"] = {
      licence,
      token: ["TFA1", "sample", "signature"].join("."),
      file_name: `${body.email.split("@")[0] ?? "admin"}.tfadmin`,
    };
    return HttpResponse.json(out, { status: 201 });
  }),
  http.post("/api/v1/admin-licences/:id/key", ({ params }) => {
    state.userRequests.push({ kind: "admin-key", id: params.id });
    const licence = state.adminLicences.items.find((l) => l.id === params.id);
    if (!licence) return problem(404, "NOT_FOUND", "Not found", "There is no such Admin licence.");
    return HttpResponse.json({
      licence,
      token: ["TFA1", "saved", "signature"].join("."),
      file_name: "saved.tfadmin",
    });
  }),
  http.post("/api/v1/admin-licences/:id/revoke", ({ params }) => {
    const items = state.adminLicences.items.map((l) =>
      l.id === params.id ? { ...l, status: "REVOKED", revoked_at: "2026-12-27T10:00:00Z" } : l,
    );
    state.adminLicences = { ...state.adminLicences, items };
    return HttpResponse.json(items.find((l) => l.id === params.id));
  }),
  http.post("/api/v1/users/:id/licences", async ({ params, request }) => {
    const body = (await request.json()) as Schemas["LicenceIn"];
    state.userRequests.push({ kind: "licence", id: params.id, body });
    const out: Schemas["IssuedOut"] = {
      licence: {
        id: `l-${String(state.userRequests.length)}`,
        pc_code: body.pc_code.toUpperCase(),
        role: "AUTHOR",
        channels: [],
        issued_at: "2026-12-27T09:00:00Z",
        expires_at: null,
        revoked_at: null,
        status: "ACTIVE",
        saved: true,
      },
      token: "TFL1.eyJzYW1wbGUiOnRydWV9.c2lnbmF0dXJl",
      file_name: "aisha.tflicence",
    };
    return HttpResponse.json(out, { status: 201 });
  }),
  http.post("/api/v1/licences/:id/key", ({ params }) => {
    state.userRequests.push({ kind: "key", id: params.id });
    const id = String(params.id);
    return HttpResponse.json({
      licence: {
        id,
        pc_code: "BIWKM-M3YL3-4YAQJ-7IHK2",
        role: "AUTHOR",
        channels: [],
        issued_at: "2026-12-27T09:00:00Z",
        expires_at: null,
        revoked_at: null,
        status: "ACTIVE",
        saved: true,
      },
      token: ["TFL1", "saved", "sample"].join("."),
      file_name: "aisha.tflicence",
    });
  }),
  http.post("/api/v1/licences/:id/revoke", ({ params }) => {
    state.userRequests.push({ kind: "revoke", id: params.id });
    return HttpResponse.json({
      id: params.id,
      pc_code: "BIWKM-M3YL3-4YAQJ-7IHK2",
      role: "AUTHOR",
      channels: [],
      issued_at: "2026-12-27T09:00:00Z",
      expires_at: null,
      revoked_at: "2026-12-27T09:05:00Z",
      status: "REVOKED",
      saved: true,
    });
  }),
  http.get("/api/v1/users", () => HttpResponse.json(state.users)),
  http.post("/api/v1/users", async ({ request }) => {
    const body = (await request.json()) as Schemas["TeamMemberIn"];
    state.userRequests.push({ kind: "add", body });
    const user: UserOut = {
      id: `u-${String(state.users.items.length + 1)}`,
      email: body.email,
      display_name: body.display_name,
      role: body.role,
      admin: false,
      two_step: false,
      last_login_at: null,
      created_at: "2026-12-27T08:00:00Z",
      channels: state.users.channels.filter((c) => (body.channel_ids ?? []).includes(c.id)),
    };
    state.users = { ...state.users, items: [...state.users.items, user] };
    return HttpResponse.json(user, { status: 201 });
  }),
  http.patch("/api/v1/users/:id", async ({ params, request }) => {
    const body = (await request.json()) as Schemas["TeamMemberPatch"];
    state.userRequests.push({ kind: "change", id: params.id, body });
    const items = state.users.items.map((u) =>
      u.id === params.id
        ? {
            ...u,
            role: body.role ?? u.role,
            channels: body.channel_ids
              ? state.users.channels.filter((c) => body.channel_ids?.includes(c.id))
              : u.channels,
          }
        : u,
    );
    state.users = { ...state.users, items };
    return HttpResponse.json(items.find((u) => u.id === params.id));
  }),
  http.post("/api/v1/users/:id/remove", ({ params }) => {
    state.userRequests.push({ kind: "remove", id: params.id });
    const gone = state.users.items.find((u) => u.id === params.id);
    state.users = { ...state.users, items: state.users.items.filter((u) => u.id !== params.id) };
    return HttpResponse.json(gone);
  }),
  http.post("/api/v1/auth/login", async ({ request }) => {
    const body = (await request.json()) as { email: string; password: string };
    if (body.password !== "right password") {
      return problem(401, "BAD_CREDENTIALS", "Sign-in failed", "The e-mail or password is not correct.");
    }
    state.signedIn = true;
    return HttpResponse.json({ user: OWNER.user, mfa_required: false });
  }),
  http.post("/api/v1/auth/logout", () => {
    state.signedIn = false;
    return new HttpResponse(null, { status: 204 });
  }),
  http.post("/api/v1/auth/reauth", async ({ request }) => {
    const body = (await request.json()) as { password: string };
    if (body.password === "wrong" || !body.password) {
      return problem(401, "BAD_CREDENTIALS", "Not accepted", "That password (or code) was not accepted.");
    }
    state.reauthUntil = Date.now() + 5 * 60_000;
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/v1/system/controls", () => (state.signedIn ? HttpResponse.json(state.controls) : unauth())),
  http.post("/api/v1/system/emergency-stop", async ({ request }) => {
    if (!request.headers.get("Idempotency-Key"))
      return problem(400, "IDEMPOTENCY_KEY_REQUIRED", "Missing", "key");
    const body = (await request.json()) as { reason?: string };
    state.controls = {
      ...state.controls,
      emergency_stop: {
        active: true,
        reason: body.reason || null,
        since: new Date().toISOString(),
        by: "u-1",
      },
    };
    return HttpResponse.json(state.controls);
  }),
  http.post("/api/v1/system/emergency-stop/clear", () => {
    if (Date.now() > state.reauthUntil) {
      return problem(403, "REAUTH_REQUIRED", "Confirm it's you", "This action needs your password again.");
    }
    state.controls = {
      ...state.controls,
      emergency_stop: { active: false, reason: null, since: null, by: null },
    };
    return HttpResponse.json(state.controls);
  }),
  http.post("/api/v1/system/publishing-kill-switch", async ({ request }) => {
    const body = (await request.json()) as { active: boolean; reason: string };
    if (body.reason.trim().length < 3) return problem(422, "VALIDATION_ERROR", "Reason", "Too short.");
    if (!body.active && Date.now() > state.reauthUntil) {
      return problem(403, "REAUTH_REQUIRED", "Confirm it's you", "This action needs your password again.");
    }
    state.controls = { ...state.controls, publishing_kill_switch: body.active };
    return HttpResponse.json(state.controls);
  }),
  http.get("/api/v1/settings", () =>
    HttpResponse.json(state.settings, { headers: { ETag: `"${state.settings.version}"` } }),
  ),
  http.put("/api/v1/settings", async ({ request }) => {
    const ifMatch = request.headers.get("If-Match");
    if (ifMatch !== `"${state.settings.version}"`) {
      return problem(412, "VERSION_CONFLICT", "Changed elsewhere", "Reload and try again.");
    }
    const body = (await request.json()) as Partial<SettingsOut>;
    state.settings = { ...state.settings, ...body, version: state.settings.version + 1 };
    return HttpResponse.json(state.settings);
  }),
  http.get("/api/v1/auth/sessions", () => HttpResponse.json([])),
  http.get("/api/v1/system/backups", () => HttpResponse.json(state.backups)),
  http.post("/api/v1/system/backups", () =>
    HttpResponse.json({ queued: true, message: "Backup started." }, { status: 202 }),
  ),
  http.post("/api/v1/system/backups/:id/restore-test", ({ params }) => {
    state.backups = {
      ...state.backups,
      items: state.backups.items.map((b) =>
        b.id === params.id
          ? {
              ...b,
              restore_ok: true,
              restore_tested_at: "2026-12-26T08:00:00Z",
              restore_checks: [{ code: "SECRETS", ok: true, detail: "3 secret(s) opened with this key." }],
            }
          : b,
      ),
    };
    return HttpResponse.json({ queued: true, message: "Restore test started." }, { status: 202 });
  }),
  http.put("/api/v1/system/backups/keep", async ({ request }) => {
    const body = (await request.json()) as { keep: number | null };
    state.backups = { ...state.backups, keep: body.keep };
    return HttpResponse.json({ queued: false, message: `Saved. Keeps the newest ${body.keep ?? "all"}.` });
  }),
  http.delete("/api/v1/system/backups/:id", ({ params }) => {
    const row = state.backups.items.find((b) => b.id === params.id);
    if (!row) return problem(404, "BACKUP_NOT_FOUND", "Backup not found", "This backup is already gone.");
    if (state.backups.items.filter((b) => b.status === "OK").length === 1) {
      return problem(
        409,
        "LAST_BACKUP",
        "This is your only backup",
        "Make a new backup first, then delete this one.",
      );
    }
    state.backups = { ...state.backups, items: state.backups.items.filter((b) => b.id !== params.id) };
    return HttpResponse.json({ queued: false, message: `${row.file_name} deleted.` });
  }),
  http.put("/api/v1/system/backups/folders", async ({ request }) => {
    const body = (await request.json()) as { folder: string | null; copy_folder: string | null };
    if (body.copy_folder && !/^[A-Za-z]:\\/.test(body.copy_folder)) {
      return problem(
        422,
        "BACKUP_FOLDER",
        "That folder cannot be used",
        "Start with a drive, for example E:\\.",
      );
    }
    state.backups = {
      ...state.backups,
      folder: body.folder ?? DATA_BACKUPS,
      folder_is_default: !body.folder,
      copy_folder: body.copy_folder,
      copy_folder_connected: body.copy_folder ? true : null,
    };
    return HttpResponse.json({ queued: false, message: "Saved." });
  }),
  http.post("/api/v1/system/backups/found", async ({ request }) => {
    const body = (await request.json()) as { source: string; file_name: string };
    state.backups = {
      ...state.backups,
      found: state.backups.found.filter((f) => f.file_name !== body.file_name),
    };
    return HttpResponse.json({ queued: true, message: "Restore test started." }, { status: 202 });
  }),
  http.post("/api/v1/system/backups/key-export", async ({ request }) => {
    const body = (await request.json()) as { passphrase: string };
    if (body.passphrase.length < 12) {
      return problem(422, "WEAK_PASSPHRASE", "Choose a longer passphrase", "Use at least 12 characters.");
    }
    state.backups = { ...state.backups, key_exported_at: "2026-12-26T08:00:00Z" };
    return new HttpResponse('{"format":"tubeforge-key-v1"}', {
      headers: { "Content-Type": "application/octet-stream" },
    });
  }),
  http.get("/api/v1/audit-log", () =>
    HttpResponse.json({
      items: [
        {
          id: 2,
          occurred_at: "2026-11-08T09:12:00Z",
          actor_type: "OWNER",
          actor_id: "u-1",
          action: "auth.login",
          entity_type: "user",
          entity_id: "u-1",
          channel_id: null,
          details: {},
          request_id: null,
          row_hash: "b".repeat(64),
        },
      ],
      next_cursor: null,
    }),
  ),
  http.get("/api/v1/audit-log/verify-chain", () =>
    HttpResponse.json({ ok: true, checked: 2, first_broken_id: null }),
  ),
  http.get("/api/v1/security-events", () => HttpResponse.json({ items: [], next_cursor: null })),
  http.get("/api/v1/security/posture", () => HttpResponse.json(posture)),
  http.get("/api/v1/health-report", ({ request }) => {
    const days = Number(new URL(request.url).searchParams.get("days") ?? 7);
    const end = "2027-01-04T04:10:00Z";
    return HttpResponse.json({
      start: days === 30 ? "2026-12-05T04:10:00Z" : "2026-12-28T04:10:00Z",
      end,
      days,
      test_uploads: 3,
      lines: [
        {
          key: "money",
          label: "Money spent",
          value: "0.00 · 0 paid calls",
          target: "0 spent, 0 paid calls",
          status: "OK",
          detail: "",
        },
        {
          key: "unintended_public",
          label: "Videos made public without your choice",
          value: "0",
          target: "0",
          status: "OK",
          detail: "",
        },
        {
          key: "reliability",
          label: "Videos finished without failing",
          value: days === 30 ? "90% (9 of 10)" : "100% (2 of 2)",
          target: "≥ 95%",
          status: days === 30 ? "WARN" : "OK",
          detail: days === 30 ? "Open Pipeline: the failed videos say why." : "",
        },
        {
          key: "disk",
          label: "Free space for TubeForge's data",
          value: "12 GB",
          target: "≥ 20 GB",
          status: "BAD",
          detail: "Free some space (runbook 5).",
        },
        {
          key: "growth",
          label: "Growth suggestions reviewed",
          value: "0 accepted · 0 rejected · 0 new",
          target: "reviewed every week",
          status: "NONE",
          detail: "",
        },
      ],
    });
  }),
  http.post("/api/v1/security/posture/run", () =>
    HttpResponse.json({ queued: ["a30.posture", "a31.system_scan"] }, { status: 202 }),
  ),
  http.get("/api/v1/agents", () => HttpResponse.json(state.agents)),
  http.patch("/api/v1/agents/:code", async ({ params, request }) => {
    const agent = state.agents.find((a) => a.agent_code === params.code);
    if (!agent) return problem(404, "NOT_FOUND", "Not found", "No such agent.");
    if (request.headers.get("If-Match") !== `"${agent.etag}"`)
      return problem(412, "VERSION_CONFLICT", "Changed elsewhere", "Reload.");
    const body = (await request.json()) as Partial<AgentOut>;
    Object.assign(agent, { ...body, limits: { ...agent.limits, ...body.limits }, etag: agent.etag + "x" });
    return HttpResponse.json(agent);
  }),
  http.post("/api/v1/agents/:code/run", async ({ params, request }) => {
    const body = (await request.json()) as { input: { name: string } };
    state.runs = [
      {
        id: `r-${String(state.runs.length + 1)}`,
        agent_code: String(params.code),
        channel_id: null,
        project_id: null,
        status: "SUCCEEDED",
        provider_code: "gemini:gemini-3.5-flash-lite",
        model: "gemini-3.5-flash-lite",
        tokens_in: 30,
        tokens_out: 10,
        duration_ms: 420,
        repair_attempted: false,
        error_class: null,
        error_detail: null,
        input: body.input,
        output: { greeting: `Hello ${body.input.name}`, language: "en" },
        started_at: "2026-11-09T10:00:00Z",
        finished_at: "2026-11-09T10:00:01Z",
      },
      ...state.runs,
    ];
    return HttpResponse.json({ job_id: 1, agent_code: params.code }, { status: 202 });
  }),
  http.get("/api/v1/agent-runs", () => HttpResponse.json({ items: state.runs, next_cursor: null })),
  http.post("/api/v1/system/kill-switches", async ({ request }) => {
    const body = (await request.json()) as { target_id: string };
    const agent = state.agents.find((a) => a.agent_code === body.target_id);
    if (agent) agent.paused = true;
    return HttpResponse.json(state.controls);
  }),
  http.delete("/api/v1/system/kill-switches/:id", ({ params }) => {
    state.controls = {
      ...state.controls,
      kill_switches: state.controls.kill_switches.filter((k) => k.id !== params.id),
    };
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/v1/providers", () => HttpResponse.json(state.providers)),
  http.put("/api/v1/providers/:code/credentials", ({ params }) => {
    const family = String(params.code).split(":")[0];
    for (const p of state.providers) if (p.family === family) p.has_key = true;
    return new HttpResponse(null, { status: 204 });
  }),
  http.patch("/api/v1/providers/:code", async ({ params, request }) => {
    const p = state.providers.find((x) => x.code === params.code);
    if (!p) return problem(404, "NOT_FOUND", "Not found", "No such provider.");
    const body = (await request.json()) as Partial<ProviderOut>;
    Object.assign(p, body);
    return HttpResponse.json({ provider: p, warnings: [] });
  }),
  http.post("/api/v1/providers/:code/paid-activation/step1", ({ params }) =>
    HttpResponse.json({
      code: params.code,
      estimate: {},
      confirm_phrase: `ENABLE PAID ${String(params.code)}`,
      earliest_step2_at: new Date(Date.now() + 60_000).toISOString(),
    }),
  ),
  http.get("/api/v1/usage", () =>
    HttpResponse.json([
      {
        provider_code: "gemini:gemini-3.5-flash-lite",
        metric: "REQUESTS",
        period: "DAY",
        period_key: "2026-11-09",
        used: 50,
        limit: 200,
        pct: 25,
        resets_at: "2026-11-10T08:00:00Z",
      },
    ]),
  ),
  http.get("/api/v1/costs/summary", () =>
    HttpResponse.json({ month: "2026-11", spent_minor: 0, paid_enabled: [] }),
  ),
  http.get("/api/v1/budgets", () => HttpResponse.json([])),
  http.get("/api/v1/channels", () => HttpResponse.json({ items: state.channels, next_cursor: null })),
  http.post("/api/v1/channels", async ({ request }) => {
    const body = (await request.json()) as { name: string; content_language: string };
    const ch = testChannel({
      id: `ch-${String(state.channels.length + 1)}`,
      name: body.name,
      content_language: body.content_language,
      state: "APPROVED",
      oauth_status: "NOT_CONNECTED",
      youtube_handle: null,
    });
    state.channels = [...state.channels, ch];
    return HttpResponse.json(ch, { status: 201 });
  }),
  http.get("/api/v1/channels/:id", ({ params }) => {
    const ch = state.channels.find((c) => c.id === params.id);
    return ch ? HttpResponse.json(ch) : problem(404, "NOT_FOUND", "Not found", "No such channel.");
  }),
  http.post("/api/v1/channels/:id/commands/:cmd", ({ params }) => {
    const ch = state.channels.find((c) => c.id === params.id);
    if (!ch) return problem(404, "NOT_FOUND", "Not found", "No such channel.");
    ch.state = params.cmd === "pause" ? "PAUSED" : params.cmd === "resume" ? "CONNECTED" : "ONBOARDING";
    return HttpResponse.json(ch);
  }),
  http.get("/api/v1/channels/:id/onboarding", () => HttpResponse.json(state.steps)),
  http.get("/api/v1/channels/:id/youtube-setup", () =>
    HttpResponse.json({
      channel_name: "Calm Science",
      handles: ["@CalmScience", "@Calm_Science", "@Calm.Science", "@TheCalmScience", "@CalmScienceHQ"],
      description: "Calm, clear science explainers with real numbers, made by one curious person.",
      logo_brief: "A simple wave inside a circle, teal on dark.",
      banner_brief: "Teal gradient with the channel name and 'New explainer every week'.",
      palette: [
        { hex: "#0F766E", role: "primary" },
        { hex: "#111827", role: "dark" },
      ],
      fonts: [{ family: "Inter", use: "BODY", licence: "OFL-1.1" }],
      tone: ["calm", "curious"],
      blueprint_id: "st-1",
      art_sizes: {
        logo: "800 × 800 px (PNG or JPG, shown as a circle)",
        banner: "2560 × 1440 px; keep text and logo inside the centre 1546 × 423 px",
      },
    }),
  ),
  http.patch("/api/v1/channels/:id/onboarding/:code", async ({ params, request }) => {
    const body = (await request.json()) as { status: StepOut["status"] };
    const step = state.steps.find((s) => s.step_code === params.code);
    if (!step) return problem(404, "NOT_FOUND", "Not found", "No such step.");
    step.status = body.status;
    return HttpResponse.json(step);
  }),
  http.get("/api/v1/channels/:id/analytics", ({ params, request }) => {
    const days = Number(new URL(request.url).searchParams.get("days") ?? "28");
    if (![7, 28, 90].includes(days))
      return problem(400, "VALIDATION_ERROR", "Invalid request", "days must be 7, 28 or 90.");
    return HttpResponse.json(analyticsMock(String(params.id), days, state.analytics));
  }),
  http.post("/api/v1/channels/:id/analytics/refresh", () => {
    if (state.analytics === "notConnected")
      return problem(409, "NOT_CONNECTED", "Not connected", "Connect this channel to YouTube first.");
    if (state.analytics === "permission")
      return problem(
        409,
        "NEEDS_PERMISSION",
        "Permission needed",
        "Allow TubeForge to read YouTube Analytics first.",
      );
    state.analyticsRefreshes += 1;
    return HttpResponse.json({ job_id: state.analyticsRefreshes === 1 ? 41 : null });
  }),
  http.get("/api/v1/growth/suggestions", ({ request }) => {
    const channelId = new URL(request.url).searchParams.get("channel_id") ?? "";
    return HttpResponse.json(growthMock(channelId, state.growth, state.growthItems));
  }),
  http.post("/api/v1/growth/suggestions/:id/decision", async ({ params, request }) => {
    const body = (await request.json()) as { decision: "ACCEPT" | "REJECT" };
    const item = state.growthItems.find((i) => i.id === params.id);
    if (!item) return problem(404, "NOT_FOUND", "Not found", "No such growth suggestion.");
    if (item.state !== "NEW")
      return problem(409, "ALREADY_DECIDED", "Already decided", "This suggestion was already decided.");
    item.state = body.decision === "ACCEPT" ? "ACCEPTED" : "REJECTED";
    item.decided_at = "2026-12-19T12:00:00Z";
    if (body.decision === "ACCEPT" && item.idea) item.idea_id = "idea-77";
    return HttpResponse.json(item);
  }),
  http.post("/api/v1/channels/:id/growth/run", () => {
    if (state.growth === "permission")
      return problem(409, "NEEDS_PERMISSION", "Analytics permission needed", "Allow analytics first.");
    if (state.growth === "notReady")
      return problem(409, "NOT_READY", "Not enough data yet", "Not enough data yet.");
    state.growthRuns += 1;
    return HttpResponse.json({ job_id: state.growthRuns === 1 ? 52 : null }, { status: 202 });
  }),
  http.get("/api/v1/channels/:id/comment-suggestions", ({ params }) =>
    HttpResponse.json(commentsMock(String(params.id), state.comments, state.commentItems)),
  ),
  http.put("/api/v1/channels/:id/comment-assistant", async ({ request }) => {
    const body = (await request.json()) as { enabled: boolean };
    if (state.comments !== "permission") state.comments = body.enabled ? "on" : "off";
    if (!body.enabled) state.commentItems = state.commentItems.filter((i) => i.state !== "NEW");
    return HttpResponse.json({ enabled: body.enabled, permission: state.comments !== "permission" });
  }),
  http.post("/api/v1/channels/:id/comments/run", () => {
    if (state.comments === "off")
      return problem(409, "NOT_ENABLED", "Comment assistant is off", "Switch it on first.");
    state.commentRuns += 1;
    return HttpResponse.json({ job_id: state.commentRuns === 1 ? 61 : null }, { status: 202 });
  }),
  http.post("/api/v1/comment-suggestions/:id/decision", async ({ params, request }) => {
    const body = (await request.json()) as {
      decision: "APPROVE" | "REJECT";
      action?: CommentItem["executed_action"];
      reply?: string;
    };
    const item = state.commentItems.find((i) => i.id === params.id);
    if (!item) return problem(404, "NOT_FOUND", "Not found", "No such comment suggestion.");
    if (item.state !== "NEW")
      return problem(409, "ALREADY_DECIDED", "Already decided", "This suggestion was already decided.");
    item.decided_at = "2026-12-20T12:00:00Z";
    if (body.decision === "REJECT") item.state = "REJECTED";
    else {
      item.state = "EXECUTED";
      item.executed_action =
        body.action ?? (item.suggestion_kind === "NONE" ? "REPLY" : item.suggestion_kind);
      item.executed_reply = item.executed_action === "REPLY" ? (body.reply ?? item.suggested_reply) : null;
    }
    return HttpResponse.json(item);
  }),
  http.post("/api/v1/channels/:id/oauth/incremental", () =>
    HttpResponse.json({
      authorization_url: "https://accounts.google.com/o/oauth2/v2/auth?scope=yt-analytics.readonly",
      expires_at: "2026-12-19T15:00:00Z",
    }),
  ),
  http.get("/api/v1/channels/:id/oauth/health", () =>
    HttpResponse.json({
      status: "ACTIVE",
      scopes: ["youtube.readonly", "youtube.upload"],
      expires_hint: "2026-11-15T00:00:00Z",
      expiring_soon: false,
      last_refresh_at: null,
      last_error: null,
      publishing_status: "TESTING",
    }),
  ),
  http.get("/api/v1/channels/:id/oauth/identity", () =>
    HttpResponse.json({
      youtube_channel_id: "UC" + "a".repeat(22),
      title: "Calm Science",
      handle: "@calmscience",
    }),
  ),
  http.get("/api/v1/oauth/clients", () => HttpResponse.json(state.clients)),
  http.post("/api/v1/oauth/clients", async ({ request }) => {
    const body = (await request.json()) as { label: string; client_id: string };
    const row: OAuthClientOut = {
      id: "oc-1",
      label: body.label,
      client_id: body.client_id,
      has_secret: true,
      gcp_project_id: null,
      publishing_status: "TESTING",
      created_at: "2026-11-08T00:00:00Z",
    };
    state.clients = [row];
    const step = state.steps.find((s) => s.step_code === "OAUTH_CLIENT");
    if (step) step.status = "DONE";
    return HttpResponse.json(row, { status: 201 });
  }),
  http.post("/api/v1/channels/:id/test-upload", ({ params }) => {
    state.uploadPolls = 0;
    state.upload = {
      id: "up-1",
      channel_id: String(params.id),
      project_id: "p-1",
      project_title: "TubeForge test upload",
      state: "PREFLIGHT",
      privacy_status: "private",
      made_for_kids: false,
      contains_synthetic_media: false,
      is_test: true,
      bytes_total: 11861,
      bytes_confirmed: 0,
      youtube_video_id: null,
      error_class: null,
      error_detail: null,
      created_at: "2026-11-08T00:00:00Z",
      updated_at: "2026-11-08T00:00:00Z",
      steps: [],
      can_retry_steps: false,
    };
    return HttpResponse.json(state.upload, { status: 202 });
  }),
  http.get("/api/v1/uploads/:id", () => {
    if (!state.upload) return problem(404, "NOT_FOUND", "Not found", "No such upload.");
    state.uploadPolls += 1; // the second poll finds it finished
    if (state.uploadPolls >= 2)
      state.upload = {
        ...state.upload,
        state: "COMPLETED",
        bytes_confirmed: 11861,
        youtube_video_id: "vid-1",
      };
    return HttpResponse.json(state.upload);
  }),
  http.get("/api/v1/notifications/summary", () => {
    const unread = state.notifications.filter((n) => !n.read_at);
    return HttpResponse.json({
      unread: unread.length,
      critical_unread: unread.filter((n) => n.severity === "CRITICAL").length,
    });
  }),
  http.get("/api/v1/notifications", ({ request }) => {
    const q = new URL(request.url).searchParams;
    const limit = Number(q.get("limit") ?? 50);
    const start = Number(q.get("cursor")?.slice(1) ?? 0);
    const all =
      q.get("unread") === "true" ? state.notifications.filter((n) => !n.read_at) : state.notifications;
    const items = all.slice(start, start + limit);
    const next = start + limit < all.length ? `c${start + limit}` : null;
    return HttpResponse.json({ items, next_cursor: next });
  }),
  http.post("/api/v1/notifications/:id/read", ({ params }) => {
    state.notifications = state.notifications.map((n) =>
      n.id === params.id ? { ...n, read_at: n.read_at ?? "2026-11-08T10:00:00Z" } : n,
    );
    return new HttpResponse(null, { status: 204 });
  }),
  http.post("/api/v1/notifications/:id/delete", ({ params }) => {
    const row = state.notifications.find((n) => n.id === params.id);
    if (!row)
      return HttpResponse.json({ title: "Not found", status: 404, code: "NOT_FOUND" }, { status: 404 });
    if (!row.read_at)
      return HttpResponse.json(
        { title: "Not read yet", status: 409, code: "NOTIFICATION_UNREAD", detail: "Mark it as read first." },
        { status: 409 },
      );
    state.notifications = state.notifications.filter((n) => n.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  http.post("/api/v1/notifications/delete-read", () => {
    const before = state.notifications.length;
    state.notifications = state.notifications.filter((n) => !n.read_at);
    return HttpResponse.json({ deleted: before - state.notifications.length });
  }),
  http.post("/api/v1/notifications/read-all", () => {
    state.notifications = state.notifications.map((n) => ({ ...n, read_at: "2026-11-08T10:00:00Z" }));
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/v1/notification-settings", () => HttpResponse.json(state.notify)),
  http.put("/api/v1/notification-settings/quiet-hours", async ({ request }) => {
    const body = (await request.json()) as { start: string; end: string };
    state.notify = { ...state.notify, quiet_hours: { ...state.notify.quiet_hours, ...body } };
    return HttpResponse.json(state.notify);
  }),
  http.put("/api/v1/notification-settings/preferences", async ({ request }) => {
    const body = (await request.json()) as Schemas["NotifyPreferencesIn"];
    const base = body.reset ? notifySettingsMock().events : state.notify.events;
    const events = base.map((e) => ({
      ...e,
      routes: e.routes.map((r) => {
        const it = body.items.find((i) => i.event_type === e.event_type && i.channel === r.channel);
        return it && !r.locked ? { ...r, enabled: it.enabled, digest: it.digest ?? "NONE", custom: true } : r;
      }),
    }));
    state.notify = { ...state.notify, events };
    return HttpResponse.json(state.notify);
  }),
  http.post("/api/v1/notification-channels/telegram/connect", async ({ request }) => {
    const { token } = (await request.json()) as { token: string };
    if (!/^\d{6,12}:[A-Za-z0-9_-]{30,}$/.test(token.trim()))
      return problem(422, "TELEGRAM_TOKEN", "Not a bot token", "Paste the token @BotFather gave you.");
    const channel = setNotifyChannel({
      ...notifyChannel("TELEGRAM"),
      connected: true,
      summary: "@tf_test_bot · waiting for your code",
      code: "TF1234ABCD",
      start_link: "https://t.me/tf_test_bot?start=TF1234ABCD",
    });
    return HttpResponse.json({
      ok: true,
      message: "Now open @tf_test_bot in Telegram and send it: /start TF1234ABCD",
      channel,
    });
  }),
  http.post("/api/v1/notification-channels/telegram/verify", () => {
    const channel = setNotifyChannel({
      ...notifyChannel("TELEGRAM"),
      connected: true,
      verified: true,
      summary: "@tf_test_bot · linked to your chat",
    });
    return HttpResponse.json({
      ok: true,
      message: "Telegram is linked. A test message was sent to Telegram.",
      channel,
    });
  }),
  http.post("/api/v1/notification-channels/email", async ({ request }) => {
    const b = (await request.json()) as Schemas["NotifyEmailIn"];
    const ok = b.password !== "wrong";
    const channel = setNotifyChannel({
      ...notifyChannel("EMAIL"),
      connected: true,
      verified: ok,
      summary: `${b.host}:${b.port} → ${b.to_addr}`,
      email_host: b.host,
      email_port: b.port,
      email_username: b.username ?? "",
      email_from: b.from_addr,
      email_to: b.to_addr,
      email_mode: "SMTP",
    });
    return HttpResponse.json({
      ok,
      message: ok ? "A test message was sent to E-mail." : "Saved, but the test did not go through.",
      channel,
    });
  }),
  http.get("/api/v1/notification-channels/email/gmail", () => HttpResponse.json(state.gmail)),
  http.put("/api/v1/notification-channels/email/gmail/client", async ({ request }) => {
    const b = (await request.json()) as Schemas["NotifyGmailClientIn"];
    const number = b.client_id.split("-")[0] ?? null;
    const changed =
      state.gmail.client !== null && !state.gmail.client.client_id_masked.startsWith(`${number}-`);
    if (!state.gmail.client && !b.client_secret)
      return problem(
        422,
        "GMAIL_CLIENT",
        "Check the Google client",
        "Enter the client secret of this OAuth client too.",
      );
    state.gmail = {
      ...state.gmail,
      client: {
        client_id_masked: `${number}-${b.client_id.split("-")[1]?.slice(0, 4) ?? ""}…`,
        project_number: number,
        gcp_project_id: b.gcp_project_id ?? null,
        publishing_status: b.publishing_status ?? "TESTING",
        has_secret: true,
        updated_at: "2026-12-25T10:00:00Z",
      },
      accounts: changed
        ? state.gmail.accounts.map((a) =>
            a.status === "DISCONNECTED"
              ? a
              : {
                  ...a,
                  status: "RECONNECT" as const,
                  last_problem: "Made with another Google client. Reconnect required.",
                },
          )
        : state.gmail.accounts,
    };
    return gmailResult(`Saved. Gmail alerts now use project ${number}.`);
  }),
  http.post("/api/v1/notification-channels/email/gmail", () =>
    HttpResponse.json({
      authorization_url: "https://accounts.google.com/o/oauth2/v2/auth?scope=openid%20gmail.send",
      expires_at: "2026-12-23T10:10:00Z",
    }),
  ),
  http.post("/api/v1/notification-channels/email/gmail/accounts/:id/sender", ({ params }) => {
    state.gmail = {
      ...state.gmail,
      accounts: state.gmail.accounts.map((a) => ({ ...a, is_sender: a.id === params.id })),
    };
    return gmailResult("Alerts will be sent from this account.");
  }),
  http.post("/api/v1/notification-channels/email/gmail/accounts/:id/test", ({ params }) => {
    state.gmail = {
      ...state.gmail,
      accounts: state.gmail.accounts.map((a) =>
        a.id === params.id ? { ...a, status: "WORKING" as const, last_problem: null } : a,
      ),
    };
    return gmailResult("A test e-mail was sent. Check that inbox.");
  }),
  http.post("/api/v1/notification-channels/email/gmail/accounts/:id/disconnect", ({ params }) => {
    state.gmail = {
      ...state.gmail,
      accounts: state.gmail.accounts.map((a) =>
        a.id === params.id ? { ...a, status: "DISCONNECTED" as const, is_sender: false } : a,
      ),
    };
    return gmailResult("Disconnected.");
  }),
  http.post("/api/v1/notification-channels/semrs", async ({ request }) => {
    const b = (await request.json()) as Schemas["NotifySemrsIn"];
    if (!b.push_url.startsWith("https://cs.semrs.com/"))
      return problem(
        422,
        "SEMRS_URL",
        "Address not allowed",
        "Only https://cs.semrs.com/… addresses are allowed.",
      );
    const channel = setNotifyChannel({
      ...notifyChannel("SEMRS"),
      connected: true,
      verified: true,
      summary: b.push_url,
      push_url: b.push_url,
      data_url: b.data_url ?? null,
      daily_summary: b.daily_summary ?? false,
    });
    return HttpResponse.json({
      ok: true,
      message: "A test message was sent to SEMRS push (cs.semrs.com).",
      channel,
    });
  }),
  http.post("/api/v1/notification-channels/:channel/test", ({ params }) => {
    const channel = state.notify.channels.find((c) => c.channel === params.channel);
    return HttpResponse.json({ ok: true, message: `A test message was sent to ${channel?.label}.`, channel });
  }),
  http.post("/api/v1/notification-channels/:channel/disconnect", ({ params }) => {
    setNotifyChannel(notifyChannel(params.channel as NotifyChannelOut["channel"]));
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/v1/notification-deliveries", () => HttpResponse.json({ items: state.deliveries })),
  http.get("/api/v1/quota", () =>
    HttpResponse.json([
      {
        gcp_project: "default",
        buckets: [
          {
            bucket: "DEFAULT",
            daily_limit: 10000,
            usable: 9000,
            used: 900,
            held: 0,
            available: 8100,
            resets_at: "2026-11-09T08:00:00Z",
            resets_at_pkt: "13:00 PKT",
          },
        ],
        forecast: [],
      },
    ]),
  ),
];
