import { describe, expect, it } from "vitest";
import real from "../../../../packages/shared/openapi.json";
import stub from "../../../../packages/shared/openapi.stub.json";
import { hasKey } from "../i18n";
import { GROUP_ORDER, PAGES, pageHref } from "./registry";

describe("page registry", () => {
  it("has the 33 pages of FRONTEND_SPECIFICATION (31 + Channel Trending, US-4.6, + Pipeline, ADR-0031)", () => {
    expect(PAGES).toHaveLength(33);
    expect(PAGES.map((p) => p.num).sort((a, b) => a - b)).toEqual(
      Array.from({ length: 33 }, (_, i) => i + 1),
    );
    expect(new Set(PAGES.map((p) => p.path)).size).toBe(33);
  });

  it("puts project pages 11–18 under /projects/:id and gives them the project header", () => {
    for (const p of PAGES) expect(p.projectScoped).toBe(p.num >= 11 && p.num <= 18);
  });

  it("has every text in en.json", () => {
    for (const p of PAGES) {
      for (const field of ["title", "purpose", "empty", "emptyAction"])
        expect(hasKey(`pages.${p.id}.${field}`)).toBe(true);
      for (const c of p.columns) expect(hasKey(`columns.${c}`)).toBe(true);
      for (const a of p.actions) expect(hasKey(`actions.${a}`)).toBe(true);
      expect(GROUP_ORDER).toContain(p.group);
    }
  });

  it("uses only endpoints declared in the real contract or the stub", () => {
    for (const p of PAGES) {
      // Compare shapes: the real contract names parameters (`{channel_id}`), the registry uses `{id}`.
      const shape = (path: string) => path.replace(/\{[^}]+\}/g, "{}");
      if (p.real) expect(Object.keys(real.paths).map(shape)).toContain(shape("/api/v1" + p.api));
      else expect(Object.keys(stub.paths)).toContain(p.api);
    }
  });

  it("marks the pages backed by the real API (Phase 3: Security, Settings; Phase 4: channels, bell; Phase 5: agents, usage; Phase 6: discovery; Phase 7: ideas, calendar, script; Phase 8: storyboard, visuals, assets; Phase 9: studio, renders; Phase 10: thumbnails, seo, captions; Phase 11: policy, approvals; Phase 12: uploads, schedule; Phase 13: analytics, growth, trending)", () => {
    expect(PAGES.filter((p) => p.real).map((p) => p.id)).toEqual([
      "discovery",
      "channels",
      "onboarding",
      "niche",
      "trends",
      "lookup",
      "branding",
      "ideas",
      "calendar",
      "script",
      "storyboard",
      "studio",
      "visuals",
      "voice",
      "thumbnails",
      "seo",
      "captions",
      "renders",
      "uploads",
      "schedule",
      "approvals",
      "analytics",
      "growth",
      "assets",
      "usage",
      "notifications",
      "agents",
      "policy",
      "security",
      "settings",
      "trending",
      "pipeline",
    ]);
  });

  it("builds concrete links without route parameters", () => {
    for (const p of PAGES) expect(pageHref(p)).not.toContain(":");
  });
});
