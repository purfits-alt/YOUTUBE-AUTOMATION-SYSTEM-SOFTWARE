import { expect, test } from "@playwright/test";
import { openPage, PAGES } from "./helpers";

// Visual snapshots of key pages (roadmap Phase 2). Update with: pnpm -C apps/web e2e --update-snapshots
// The Overview is on sample data (the MSW worker answers it). Channel Trending is real since Phase 13
// step E: the seeded channel has no analytics, so its outliers come from the e2e fixtures, which need
// the worker blocked (requests forwarded by a service worker are invisible to page.route).
const KEY_PAGES = ["overview", "trending"] as const;

for (const scheme of ["light", "dark"] as const) {
  test.describe(scheme, () => {
    for (const name of KEY_PAGES) {
      test.describe(name, () => {
        const def = PAGES.find((p) => p.id === name);
        if (!def) throw new Error(`no page ${name}`);
        // Reduced motion: count-ups, chart drawing and Lottie show their final frame, so pixels are stable.
        test.use({
          colorScheme: scheme,
          reducedMotion: "reduce",
          viewport: { width: 1366, height: 900 },
          serviceWorkers: def.real ? "block" : "allow",
        });
        test(name, async ({ page }) => {
          await openPage(page, def, "success");
          await expect(page.getByTestId("state-success")).toBeVisible();
          await page.evaluate(() => document.fonts.ready);
          await expect(page).toHaveScreenshot(`${name}-${scheme}.png`, { fullPage: true });
        });
      });
    }
  });
}
