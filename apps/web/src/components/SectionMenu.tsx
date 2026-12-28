import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useLocation, useNavigate } from "react-router";
import { Icon3D, type IconKind } from "./Icon3D";
import { PAGE_MENU_SLOT } from "./TopBar";

/** One item of a page's header menu: a section of the page that opens on its own. */
export interface PageSection {
  /** The address part after `#` (e.g. `backups` → `/settings#backups`). */
  id: string;
  label: string;
  icon: IconKind;
  /** Extra addresses that open this section (old `#` links keep working). */
  aliases?: readonly string[];
  content: ReactNode;
}

/**
 * The page header menu (owner request 2026-12-28): each sidebar page lists its sections in a
 * menu across the top, like a website's header menu, inside the sticky top bar (so it stays in
 * view while the page scrolls). Picking one shows only that section.
 * The open section is in the address (`#id`), so links, Back and a reload keep it.
 * The items are in A to Z order, in bold, without numbers (owner, 2026-12-28); `home` is
 * the one that opens when the address names none.
 * Keyboard: the WAI-ARIA tabs pattern (arrow keys, Home, End).
 */
export interface MenuItem {
  id: string;
  label: string;
  icon: IconKind;
}

/**
 * The menu bar itself, placed inside the sticky top bar (a portal into its slot). Used by
 * SectionMenu (sections by `#id`) and by Tabs with `header` (pages that already had tabs).
 * Items are shown A to Z.
 */
export function HeaderMenu({
  items: given,
  active,
  onOpen,
  label,
  idBase,
  links = false,
}: {
  items: readonly MenuItem[];
  active: string;
  onOpen: (id: string) => void;
  label: string;
  /** Tab ids are `${idBase}-tab-${id}`; the panel is `${idBase}-panel`. */
  idBase: string;
  /** Items open other pages (GroupMenu): plain buttons with `aria-current`, not tabs of a panel. */
  links?: boolean;
}) {
  const items = [...given].sort((a, b) => a.label.localeCompare(b.label));
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  // undefined = not looked yet. The menu waits for the look, so it is drawn once, in its place
  // (drawing it inline first and then moving it would swap the buttons under a click).
  const [slot, setSlot] = useState<HTMLElement | null | undefined>(() =>
    typeof document === "undefined" ? undefined : (document.getElementById(PAGE_MENU_SLOT) ?? undefined),
  );
  useEffect(() => setSlot(document.getElementById(PAGE_MENU_SLOT)), []);
  const move = (i: number) => {
    const next = items[(i + items.length) % items.length];
    if (!next) return;
    onOpen(next.id);
    refs.current[next.id]?.focus();
  };
  const onKey = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    if (e.key === "ArrowRight") move(i + 1);
    else if (e.key === "ArrowLeft") move(i - 1);
    else if (e.key === "Home") move(0);
    else if (e.key === "End") move(items.length - 1);
    else return;
    e.preventDefault();
  };
  const menu = (
    <nav className="mx-auto w-full max-w-[1440px]" data-testid="page-menu" aria-label={label}>
      <div
        role={links ? undefined : "tablist"}
        aria-label={links ? undefined : label}
        className="flex flex-wrap gap-1"
      >
        {items.map((s, i) => {
          const on = s.id === active;
          return (
            <button
              key={s.id}
              ref={(el) => {
                refs.current[s.id] = el;
              }}
              id={`${idBase}-tab-${s.id}`}
              type="button"
              role={links ? undefined : "tab"}
              aria-selected={links ? undefined : on}
              aria-current={links && on ? "page" : undefined}
              aria-controls={links ? undefined : `${idBase}-panel`}
              tabIndex={links || on ? 0 : -1}
              data-testid={`section-tab-${s.id}`}
              onClick={() => onOpen(s.id)}
              onKeyDown={links ? undefined : (e) => onKey(e, i)}
              style={{ animationDelay: `${String(i * 45)}ms` }}
              className={`tf-menu-item group flex items-center gap-2 rounded-xl px-3 py-1.5 text-sm font-bold transition ${
                on ? "tf-btn-3d tf-btn-accent bg-accent text-accent-fg" : "text-fg hover:bg-surface-2"
              }`}
            >
              <Icon3D kind={s.icon} className="tf-i3d-sm" />
              {s.label}
            </button>
          );
        })}
      </div>
    </nav>
  );
  if (slot === undefined) return null;
  return slot ? createPortal(menu, slot) : menu;
}

/** The address part after `#`, decoded. */
export function useHashId(): string {
  return decodeURIComponent(useLocation().hash.replace(/^#/, ""));
}

/** Opens `#id` in place (no new history entry). */
export function useOpenHash(): (id: string) => void {
  const location = useLocation();
  const navigate = useNavigate();
  return (id: string) =>
    void navigate({ pathname: location.pathname, search: location.search, hash: id }, { replace: true });
}

export function SectionMenu({
  sections,
  label,
  home,
  testId = "section-menu",
}: {
  sections: readonly PageSection[];
  label: string;
  home?: string;
  testId?: string;
}) {
  const base = useId();
  const hash = useHashId();
  const openHash = useOpenHash();
  const active =
    sections.find((s) => s.id === hash || s.aliases?.includes(hash)) ??
    sections.find((s) => s.id === home) ??
    [...sections].sort((a, b) => a.label.localeCompare(b.label))[0];
  if (!active) return null;
  return (
    <div className="space-y-4" data-testid={testId}>
      <HeaderMenu
        items={sections}
        active={active.id}
        onOpen={(id) => id !== active.id && openHash(id)}
        label={label}
        idBase={base}
      />
      <section
        role="tabpanel"
        id={`${base}-panel`}
        aria-labelledby={`${base}-tab-${active.id}`}
        data-testid={`section-${active.id}`}
        className="space-y-4"
      >
        {active.content}
      </section>
    </div>
  );
}
