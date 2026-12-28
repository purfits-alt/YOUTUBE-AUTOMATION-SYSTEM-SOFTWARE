import { useId } from "react";
import { useNavigate } from "react-router";
import { t } from "../i18n";
import { useSelectedChannel } from "../lib/channel";
import { useMe } from "../lib/useBackend";
import { PAGES, navHref } from "../pages/registry";
import type { PageDef, PageId } from "../pages/types";
import type { IconKind } from "./Icon3D";
import { HeaderMenu } from "./SectionMenu";

/** The 3D icon of each page in a header menu. */
const PAGE_ICON: Partial<Record<PageId, IconKind>> = {
  discovery: "search",
  niche: "chart",
  trends: "spark",
  lookup: "search",
  channels: "video",
  onboarding: "check",
  branding: "palette",
  trending: "chart",
  ideas: "spark",
  calendar: "calendar",
  script: "folder",
  storyboard: "palette",
  studio: "video",
  visuals: "globe",
  voice: "mic",
  thumbnails: "palette",
  seo: "search",
  captions: "clock",
  renders: "video",
  uploads: "globe",
  schedule: "calendar",
  approvals: "check",
  assets: "folder",
};

/** Detail pages that need an id this page does not have stay out of the menu. */
function reachable(page: PageDef, current: PageDef, projectId: string | undefined): boolean {
  if (page.id === current.id) return true;
  if (page.projectScoped) return projectId !== undefined || !current.projectScoped;
  return page.id !== "onboarding" && page.id !== "niche";
}

/**
 * The header menu of a sidebar page with one section (owner report 2026-12-28: "some have a header
 * menu, most have the old one"): the pages of the same sidebar group, A to Z, the open one marked.
 * On a video's editor the editors open for that same video (`projectId`); elsewhere they open as
 * the sidebar does (the picked channel, its last video).
 */
export function GroupMenu({ page, projectId }: { page: PageDef; projectId?: string | undefined }) {
  const base = useId();
  const navigate = useNavigate();
  const { channelId } = useSelectedChannel();
  const me = useMe().data;
  const pages = PAGES.filter(
    (p) =>
      p.group === page.group &&
      (!p.perm || !me || me.permissions.includes(p.perm)) &&
      reachable(p, page, projectId),
  );
  const href = (p: PageDef) =>
    p.projectScoped && projectId ? p.path.replace(":id", projectId) : navHref(p, channelId);
  return (
    <HeaderMenu
      items={pages.map((p) => ({
        id: p.id,
        label: t(`pages.${p.id}.title`),
        icon: PAGE_ICON[p.id] ?? "folder",
      }))}
      active={page.id}
      onOpen={(id) => {
        const next = pages.find((p) => p.id === id);
        if (next && next.id !== page.id) void navigate(href(next));
      }}
      label={t("groupMenu.label", { group: t(`groups.${page.group}`) })}
      idBase={base}
      links
    />
  );
}
