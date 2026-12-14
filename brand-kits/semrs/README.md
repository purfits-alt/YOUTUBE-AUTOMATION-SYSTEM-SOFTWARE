# SEMRS brand kit 1.0.0

Made with TubeForge (`tools/gen_brand_kit.py`, ADR-0044). **A pack of static files only:** copy what
you need into semrs.com, the SEMRS theme and plugins, SEMRS Connect and SEMRS Authenticator. Nothing
here connects to, or runs inside, those products.

| Folder | What | Use it for |
|---|---|---|
| `tokens/` | `colors.json`, `motion.json`, `tokens.css` (CSS variables, light/dark, caption and motion classes) | every web product: load `tokens.css` first |
| `logo/` | S-mark (`semrs-mark.svg/.png`, mono), wordmark light/dark | site header, app splash, favicon (mark) |
| `products/` | app icons 512 px: semrs.com, SEMRS Theme, SEMRS Plugins, SEMRS Connect, SEMRS Authenticator | store listings, launchers, admin menus |
| `icons/` | 26 UI icons, 24-unit grid, 2 px round stroke (`currentColor`); PNG 96 px in `icons/png/` | buttons, menus, settings |
| `motion/` | Lottie: logo reveal, loader, success, secure pulse | splash, loading, confirmations (Authenticator) |
| `captions/` | caption style + sample | videos and in-app tips |
| `emoji/` | 30 Noto Emoji (OFL-1.1, see `emoji/LICENSE`) and the words that call them | captions at key moments only |

**Colours:** navy `#0B1B33` (main), gold `#C9A227` (accent, sparingly), ivory `#F7F4EC` (light background),
slate `#5B6B82` (secondary text). Gold on navy and navy on ivory pass WCAG AA for large text and icons.

**Font:** Source Sans 3 (SIL OFL 1.1, https://github.com/adobe-fonts/source-sans). SVG wordmarks use it as text; the PNGs are exact.

**Motion:** small, slow and soft — the `luxury` easing `cubic-bezier(0.22, 1, 0.36, 1)`, 250–400 ms; turn animations off
for people who ask for reduced motion.

**Ownership:** the SEMRS artwork is the owner's own; the emoji pictures are Google's Noto Emoji under
the SIL Open Font License 1.1.
