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
 * The items are numbered and in A to Z order (owner, 2026-12-28: "ascending order"); `home` is
 * the one that opens when the address names none.
 * Keyboard: the WAI-ARIA tabs pattern (arrow keys, Home, End).
 */
export function SectionMenu({
  sections: given,
  label,
  home,
  testId = "section-menu",
}: {
  sections: readonly PageSection[];
  label: string;
  home?: string;
  testId?: string;
}) {
  const sections = [...given].sort((a, b) => a.label.localeCompare(b.label));
  const base = useId();
  const location = useLocation();
  const navigate = useNavigate();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  useEffect(() => setSlot(document.getElementById(PAGE_MENU_SLOT)), []);
  const hash = decodeURIComponent(location.hash.replace(/^#/, ""));
  const active =
    sections.find((s) => s.id === hash || s.aliases?.includes(hash)) ??
    sections.find((s) => s.id === home) ??
    sections[0];
  if (!active) return null;

  const open = (id: string) => {
    if (id === active.id) return;
    void navigate({ pathname: location.pathname, search: location.search, hash: id }, { replace: true });
  };
  const move = (i: number) => {
    const next = sections[(i + sections.length) % sections.length];
    if (!next) return;
    open(next.id);
    refs.current[next.id]?.focus();
  };
  const onKey = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    if (e.key === "ArrowRight") move(i + 1);
    else if (e.key === "ArrowLeft") move(i - 1);
    else if (e.key === "Home") move(0);
    else if (e.key === "End") move(sections.length - 1);
    else return;
    e.preventDefault();
  };

  const menu = (
    <nav className="mx-auto w-full max-w-[1440px]" data-testid="page-menu" aria-label={label}>
      <div role="tablist" aria-label={label} className="flex flex-wrap gap-1">
        {sections.map((s, i) => {
          const on = s.id === active.id;
          return (
            <button
              key={s.id}
              ref={(el) => {
                refs.current[s.id] = el;
              }}
              id={`${base}-tab-${s.id}`}
              type="button"
              role="tab"
              aria-selected={on}
              aria-controls={`${base}-panel`}
              tabIndex={on ? 0 : -1}
              data-testid={`section-tab-${s.id}`}
              onClick={() => open(s.id)}
              onKeyDown={(e) => onKey(e, i)}
              className={`group flex items-center gap-2 rounded-xl px-3 py-1.5 text-sm font-medium transition ${
                on ? "tf-btn-3d tf-btn-accent bg-accent text-accent-fg" : "text-fg hover:bg-surface-2"
              }`}
            >
              <Icon3D kind={s.icon} className="tf-i3d-sm" />
              <span className="tabular-nums opacity-70">{i + 1}.</span>
              {s.label}
            </button>
          );
        })}
      </div>
    </nav>
  );

  return (
    <div className="space-y-4" data-testid={testId}>
      {slot ? createPortal(menu, slot) : menu}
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
