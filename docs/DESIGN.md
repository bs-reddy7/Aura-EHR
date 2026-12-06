# Design system — AURA UI

**Foundation:** Tabler 1.8.1 (Bootstrap 5, vendored, compiled release). **Inspiration only:** shadcn/ui dashboard starter, Linear. AURA must not look like an unmodified Tabler admin template.

## Principles

Premium, minimalist healthcare SaaS. Warm neutral surfaces, restrained forest-emerald accent, Inter typography, thin borders, subtle shadows, consistent spacing. No gradients, decorative illustrations or gratuitous animation (transitions ≤ 150 ms; `prefers-reduced-motion` respected).

These principles govern the **authenticated workspace and the authentication pages**. The three public marketing pages use the separate, more expressive "heartbeat" identity described in [Public site](#public-site-heartbeat-identity) (approved by the project lead for the presentation redesign, December 2026). The workspace has not been redesigned.

## Tokens (`app/static/css/aura.css`)

| Token | Light | Dark |
|---|---|---|
| `--aura-bg` (page) | warm neutral `#f6f6f3` | obsidian `#090d0b` |
| `--aura-surface` (cards) | `#ffffff` | `#0f1513` |
| `--aura-surface-muted` | `#f1f1ed` | `#151c19` |
| `--aura-border` | `#e4e4de` | `#222b27` |
| `--aura-text` | `#0b100e` | ivory `#f4f4ef` |
| `--aura-text-muted` | `#636d68` (4.7–5.4:1) | `#94a39b` (6.6–7.4:1) |
| `--aura-accent` | forest emerald `#146c4e` | mint `#7fd6ae` |
| `--aura-accent-soft` | `#e7f2ec` | `#11261d` |
| danger / warning / info | `#c2261d`, `#b45309`, `#0f5f8c` with soft backgrounds | lighter equivalents |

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

## Clinical application (revision, 4 Dec 2026)

The authenticated workspace keeps Inter, thin borders and restrained motion, with tokens aligned to the AURA palette: warm neutral surfaces (`#F6F6F3` page, white cards; dark `#090D0B`/`#0F1513`), forest-emerald accent `#146C4E` (dark: mint `#7FD6AE`). All text/background pairs are ≥ 4.7:1 (WCAG AA). No cinematic animation in the clinical application.

- **Shell:** sidebar with a primary *New patient* action; *Patients* stays active on every patient-scoped page; Intelligence appears only when the subsystem is present; no placeholder entries. The top bar shows a breadcrumb trail (`crumbs`), collapsing to the current page on phones.
- **Patient context:** `clinical/_patient.html` renders the identity header (initials, name, date of birth, short ID, demonstration-record label), the *Add record* menu (all six entry types and images), *Edit patient*, *Delete*, and the patient tabs (Overview, Timeline, Vital trends, Intelligence, Version history).
- **Overview:** latest vital signs strip (recorded values only), an index with per-section counts, then section cards (vital signs and encounters full width) with per-row Edit and Delete actions and an image gallery.
- **Forms:** sectioned cards with a "Required field" note, red asterisks, help text, error messages with an icon directly under the field and linked through `aria-describedby`, a summary alert, and an action bar (primary save, Cancel, "signed and audited" note). Units are input suffixes; radio groups are option cards (fieldset + legend, label as the hit target); the checkbox is a switch row; the Flatpickr and native date inputs are labelled as such.
- **Records:** entry and image pages use a two-column layout (values | provenance, integrity badge and actions). Delete pages are confirmation cards listing the consequences. Version histories are vertical version trails.
- **Directory:** search toolbar, initials, verified date of birth, icon actions with `aria-label`s, pagination and distinct empty states for "no patients" and "no matches".
- **Public and auth pages** share the public-site shell (header, closing footer); the three marketing pages (home, About EHR, About AURA) load the motion libraries, auth and error pages load `site.js` only.

## Public site — "glass heart" identity (revision 2, 4 Dec 2026)

Applies only to `/`, `/about-ehr` and `/about` (templates set `site_page = true`; `body.aura-site`). Styles: `static/css/site.css`; behaviour: `static/js/site.js`; WebGL stage: `static/js/heart-stage.js` (built from `frontend/heart/`); macros: `templates/components/site.html`. Auth and error pages keep the standard public shell; `aura.css` is unchanged and the shared `--aura-*` tokens are re-mapped inside `.aura-site`.

**Idea.** A sculptural, translucent anatomical heart — real anatomy (BodyParts3D) rendered as frosted glass with luminous coronary arteries — is the centre of one continuous story. It stays in a sticky visual stage while six chapters scroll over it, and it changes with them: it rotates, moves aside for the record's "information pathways", is surrounded by real AURA screenshots, turns silver inside a protective lattice for Sentinel, steps back for Intelligence, and returns as a still in the closing composition above the heartbeat line. It is an artistic metaphor, labelled "Anatomical glass illustration · decorative, not patient monitoring".

**Reference principles applied** (no brand, layout or content copied):
- *Glass heart with floating panels* → a translucent subject that overlaps the interface panels around it; depth comes from what is in front of and behind the heart.
- *Mindly* → centred editorial headline with a serif-italic second line; the subject anchored at the bottom; curved panels in perspective around it; thin orbit lines; small corner annotations.
- *Atlas* → monospace micro-annotations (`01 A human story`, project and data notices) and a vertical chapter scale that doubles as progress indicator and chapter navigation.
- *Sukoya* → the footer as the last frame: a large closing statement, ruled link columns and an oversized wordmark fading into the dark.

### Palette

| Token | Light | Dark |
|---|---|---|
| `--s-bg` | warm ivory `#F4F4EF` | obsidian `#080D0B` |
| `--s-ink` | obsidian `#080D0B` | ivory `#F4F4EF` |
| `--s-ink-2` (body) | `#29342F` | `#CFD8D2` |
| `--s-muted` | `#536259` (5.8:1 on ivory) | `#93AB9E` (8.0:1 on obsidian) |
| primary button | deep forest `#152B24` on ivory text | pale mint `#B5E4CC` with obsidian text |
| pulse base / light | forest 34 % / `#1D7A56` | sage `#829F90` 42 % / `#E4F8EE` |
| accent glow | pale mint 55 % | pale mint 11 % |
| alert (simulation only) | `#9A4A17` on `#F6E9DC` | `#F0B48A` on `#24170F` |

Muted sage `#829F90` is used only for lines and dots, never for text on ivory (contrast 2.6:1).

### Typography

- **Manrope Variable** (display): weight 500, tight tracking (−0.04 to −0.052 em), line-height 0.9–1.0; hero `clamp(3rem, 0.6rem + 9.6vw, 11rem)`, chapter titles `clamp(2.1rem, …, 4.4rem)`, footer wordmark weight 700 up to 36 rem.
- **Monospace** (system UI monospace): annotations, chapter numbers and panel labels, 10–11 px uppercase.
- **Instrument Serif Italic**: one editorial phrase per heading only ("A human story.", "One chronology.", "in order."). Never for body text.
- **Inter Variable**: navigation, body, UI. Eyebrows are 12 px, uppercase, +0.16 em.
- All three are self-hosted woff2 (SIL OFL 1.1); Manrope latin is preloaded.

### The hero (first viewport)

Centred composition, layered in depth: **"More than data."** (Manrope, up to 11 rem) sits *behind* the heart; the heart overlaps its lower half; **"A human story."** (Instrument Serif italic) sits *in front of* the heart's lower half. Supporting copy: "A more human approach to managing, protecting and understanding clinical information." (Headline revised 6 Dec 2026; previously "Every heartbeat. / Every record.", which remains the footer statement.) The heartbeat line crosses the viewport behind the heart, with a soft light travelling along it. Supporting copy and the Register / Sign in actions sit bottom-left; the illustration notice and the pause control bottom-right; annotations at the top corners; the chapter scale at the right edge. The header floats transparently over the hero and gains a hairline when scrolled.

### Layer model (home)

Inside `.x-story` (its own stacking context), all layers are `position: sticky; top: 0; height: 100vh` with `margin-bottom: -100vh`, so they take no space and stay in view while the chapters scroll:

| z | Layer | Contents |
|---|---|---|
| 0 | `.x-atmos` | radial lighting, grain, orbit rings, heartbeat line, panels *behind* the heart (dashboard, timeline, image, Sentinel, Intelligence) |
| 1 | hero line 1 | "More than data." |
| 2 | `.x-stage` | heart (still image + WebGL canvas), information pathways, record-type labels, panels *in front* (patient record, vital trends) |
| 4 | chapter copy | headings, text, actions, integrity simulation (only these receive pointer events) |
| 6 | `.x-overlay` | chapter scale (`nav aria-label="Chapters"`) |

### Chapters and choreography (cinematic mode)

One GSAP timeline, scrubbed by the story's scroll position (`ScrollTrigger`, scrub 0.9 s), drives the heart's pose (position, scale, rotation, material) and every stage element. Chapter heights are in viewport units (`100 / 125 / 155 / 175 / 175 vh`) and the timeline is rebuilt on resize.

| Chapter | Heart | Stage | Copy |
|---|---|---|---|
| 01 A human story | centred, 86 %, breathing "lub-dub" pulse (1.15 s); no butterflies at rest | heartbeat line, headline layering; on scroll, butterflies emerge from behind the heart (below) | hero |
| 02 Every record | moves left, rotates and recedes slightly (z −0.36, restored before 03) | the last butterflies fly on towards the copy; eight pathways draw from the heart to the eight record kinds AURA stores (registration … medical images) | right column |
| 03 AURA Clinical | centre-right, smaller | five real screenshots fly in from depth in a curved arc — two behind the heart, two in front, the dashboard as a slab behind it; orbit rings | lower left |
| 04 AURA Sentinel | moves left, turns silver; an icosahedral lattice "shield" forms around it | Sentinel screenshot behind the heart | right column with the interactive simulation |
| 05 AURA Intelligence | steps down and back, small | the Intelligence screenshot settles flat and level ("organised information"); the heart overlaps its corner | lower left |
| 06 Begin (after the story) | still image above the heartbeat line | — | centred closing statement and actions |

**Butterfly emergence (01 → 02).** Four original butterflies (procedural wing artwork: broad forewing over a scalloped hindwing, fine radiating veins, soft margin, faint eyespots; pale mint, ivory and jade in dark mode, deeper jade in light mode) share the heart's WebGL scene and depth buffer, so the heart genuinely hides them while they are behind it. A single scrubbed value `flight` (0 → 1 from 4 % of a viewport to 50 % past the start of chapter 02) drives them; each has its own window, size and curved path: it starts behind the heart, appears at its edge with folded wings, opens them into a calm beat with glide phases, and curves away up and to the right towards the record chapter, dissolving as the pathways draw. One small butterfly flies deeper in the scene, one larger one passes closer to the viewer. Four in total, emerging one at a time (staggered windows; the earliest leaves the frame as the last appears). Wing beats advance only while motion runs (Pause motion holds them still); positions follow the scroll only, so the sequence is fully reversible. No added scroll length and no pinning beyond the existing sticky stage.

Masked typography: every chapter heading line rises out of a mask as it enters; the hero lines leave through their masks as the story starts. Pointer movement tilts the heart slightly and moves the front and back panel layers in opposite directions (parallax, ±14 px). Lighting follows the heart.

### Heart rendering (`frontend/heart/heart-stage.js`)

Three.js 0.187 WebGLRenderer on a transparent, full-viewport canvas (DOM layers behind and in front stay visible). **Revision 3 (6 Dec 2026):** the body is one closed surface rebuilt from the anatomy (see `frontend/heart/README.md`) and drawn in three ordered passes — a depth-only pre-pass, then a single translucent "frosted jade" skin (`MeshPhysicalMaterial` with clearcoat, sheen and `RoomEnvironment` reflections; alpha 0.5 at the centre rising to 0.96 at the silhouette by a fresnel term; a soft emerald inner glow that brightens slightly with each beat; one soft key light), then the coronary arteries in relief, depth-tested against the pre-pass and faded where seen edge-on. Because only the outermost skin is shaded, no internal surfaces show and there are no transparency-sorting artefacts. The previous version layered back and front faces of overlapping chamber shells and showed the valves, which produced the fractured look. No transmission pass, no post-processing. Renders on demand only while visible and the tab is visible; DPR ≤ 1.5, lowered to 1 if frames are slow; falls back to the still image if rendering stays slow (> 50 ms frames for most of 150 frames) or WebGL is unavailable. The module and model are loaded at idle time after the page is interactive.

### Fallbacks

| Situation | Experience |
|---|---|
| ≥ 1024 px, motion allowed, JavaScript, WebGL | cinematic story with the WebGL heart and live butterflies |
| same, no WebGL or too slow | cinematic story with the still heart moving along the same path (no rotation); the pre-rendered "story" still (same heart with three butterflies) fades in with the flight value, never at the top |
| < 1024 px (mobile, tablet) | static editorial page: hero with the "story" still (heart and three butterflies) and layered headline; stacked chapters with inline screenshots; no WebGL download |
| `prefers-reduced-motion: reduce` | static editorial page with the "story" still; no scroll animation, no heartbeat loop, no smooth scrolling, no WebGL download; pause control hidden |
| JavaScript disabled | static editorial page with the "story" still; navigation expanded; theme switch hidden; simulation shows its verified state without controls |

`theme.js` adds `aura-cinema` before first paint when the media query matches; `site.js` removes it if GSAP or ScrollTrigger are unavailable.

### Integrity simulation

Unchanged from revision 1 (hardcoded fictional record, genuine demo HMACs, no requests, `role="status"`, focus management), now placed in the Sentinel chapter beside the shielded heart.

### Footer (all site pages)

Always dark (`#060A09`) with a low forest-green glow and grain: closing statement "Every heartbeat. *Every record.* Verified before it is shown.", three ruled columns (Explore, Account, Project with the university and synthetic-data notices), the asset credits, and an oversized "AURA" wordmark (Manrope 700, up to 36 rem) whose gradient fades into the background.

### Product screenshots

`static/img/product/*.webp`: real AURA pages captured from a separate throwaway installation seeded with `seed-demo` fictional patients and a generated "SYNTHETIC TEST IMAGE". Every screenshot carries a "Screenshot · … fictional" label; the Intelligence screenshot shows the demonstration provider's "not AI" banner. Only the active theme's images are downloaded.

### Removable Intelligence content

All Intelligence copy — its home chapter and panel, and on About AURA its architecture node, explanatory step, design-philosophy clause and design principle — lives in `templates/public/_intelligence.html` and renders only when the `intelligence` blueprint is registered; chapter and step numbering and the chapter scale adapt.

### About pages — art direction (revision 4, 6 Dec 2026)

Both pages share the home page's identity (palette, Manrope + Instrument Serif italic, monospace chapter numbers, glow and grain atmosphere, closing footer) without WebGL or new libraries: illustrations are inline SVG/HTML drawn with the site tokens (`templates/public/_ehr_art.html`).

**Rule: content is never hidden behind scroll timing.** Sections have natural height (no pinning, no tall sticky scenes). Everything is visible by default; with JavaScript and motion allowed, `site.js` marks blocks not yet seen (`html.aura-reveal`) and reveals each one once when it enters the viewport or has been scrolled past (`IntersectionObserver`; CSS transitions on opacity/translate; line drawings via `stroke-dashoffset`). Nothing is scrubbed or re-hidden. GSAP is used only for subtle parallax on decorative layers (glows, the hero heart, diagrams) at ≥ 1024 px. Reduced motion and no JavaScript show every finished composition immediately. Revision 3 (sticky, scroll-scrubbed scenes up to 175 vh) was replaced because it produced long, mostly empty screens.

**About EHR** — hero (definition, short explanation, section chips) beside an interactive illustration: six paper documents that become one structured record (plays once when first seen; a *Paper chart / Electronic record* switch toggles it; `--t` registered with `@property` so it transitions). Then:

| Section | Content | Visual / interaction |
|---|---|---|
| 01 What is an EHR | paper chart vs electronic record (limitations / capabilities); EHR, EMR, PHR | two comparison panels with an arrow; three term cards |
| 02 Why it matters | organisation, continuity, access, clinical workflows (benefits text kept) | four cards with icon, detail line and a pointer-following light |
| 03 How digital records connect care | the six kinds of information around the patient; captured → structured → connected → reviewed | network diagram that draws in; hovering a list item highlights its node; four-step flow with drawn progress lines |
| 04 Trust and protection | CIA; privacy, access control, integrity, audit trail; usability quote; AI risks; standards (no compliance claim) | four rings around a verified record; hovering a pillar card highlights its ring |
| 05 How AURA approaches this | principle → AURA counterpart (isolation, append-only history, verification before display, audit history, optional assistance) | mapping rows with drawn connectors; closing heart still and links to the home story and About AURA |

**About AURA** — hero "Technology is the tool. / *Humanity is the purpose.*" beside an abstract, lotus-like glass sculpture (`templates/public/_lotus.html`, decorative, `aria-hidden`; deliberately not a flower illustration, heart or medical image). It is inline SVG in three stacked layers sharing one viewBox — back petals; a luminous core with an inner radial light and fine filaments with glowing tips; low front petals — over a soft green-white glow, two faint ripple rings and two light trails. Petals are translucent gradients with brighter edges (glass), blended with `screen` in dark mode and `multiply` in light mode. Motion (only with motion allowed): a 9 s float with ±0.6° sway, slowly travelling light trails, twinkling filament tips and a few rising particles; the layers follow the pointer at different depths (fine pointers; −10 / +4 / +14 px) and the whole sculpture has gentle scroll parallax. A Pause motion control (hidden with reduced motion and without JavaScript) and off-screen detection stop the loops. The project note and the Pause motion control sit as a caption row under the hero actions; the headline also scales with viewport height so the hero fits short laptop screens (1366 × 768). Below 1024 px the sculpture sits above the headline at a smaller size. Then 01 What AURA is (pull quote, description, four key-fact tiles); 02 How AURA is built (layer buttons with `aria-pressed` that highlight the architecture diagram; hover previews); 03 The modules (Clinical, Sentinel, optional Intelligence as panels with real fictional-data screenshots, capability lists, slight 3-D tilt and light sweep on hover; each links to its chapter of the home story); 04 The Record Integrity Layer (write → sign → chain → verify cards, property chips, the honest boundary); 05 Local-first (reasons list and a "this computer" vs "internet" illustration: CDN, analytics and cloud storage crossed out); 06 Team; 07 Project facts.

**Team gallery ("Seven minds. *One vision.*").** Content: `app/public/team.py` (seven explicit entries with an example of a completed one). No names or contributions are invented: placeholders read "Team member 0N", "Role to be confirmed", "Contribution summary pending" with a "Profile pending" tag. Without a photo each panel shows an abstract line portrait (head-and-shoulders outline in concentric rings, one jade hue per member).

| Situation | Behaviour |
|---|---|
| ≥ 1024 px with JavaScript | seven panels in a row; hover (mouse, 90 ms intent) or focus expands a panel (flex-grow 1 → 4.6) while the others become narrow strips with number and vertical name; monochrome → colour; click anywhere on the panel or Enter/Space reveals details (`aria-expanded` / `aria-controls` → `role="region"`); Escape closes; arrows, Home, End move between members |
| < 1024 px | horizontally swipeable cards (scroll snap) with portrait, name, role and summary; tapping toggles the details |
| no JavaScript | the same swipeable cards with every detail shown |
| reduced motion | same behaviour without transitions |

### Assets and dependencies (public site only)

| Asset | Version | Licence | Use | Size |
|---|---|---|---|---|
| three.js (bundled into `js/heart-stage.js` with esbuild 0.28.2) | 0.187.0 | MIT | WebGL heart and butterflies | 562 KB (min.) |
| BodyParts3D heart (`vendor/bodyparts3d-4.0/aura-heart.glb`) | 4.0 | CC BY 4.0 — attribution in footer, `LICENSE.txt` and the GLB | heart geometry | 515 KB, 42 k triangles (rev. 3) |
| Heart stills (`img/heart/`, plain and `-story`) | rendered from the GLB (the `-story` variant adds the butterflies) | derived from BodyParts3D (CC BY 4.0); butterflies original | fallback, closing | 55–170 KB each |
| GSAP + ScrollTrigger | 3.15.1 | GreenSock Standard "No Charge" License | scroll choreography | 116 KB |
| Lenis | 1.3.30 | MIT | smooth wheel scrolling (fine pointers) | 22 KB |
| Manrope Variable, Instrument Serif | Fontsource 5.3.0 | SIL OFL 1.1 | display and editorial type | 116 KB |

SHA-256 hashes are in `vendor/MANIFEST.json`; npm registry integrity values matched at download (`frontend/heart/package-lock.json` pins the build tools).
