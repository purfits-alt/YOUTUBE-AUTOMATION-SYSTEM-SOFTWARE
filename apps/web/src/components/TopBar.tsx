import { useState } from "react";
import { BrandName } from "./Brand";
import { Link, useLocation, useNavigate } from "react-router";
import { t } from "../i18n";
import { applyTheme, readTheme, type ThemeChoice } from "../lib/theme";
import { useSelectedChannel } from "../lib/channel";
import { lastProject } from "../lib/lastProject";
import { useChannels, useNotificationSummary, useQuota, useShell } from "../lib/useBackend";
import { EmergencyStop } from "./EmergencyStop";
import { GlobalSearch } from "./GlobalSearch";
import { Icon } from "./icons";
import { Badge } from "./ui";
import { UserMenu } from "./UserMenu";

function ThemeSelect() {
  const [theme, setTheme] = useState<ThemeChoice>(readTheme);
  return (
    <label className="flex items-center gap-1 text-sm">
      <span className="sr-only">{t("topbar.theme")}</span>
      <select
        data-testid="theme-select"
        value={theme}
        onChange={(e) => {
          const v = e.target.value as ThemeChoice;
          setTheme(v);
          applyTheme(v);
        }}
        className="min-h-9 rounded-md border border-line bg-surface px-2 text-sm"
      >
        <option value="system">{t("topbar.themeSystem")}</option>
        <option value="light">{t("topbar.themeLight")}</option>
        <option value="dark">{t("topbar.themeDark")}</option>
      </select>
    </label>
  );
}

/** Where the open page goes when the channel changes (owner report 2026-12-01): a channel page opens
 * the same page for the new channel; a project page opens that channel's last project (or asks). */
export function pathForChannel(pathname: string, channelId: string): string | null {
  const ch = /^\/channels\/[^/]+(\/.*)?$/.exec(pathname);
  if (ch) return `/channels/${channelId}${ch[1] ?? ""}`;
  const pr = /^\/projects\/[^/]+\/([a-z]+)$/.exec(pathname);
  if (pr) return `/projects/${lastProject(channelId) ?? "choose"}/${pr[1] ?? ""}`;
  return null;
}

function ChannelSwitcher() {
  const { channelId, setChannelId } = useSelectedChannel();
  const location = useLocation();
  const navigate = useNavigate();
  const channels = useChannels().data?.items ?? [];
  const current = channels.find((c) => c.id === channelId);
  if (channels.length === 0)
    return (
      <Link to="/channels" data-testid="channel-switcher" className="text-sm text-accent underline">
        {t("topbar.addChannel")}
      </Link>
    );
  return (
    <div className="flex items-center gap-2">
      <label className="text-sm">
        <span className="sr-only">{t("topbar.channel")}</span>
        <select
          data-testid="channel-switcher"
          value={current?.id ?? ""}
          onChange={(e) => {
            setChannelId(e.target.value);
            const next = pathForChannel(location.pathname, e.target.value);
            if (next) void navigate(next);
          }}
          className="min-h-9 max-w-40 rounded-md border border-line bg-surface px-2 text-sm"
        >
          {channels.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      {current && (
        <span data-testid="mode-badge">
          <Badge tone="info">{t(`modes.${current.operating_mode}`)}</Badge>
        </span>
      )}
      {current?.private_only_mode && (
        <span data-testid="private-only-badge">
          <Badge tone="ok">{t("badges.privateOnly")}</Badge>
        </span>
      )}
    </div>
  );
}

function ChannelRow() {
  const channels = useChannels().data?.items ?? [];
  return (
    <div
      data-testid="channel-row"
      className="mx-auto flex flex-wrap items-center justify-center gap-2 lg:flex-nowrap"
    >
      <ChannelSwitcher />
      {channels.length > 0 && (
        <Link
          to="/channels"
          data-testid="add-channel"
          title={t("topbar.addChannel")}
          aria-label={t("topbar.addChannel")}
          className="tf-btn-3d inline-flex min-h-9 items-center gap-1 rounded-lg border border-line bg-surface px-3 text-sm font-semibold hover:bg-surface-2"
        >
          <span aria-hidden="true">+</span>
          <span className="hidden 2xl:inline">{t("topbar.addChannel")}</span>
        </Link>
      )}
    </div>
  );
}

function QuotaMeter() {
  const shell = useShell();
  const quota = useQuota();
  const def = quota.data?.[0]?.buckets.find((b) => b.bucket === "DEFAULT");
  const yt = def && def.usable > 0 ? Math.round(((def.used + def.held) / def.usable) * 100) : 0;
  const peak = shell.data?.quota.free_tier_peak_pct ?? 0;
  const label = t("topbar.quotaDetail", { youtube: yt, peak });
  return (
    <Link
      to="/usage"
      data-testid="quota-meter"
      className="hidden items-center gap-2 text-xs md:flex"
      title={label}
    >
      <span className="hidden text-muted 2xl:inline">{t("topbar.quota")}</span>
      <span
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.max(yt, peak)}
        className="relative block h-2 w-20 overflow-hidden rounded-full bg-surface-2"
      >
        <span
          className="absolute inset-y-0 start-0 bg-accent"
          style={{ width: `${String(Math.max(yt, peak))}%` }}
        />
      </span>
      <span className="tabular-nums">{Math.max(yt, peak)}%</span>
    </Link>
  );
}

function Bell() {
  const summary = useNotificationSummary();
  const unread = summary.data?.unread ?? 0;
  const critical = (summary.data?.critical_unread ?? 0) > 0;
  return (
    <Link
      to="/notifications"
      data-testid="notification-bell"
      className="tf-btn-3d relative inline-flex min-h-9 min-w-9 items-center justify-center rounded-lg border border-line bg-surface hover:bg-surface-2"
    >
      <Icon name="bell" className="tf-bell size-5" />
      <span className="sr-only">
        {t("topbar.notifications")}, {t("topbar.unread", { count: unread })}
      </span>
      {unread > 0 && (
        <span
          aria-hidden="true"
          data-testid="bell-count"
          className={`absolute -end-1 -top-1 rounded-full px-1.5 text-xs font-bold ${
            critical ? "bg-danger text-white dark:text-black" : "bg-accent text-accent-fg"
          }`}
        >
          {unread}
        </span>
      )}
    </Link>
  );
}

/** Where a page puts its header menu of sections (owner request 2026-12-28). */
export const PAGE_MENU_SLOT = "tf-page-menu";

export function TopBar() {
  return (
    <header className="tf-topbar sticky top-0 z-30 border-b border-line bg-surface/80 backdrop-blur-md">
      <div className="flex flex-wrap items-center gap-2 px-3 py-2 sm:px-4 lg:flex-nowrap">
        <span className="me-1 font-bold sm:hidden">
          <BrandName />
        </span>
        <EmergencyStop />
        <GlobalSearch />
        {/* Owner request 2026-12-28 (approved): the channel picker and "Add a channel" sit in this row,
            centred between Search and the controls on the right. */}
        <ChannelRow />
        <div className="flex items-center gap-2">
          <QuotaMeter />
          <Bell />
          <div className="hidden sm:block">
            <ThemeSelect />
          </div>
          <UserMenu />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-1.5 sm:hidden">
        <div className="ms-auto">
          <ThemeSelect />
        </div>
      </div>
      {/* The page header menu (components/SectionMenu.tsx) sits here, so it stays at the top. */}
      <div id={PAGE_MENU_SLOT} className="border-t border-line px-3 py-1.5 empty:hidden sm:px-4" />
    </header>
  );
}
