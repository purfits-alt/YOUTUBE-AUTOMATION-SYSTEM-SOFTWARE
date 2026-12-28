import { useState, type ReactNode } from "react";
import { t } from "../i18n";

/** Owner rule (2026-12-28): a long list shows its first 6 rows, then folds; one press shows all. */
export const FOLD_AFTER = 6;

export function useFold<T>(items: readonly T[], limit = FOLD_AFTER) {
  const [open, setOpen] = useState(false);
  // One hidden row is not worth a button: fold only when at least 2 rows would be hidden.
  const folds = items.length > limit + 1;
  const shown = folds && !open ? items.slice(0, limit) : items;
  const toggle: ReactNode = folds ? (
    <button
      type="button"
      className="mt-2 text-sm font-medium text-accent underline-offset-2 hover:underline"
      aria-expanded={open}
      data-testid="fold-toggle"
      onClick={() => setOpen((v) => !v)}
    >
      {open ? t("fold.less") : t("fold.more", { n: items.length - limit, total: items.length })}
    </button>
  ) : null;
  return { shown, toggle, open };
}
