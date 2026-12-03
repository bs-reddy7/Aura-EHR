# Design system — AURA UI

**Foundation:** Tabler 1.8.1 (Bootstrap 5, vendored, compiled release). **Inspiration only:** shadcn/ui dashboard starter, Linear. AURA must not look like an unmodified Tabler admin template.

## Principles

Premium, minimalist healthcare SaaS. Neutral zinc surfaces, restrained emerald accent, Inter typography, thin borders, subtle shadows, consistent spacing. No gradients, decorative illustrations or gratuitous animation (transitions ≤ 150 ms; `prefers-reduced-motion` respected).

## Tokens (`app/static/css/aura.css`)

| Token | Light | Dark |
|---|---|---|
| `--aura-bg` (page) | zinc-50 `#fafafa` | zinc-950 `#09090b` |
| `--aura-surface` (cards) | `#ffffff` | zinc-900 `#18181b` |
| `--aura-surface-muted` | zinc-100 `#f4f4f5` | zinc-800 `#27272a` |
| `--aura-border` | zinc-200 `#e4e4e7` | zinc-800 `#27272a` |
| `--aura-text` | zinc-950 `#09090b` | zinc-50 `#fafafa` |
| `--aura-text-muted` | zinc-500 `#71717a` | zinc-400 `#a1a1aa` |
| `--aura-accent` | emerald-700 `#047857` | emerald-500 `#10b981` |
| `--aura-accent-soft` | emerald-50 `#ecfdf5` | emerald-950 `#022c22` |
| danger / warning / info | muted red-600, amber-600, sky-700 | lighter equivalents |

- **Type:** Inter Variable (self-hosted woff2, OFL). Scale 12 / 13 / 14 (base) / 16 / 20 / 24 / 30 / 36 px. Headings 600 weight with tight letter spacing.
- **Spacing:** 4 px base (4, 8, 12, 16, 24, 32, 48, 64).
- **Shape:** radius 8 px (controls), 12 px (cards); 1 px borders.
- **Shadow:** `0 1px 2px rgb(0 0 0 / .04)`, raised `0 4px 12px rgb(0 0 0 / .06)`.
- **Focus:** 2 px emerald ring with offset on every interactive element (`:focus-visible`).

Tabler variables (`--tblr-primary`, `--tblr-body-bg`, `--tblr-border-color`, `--tblr-font-sans-serif`, …) are overridden from these tokens. The emerald-on-white and white-on-emerald contrast meets WCAG AA.

## Themes

Light, dark and system. `static/js/theme.js` is loaded synchronously in `<head>` (external file, CSP-safe). It reads `localStorage["aura-theme"]` and sets `data-bs-theme` on `<html>`. The System option follows `prefers-color-scheme` live. The selector is a three-option radio group in a dropdown.

## Layouts and components

- `layouts/base.html`: document skeleton, assets, skip link, toasts.
- `layouts/public.html`: top navigation (collapses to a menu on small screens), footer with the "synthetic data only" notice.
- `layouts/app.html`: application shell with a **collapsible sidebar** and top bar.
  - Sidebar: full width ↔ icon rail on `lg+`, remembered in localStorage; off-canvas drawer with backdrop below `lg`; `aria-expanded`/`aria-controls`; Escape closes it; focus returns to the toggle.
  - Top bar: sidebar toggle, page context, theme selector, account menu.
- `components/*.html` (Jinja macros): `icon`, `page_header`, `button`, `card`, `field` (label, help, `aria-describedby` error), `checkbox`, `radio_group`, `alert`, `empty_state`, `skeleton`, `dialog` (Bootstrap modal), `preview_banner`, `status_pill`.

## States

Every data view defines **loading** (skeleton rows, `aria-busy`), **empty** (icon, explanation, primary action), **error** (alert with retry/next step) and **success** (toast or inline alert).

## Honesty rules

- Never show invented clinical numbers, verification results or AI output as real.
- Dev previews carry a persistent "UI preview — not connected to data" banner.
- Unimplemented controls are `disabled` with an explanation.
- Integrity badges appear only when backed by an actual verification result (from M3).

## Accessibility

Semantic landmarks, one `h1` per page, labelled controls, visible focus, keyboard-operable menus, tabs, dialogs and sidebar, `prefers-reduced-motion` honoured, colour never the sole signal.

## Front-end + CSP

No inline script or style. JS data goes in `data-*` attributes or `<script type="application/json">`. Vendored assets live in `static/vendor/<name>-<version>/` with licences; `MANIFEST.json` records SHA-256 values. The dev-only `/dev/preview/csp-spike` page exercises the components and lists `securitypolicyviolation` events.
