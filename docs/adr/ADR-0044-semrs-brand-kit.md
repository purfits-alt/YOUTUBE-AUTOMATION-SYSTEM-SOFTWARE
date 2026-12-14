# ADR-0044: SEMRS brand kit (static files, made in TubeForge)

**Status:** Accepted (owner decision, 2026-12-14) · **Date:** 2026-12-14 · **Deciders:** Owner

## Context
The owner asked TubeForge to build a SEMRS brand — captions, emojis, motion, animation, SVGs and icons — add it to the library, and use it for semrs.com, the SEMRS theme and plugins, SEMRS Connect and SEMRS Authenticator.

CLAUDE.md says TubeForge is standalone: it must never use, copy or connect to any other product's code, database, auth, APIs or deployment. The owner's latest instruction ranks above that rule. The owner chose **"Library + download pack"** and **"You design it"**. This ADR records a second narrow exception, next to ADR-0028.

## Decision
- `tools/gen_brand_kit.py` draws the kit into `brand-kits/semrs/`. It is static files only:
  - colour, font and motion tokens (`tokens.css`, JSON);
  - the S-mark and wordmark;
  - app icons for the five products;
  - 26 UI icons (SVG on a 24-unit grid, plus PNG);
  - 4 Lottie animations;
  - the caption style and a sample;
  - the 30 Noto emoji (OFL-1.1) with their licence.
- **Design** (proposed by TubeForge; the owner approves or changes it):
  - calm and premium: deep navy `#0B1B33`, gold accent `#C9A227`, ivory `#F7F4EC`;
  - font: Source Sans 3 (OFL);
  - motion: small, slow and soft (`cubic-bezier(0.22, 1, 0.36, 1)`, 250–400 ms), switched off for reduced-motion users;
  - captions: the same word-highlight style as ADR-0043.
- **In TubeForge:** `tubeforge-admin import-brand-kit` (run by `tubeforge.ps1 setup`) adds the kit's PNGs to the asset library, each with a rights record, so SEMRS videos can use them:
  - SEMRS artwork: *owner created*;
  - emoji: *free licence, SIL OFL 1.1, Noto Emoji*.
  - Re-running skips pictures that are already there.
- **For the SEMRS products:** the owner copies files from `brand-kits/semrs/` into them **by hand**.
- Still forbidden:
  - any code, API, account, data or network connection between TubeForge and SEMRS products;
  - TubeForge writing into another product's folder or repository;
  - scripts inside the kit (a test checks it has none).

## Consequences
- One source for the SEMRS look. Changing a colour or icon means editing the generator, running it, and copying the changed files again.
- A test fails if the committed kit no longer matches the generator, as for the other generators.
- The CLAUDE.md standalone rule now names this exception.

## Free-tier status
Introduces no paid dependency ✔ (Pillow, which TubeForge already uses; Noto Emoji and Source Sans under the SIL OFL 1.1).
