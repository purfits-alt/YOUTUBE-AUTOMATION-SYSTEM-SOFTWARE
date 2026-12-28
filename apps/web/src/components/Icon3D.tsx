import { useId, type ReactNode } from "react";

/**
 * Owner request 2026-12-28: every section card carries a small animated 3D icon in its title bar.
 * Own artwork (inline SVG, no download, free). A glossy tile with depth and shadow; each kind has its
 * own gentle motion. Decorative only (aria-hidden); the prefers-reduced-motion rule stops the motion.
 */
export type IconKind =
  | "gear"
  | "shield"
  | "key"
  | "users"
  | "mail"
  | "globe"
  | "disk"
  | "bell"
  | "chart"
  | "video"
  | "spark"
  | "calendar"
  | "check"
  | "palette"
  | "clock"
  | "folder"
  | "search"
  | "music"
  | "mic"
  | "coin";

const TILES: Record<IconKind, [string, string]> = {
  gear: ["#8b7bff", "#4c35d9"],
  shield: ["#34d399", "#0f7b6c"],
  key: ["#fbbf24", "#b45309"],
  users: ["#60a5fa", "#1d4ed8"],
  mail: ["#f472b6", "#be185d"],
  globe: ["#38bdf8", "#0369a1"],
  disk: ["#a78bfa", "#6d28d9"],
  bell: ["#fb923c", "#c2410c"],
  chart: ["#4ade80", "#15803d"],
  video: ["#f87171", "#c81e3a"],
  spark: ["#c084fc", "#7e22ce"],
  calendar: ["#2dd4bf", "#0f766e"],
  check: ["#4ade80", "#047857"],
  palette: ["#f9a8d4", "#db2777"],
  clock: ["#93c5fd", "#2563eb"],
  folder: ["#fcd34d", "#d97706"],
  search: ["#7dd3fc", "#0284c7"],
  music: ["#e879f9", "#a21caf"],
  mic: ["#fda4af", "#e11d48"],
  coin: ["#fde047", "#ca8a04"],
};

/** The motion of each kind (CSS classes in styles.css). */
const MOTION: Partial<Record<IconKind, string>> = {
  gear: "tf-i3d-spin",
  globe: "tf-i3d-turn",
  disk: "tf-i3d-turn",
  coin: "tf-i3d-turn",
  bell: "tf-i3d-swing",
  key: "tf-i3d-swing",
  check: "tf-i3d-pop",
  spark: "tf-i3d-pop",
};

