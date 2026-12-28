import { useEffect, useId, useRef, type KeyboardEvent, type ReactNode } from "react";
import type { IconKind } from "./Icon3D";
import { HeaderMenu, useHashId, useOpenHash } from "./SectionMenu";

/**
 * Accessible tabs (WAI-ARIA tabs pattern): arrow keys, Home and End move between tabs.
 * With `header` (a page's main tabs, owner request 2026-12-28) the tabs sit in the sticky top bar
 * as the page header menu, A to Z with an icon each, and the open tab is the address `#tab`.
 */
export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
  labelOf,
  children,
  testId,
  header,
}: {
  tabs: readonly T[];
  value: T;
  onChange: (tab: T) => void;
  label: string;
  labelOf: (tab: T) => string;
  children: ReactNode;
  testId?: string;
  /** Put the tabs in the top bar as the page header menu; `iconOf` gives each tab its icon. */
  header?: {
    iconOf: (tab: T) => IconKind;
    /** false: the page keeps the open tab in the address itself (e.g. `?tab=`), so no `#tab`. */
    hash?: boolean;
  };
}) {
  const base = useId();
  const refs = useRef<Partial<Record<T, HTMLButtonElement | null>>>({});
  const hash = useHashId();
  const openHash = useOpenHash();
  const useHash = header !== undefined && header.hash !== false;
  const fromHash = useHash ? tabs.find((x) => x === hash) : undefined;
  useEffect(() => {
    if (fromHash !== undefined && fromHash !== value) onChange(fromHash);
    // Only when the address changes (a link, Back): the page's own choice wins otherwise.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fromHash]);
  if (header) {
    return (
      <div className="space-y-4" data-testid={testId}>
        <HeaderMenu
          items={tabs.map((x) => ({ id: x, label: labelOf(x), icon: header.iconOf(x) }))}
          active={value}
          onOpen={(id) => {
            const next = tabs.find((x) => x === id);
            if (next === undefined || next === value) return;
            onChange(next);
            if (useHash) openHash(next);
          }}
          label={label}
          idBase={base}
        />
        <div
          role="tabpanel"
          id={`${base}-panel`}
          aria-labelledby={`${base}-tab-${value}`}
          className="space-y-4"
        >
          {children}
        </div>
      </div>
    );
  }
  const move = (i: number) => {
    const next = tabs[(i + tabs.length) % tabs.length];
    if (next === undefined) return;
    onChange(next);
    refs.current[next]?.focus();
  };
  const onKey = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    if (e.key === "ArrowRight") move(i + 1);
    else if (e.key === "ArrowLeft") move(i - 1);
    else if (e.key === "Home") move(0);
    else if (e.key === "End") move(tabs.length - 1);
    else return;
    e.preventDefault();
  };
  return (
    <div className="space-y-4" data-testid={testId}>
      <div
        role="tablist"
        aria-label={label}
        className="flex gap-1 rounded-xl border border-line bg-surface p-1"
      >
        {tabs.map((name, i) => (
          <button
            key={name}
            ref={(el) => {
              refs.current[name] = el;
            }}
            id={`${base}-tab-${name}`}
            type="button"
            role="tab"
            aria-selected={value === name}
            aria-controls={`${base}-panel-${name}`}
            tabIndex={value === name ? 0 : -1}
            onClick={() => onChange(name)}
            onKeyDown={(e) => onKey(e, i)}
            className={`flex-1 rounded-lg px-3 py-2 text-sm font-medium transition ${
              value === name
                ? "tf-btn-3d tf-btn-accent bg-accent text-accent-fg"
                : "tf-btn-3d tf-btn-soft text-fg hover:bg-surface-2"
            }`}
          >
            {labelOf(name)}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        id={`${base}-panel-${value}`}
        aria-labelledby={`${base}-tab-${value}`}
        className="space-y-4"
      >
        {children}
      </div>
    </div>
  );
}