const W = {
  fill: "none",
  stroke: "#fff",
  strokeWidth: 2.2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

function Glyph({ kind }: { kind: IconKind }): ReactNode {
  switch (kind) {
    case "gear":
      return (
        <g {...W}>
          <circle cx="16" cy="16" r="3.6" />
          <path d="M16 7.5v2.6M16 21.9v2.6M7.5 16h2.6M21.9 16h2.6M10 10l1.8 1.8M20.2 20.2l1.8 1.8M10 22l1.8-1.8M20.2 11.8 22 10" />
          <circle cx="16" cy="16" r="6.4" />
        </g>
      );
    case "shield":
      return (
        <g {...W}>
          <path d="M16 7.5 23 10v5.6c0 4.3-3 7.4-7 8.9-4-1.5-7-4.6-7-8.9V10z" />
          <path d="m12.6 16 2.4 2.4 4.4-4.6" />
        </g>
      );
    case "key":
      return (
        <g {...W}>
          <circle cx="12" cy="16" r="4" />
          <path d="M16 16h9M22 16v3.2M25 16v2.4" />
        </g>
      );
    case "users":
      return (
        <g {...W}>
          <circle cx="13" cy="12.5" r="3.2" />
          <path d="M7.5 23c.6-3.3 2.8-5 5.5-5s4.9 1.7 5.5 5" />
          <circle cx="20.5" cy="13.5" r="2.6" />
          <path d="M19.8 18.2c2.3.2 4.1 1.7 4.6 4.3" />
        </g>
      );
    case "mail":
      return (
        <g {...W}>
          <rect x="7.5" y="10" width="17" height="12.5" rx="2" />
          <path d="m8.5 11.5 7.5 6 7.5-6" />
        </g>
      );
    case "globe":
      return (
        <g {...W}>
          <circle cx="16" cy="16" r="8" />
          <ellipse cx="16" cy="16" rx="3.4" ry="8" />
          <path d="M8.4 13.5h15.2M8.4 18.5h15.2" />
        </g>
      );
    case "disk":
      return (
        <g {...W}>
          <ellipse cx="16" cy="11" rx="7.5" ry="3" />
          <path d="M8.5 11v10c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3V11M8.5 16c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3" />
        </g>
      );
    case "bell":
      return (
        <g {...W}>
          <path d="M10 20.5V15a6 6 0 0 1 12 0v5.5l1.5 1.5h-15z" />
          <path d="M14.3 24.5a1.9 1.9 0 0 0 3.4 0" />
        </g>
      );
    case "chart":
      return (
        <g {...W}>
          <path d="M8.5 23.5h15" />
          <path d="M11 20v-4M15 20v-8M19 20v-6M23 20V10" />
        </g>
      );
    case "video":
      return (
        <g {...W}>
          <rect x="7.5" y="10.5" width="12" height="11" rx="2" />
          <path d="m19.5 14.5 5-3v9l-5-3" />
        </g>
      );
    case "calendar":
      return (
        <g {...W}>
          <rect x="8" y="9.5" width="16" height="14" rx="2" />
          <path d="M8 14h16M12 7.5v4M20 7.5v4" />
        </g>
      );
    case "check":
      return (
        <g {...W}>
          <circle cx="16" cy="16" r="8" />
          <path d="m12.3 16.2 2.6 2.6 5-5.2" />
        </g>
      );
    case "palette":
      return (
        <g {...W}>
          <path d="M16 8a8 8 0 1 0 0 16c1.4 0 1.9-1 1.4-2.1-.6-1.2.2-2.4 1.6-2.4H21a3 3 0 0 0 3-3A8.5 8.5 0 0 0 16 8z" />
          <circle cx="12" cy="14" r=".6" />
          <circle cx="15.5" cy="11.5" r=".6" />
          <circle cx="19.5" cy="12.5" r=".6" />
        </g>
      );
    case "clock":
      return (
        <g {...W}>
          <circle cx="16" cy="16" r="8" />
          <path d="M16 11.5V16l3 2" />
        </g>
      );
    case "folder":
      return (
        <g {...W}>
          <path d="M7.5 11.5a2 2 0 0 1 2-2h3.5l2 2h7.5a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" />
        </g>
      );
    case "search":
      return (
        <g {...W}>
          <circle cx="14.5" cy="14.5" r="5.5" />
          <path d="m18.6 18.6 5 5" />
        </g>
      );
    case "music":
      return (
        <g {...W}>
          <path d="M13 21.5V10.5l10-2v11" />
          <circle cx="11" cy="21.5" r="2.2" />
          <circle cx="21" cy="19.5" r="2.2" />
        </g>
      );
    case "mic":
      return (
        <g {...W}>
          <rect x="13" y="7.5" width="6" height="11" rx="3" />
          <path d="M10 15.5a6 6 0 0 0 12 0M16 21.5v3" />
        </g>
      );
    case "coin":
      return (
        <g {...W}>
          <circle cx="16" cy="16" r="8" />
          <path d="M18.5 12.8c-.5-.8-1.4-1.3-2.5-1.3-1.5 0-2.6.8-2.6 2s1.1 1.7 2.6 2 2.6.8 2.6 2-1.1 2-2.6 2c-1.1 0-2-.5-2.5-1.3M16 10v1.5M16 20.5V22" />
        </g>
      );
    default:
      return (
        <g {...W}>
          <path d="M16 8.5l1.8 5.7 5.7 1.8-5.7 1.8-1.8 5.7-1.8-5.7-5.7-1.8 5.7-1.8z" />
        </g>
      );
  }
}

/** Words in a card title → its icon. The first match wins; anything else gets the spark. */
const KEYWORDS: [RegExp, IconKind][] = [
  [/backup|restore|database|storage|disk/i, "disk"],
  [/hub|tailscale|network|integration|connect|oauth|google/i, "globe"],
  [/invit|e-?mail|gmail|message|deliver/i, "mail"],
  [/user|team|role|people|member|audience|subscriber/i, "users"],
  [/licen|password|key|credential|secret|token/i, "key"],
  [/two-?factor|2fa|security|policy|copyright|posture|shield|audit|safety/i, "shield"],
  [/session|history|time|schedule|quiet/i, "clock"],
  [/notif|alert|bell/i, "bell"],
  [/brand|logo|art|banner|colou?r|thumbnail|design/i, "palette"],
  [/analytic|usage|chart|growth|stat|budget|quota|trend|outlier/i, "chart"],
  [/earn|cost|money|revenue|spend|price/i, "coin"],
  [/approv|check|done|quality|review/i, "check"],
  [/calendar|plan|idea/i, "calendar"],
  [/voice|narrat|record/i, "mic"],
  [/music|sound|ambien|audio/i, "music"],
  [/video|render|upload|studio|storyboard|visual|publish|channel/i, "video"],
  [/asset|library|file|folder|project/i, "folder"],
  [/search|research|discover|niche|lookup|competitor/i, "search"],
  [/setting|general|system|control|agent|provider/i, "gear"],
];

export function iconFor(title: string): IconKind {
  return KEYWORDS.find(([re]) => re.test(title))?.[1] ?? "spark";
}

export function Icon3D({ kind, className = "" }: { kind: IconKind; className?: string }) {
  const id = useId().replace(/:/g, "");
  const [from, to] = TILES[kind];
  return (
    <span
      aria-hidden="true"
      className={`tf-i3d inline-grid size-9 shrink-0 place-items-center ${className}`}
      data-testid="icon3d"
      data-kind={kind}
    >
      <svg viewBox="0 0 32 32" className={`tf-i3d-art size-9 ${MOTION[kind] ?? "tf-i3d-float"}`}>
        <defs>
          <linearGradient id={`g${id}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor={from} />
            <stop offset="1" stopColor={to} />
          </linearGradient>
          <linearGradient id={`h${id}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity=".55" />
            <stop offset="1" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
        </defs>
        {/* the tile's side (depth), its face, then a glossy highlight */}
        <rect x="2.5" y="4" width="27" height="26" rx="8" fill={to} opacity=".55" />
        <rect x="2.5" y="2" width="27" height="26" rx="8" fill={`url(#g${id})`} />
        <path d="M6 4.5h20a4 4 0 0 1 4 3.5C22 10.5 10 10.5 2.8 8.5A4 4 0 0 1 6 4.5z" fill={`url(#h${id})`} />
        <g transform="translate(0 -1)">
          <Glyph kind={kind} />
        </g>
      </svg>
    </span>
  );
}
