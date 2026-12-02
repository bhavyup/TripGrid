---
name: TripGrid
description: Out-of-core analytical query engine over NYC TLC Yellow Taxi; nocturnal archival grid, one accent, measured not claimed.
colors:
  ground: "#121110"
  ground-2: "#171512"
  panel: "#1a1815"
  line: "#2c2925"
  line-soft: "#22201d"
  bone: "#e9e3d6"
  bone-dim: "#a79e8d"
  bone-faint: "#8a8474"
  amber: "#ffb224"
  amber-dim: "#8a6414"
  on-amber: "#141210"
typography:
  display:
    fontFamily: "Archivo, Helvetica Neue, Arial, sans-serif"
    fontSize: "clamp(40px, 5vw, 72px)"
    fontWeight: 900
    lineHeight: 0.96
    letterSpacing: "-0.035em"
  headline:
    fontFamily: "Archivo, Helvetica Neue, Arial, sans-serif"
    fontWeight: 900
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Archivo, Helvetica Neue, Arial, sans-serif"
    fontWeight: 700
  body:
    fontFamily: "Archivo, Helvetica Neue, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "IBM Plex Mono, SFMono-Regular, Consolas, monospace"
    fontSize: "11px"
    fontWeight: 500
    letterSpacing: "0.14em"
  serif:
    fontFamily: "Fraunces, Georgia, serif"
  mono:
    fontFamily: "IBM Plex Mono, SFMono-Regular, Consolas, monospace"
rounded:
  none: "0"
  full: "50%"
spacing:
  hairline: "1px"
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
components:
  button-primary:
    backgroundColor: "{colors.amber}"
    textColor: "{colors.on-amber}"
    rounded: "{rounded.none}"
    padding: "12px 24px"
  button-primary-hover:
    backgroundColor: "{colors.amber}"
    textColor: "{colors.on-amber}"
    rounded: "{rounded.none}"
    padding: "12px 24px"
  cmd-run:
    backgroundColor: "{colors.amber}"
    textColor: "{colors.on-amber}"
    rounded: "{rounded.none}"
    padding: "12px 24px"
  input-field:
    backgroundColor: "{colors.ground-2}"
    textColor: "{colors.bone}"
    rounded: "{rounded.none}"
    padding: "8px 12px"
  chip:
    backgroundColor: "{colors.ground-2}"
    textColor: "{colors.bone-dim}"
    rounded: "{rounded.none}"
    padding: "4px 8px"
---

# Design System: TripGrid

## Overview

**Creative North Star: "Nocturnal archival grid"**

TripGrid is a **nocturnal archival grid**: Swiss-editorial structure on warm near-black, **1px hairlines instead of boxes, type does the work, ONE accent (taxi amber) used for meaning only.** Voice is **measured, honest, no fast-but-wrong, "measured not claimed,"** matching `PRODUCT.md`. The visual job of a dense **Operate** console is scanability, consistency, real usage scene over expression; product truth (real NYC TLC partitioned Parquet, hard 2 GB ceiling, DuckDB parity) outranks decoration. `docs/DESIGN.md` (repo-root `docs/`) carries product narrative and is **separate + not modified**; this file is strictly visual.

**Reconciliation note (honest drift, verified in source):** the incumbent `docs/DESIGN.md` states **"no shadows, no gradients, no rounded corners, no second hue"** and `index.css` header repeats it, but current `web/src/index.css` actually uses **`box-shadow`**, **3D `perspective`/`rotateX`/`rotateY`, `border-radius:50%`, `filter:blur`, `mask-image`, `linear-gradient`, `repeating-linear-gradient`, and an appended motion layer**, and `docs/DESIGN.md` says **"No code written yet."** while the app is complete. **Confirmed world name + voice kept**; actual elevation/rounding recorded; stated no-shadow rule noted as **drift vs implementation**, not silently erased. Dataset size in `docs/DESIGN.md` (`~1.5B`, `~95M`, `2009-2025`) conflicts with verified `meta.total_rows`=1,860,520,505, 213 months, `PRODUCT.md`; **this file uses real verified values only.** `Q1-Q4`,`8T`,`ANALOG`/`DIGITAL 8T`,`PARITY LOCK`,synthetic instrumentation removed (#1-#5); `docs/DESIGN.md` `Q1-Q4` reference is stale.

**Key Characteristics:**
- Nocturnal warm near-black `--ground`, bone text, hairlines, **one amber accent** (no second hue invented).
- `color-scheme: dark`; no `prefers-color-scheme`/light (dark-only; not a defect).
- **≥11px** functional text floor (was `undersized-ui-text`); `text-wrap: balance` headings / `pretty` body.
- **WCAG 1.4.3** contrast; `--bone-faint` raised `#6f695d→#8a8474` (≥4.5:1); `.pipe-num` `opacity→1`.
- Honest **system-status** + provenance rendered (`role=status`, `aria-live`, `under_ceiling`, `cached`, `partitions_pruned`, `result.gate`).
- ARIA keyboard (roving, `tabpanel`, `aria-controls`, `aria-live`, skip link, `<main>`); `prefers-reduced-motion` (targeted); `aria-hidden`.
- Heavy-but-controlled motion; **not** flat-only despite stated rule.

## Colors

**Palette character:** warm near-black archival dark + bone + a single taxi-amber accent; no invented hue.

### Primary
- **Taxi Amber** (`#ffb224` `--amber`): the **only accent**; action, selection, status, wayfinding, `Role=action`. Amber text on dark ≥4.5:1. `.pipe-step.active`, `.pipe-step.done`, `cmd-run`, `run-again`, focus.
- **Amber Dim** (`#8a6414` `--amber-dim`): **non-text** borders / `background` / `fill` (≥3:1); **not** `color` for text.

### Neutral
- **Ground** (`#121110` `--ground`): page background; `html background`.
- **Ground 2** (`#171512` `--ground-2`): recessed surfaces.
- **Panel** (`#1a1815` `--panel`): elevated panels (strictest bg for contrast; `--bone-faint` ≥4.5 here).
- **Line** (`#2c2925` `--line`): 1px hairline borders/dividers.
- **Line Soft** (`#22201d` `--line-soft`): faint separators.
- **Bone** (`#e9e3d6` `--bone`): primary text. **Bone Dim** (`#a79e8d` `--bone-dim`): secondary text. **Bone Faint** (`#8a8474` `--bone-faint`): muted/label text (was `#6f695d`; ≥4.5:1).
- **On Amber** (`#141210`): text on amber. (`#1a1815` etc. for contrast context.)

### Named Rules
**The One Voice Rule.** The single accent `--amber` is used **for meaning only** (action/selection/status); no second hue is introduced. 
**The Hairline Rule.** Structure is **1px `--line`/`--line-soft` hairlines**, not boxes. 
**The Contrast Rule.** Normal text **≥4.5:1**, large **≥3:1**, non-text **≥3:1**; `--bone-faint` `#8a8474` chosen to pass on `--ground`/`--ground-2`/`--panel`; `--amber-dim` non-text only; don't rely on color alone.

## Typography

**Display Font:** Archivo (fallback Helvetica Neue, Arial, sans-serif) 
**Body Font:** Archivo (fallback Helvetica Neue, Arial, sans-serif) 
**Label/Mono Font:** IBM Plex Mono (fallback SFMono-Regular, Consolas, monospace) 
**Serif Accent:** Fraunces italic (fallback Georgia, serif) for `.serif-i` (display emphasis only; **h1 `.display` itself is Archivo normal-900**, not italic-serif).

**Character:** Archivo = precise grotesk for display/body; IBM Plex Mono = technical labels/data/measurement; Fraunces italic = editorial accent. Fonts via Google `display=swap` + `preconnect`. `color-scheme:dark`. No invented faces. `web` test unaffected.

### Hierarchy
- **Display** (Archivo 900, `clamp(40px,5vw,72px)`, ~0.96; below 406px `clamp(30px,9.7vw,40px)` so the longest line stays inside the frame): hero `1.86 billion trips`. `.display`. Long headline set smaller; `oversized-h1` cleared.
- **Headline** (Archivo 900): section h2/h3. `text-wrap:balance`.
- **Title** (Archivo 700): preset/card titles. `text-wrap:balance`.
- **Body** (Archivo 400, 15px, ~1.55): prose; `text-wrap:pretty`; `.bnote`; keep ~45–75ch where possible.
- **Label** (IBM Plex Mono 500, **11px**, `0.14em`, uppercase): micro-caps `.label`,`.mono-xs`,`.dkey`,`.theater-kicker`,`.cmd-*`,`.section-head`,`.n`. `text-wrap:pretty`. 
- **Mono/Data** (IBM Plex Mono, tabular-nums): metrics, `mem`,`pmatrix`,`k8`,`nyc-coord`,`receipt`.
- **Floor: nothing functional `<11px`.** (synthetic `nyc-coord` raised; `opacity` not lowered to fake smallness.) `sup` exempt.

### Named Rules
**The Floor Rule.** Functional text **≥11px**; `undersized-ui-text` must stay clean. 
**The Role Rule.** Fewest roles/families; combine size+weight+space+tone, not size alone. 
**The Wrap Rule.** `text-wrap:balance` headings, `text-wrap:pretty` body. 
**The Dark-On-Dark Rule.** Light text on dark gets slightly more line-height, a touch more tracking, one more weight if the face needs it.

## Layout

- **Single-page `Operate` console** `<main id="main">`, skip link, `<header>`/`<nav>`, `<section aria-label>`, `<footer>`. 
- **Frame** warm `--ground`; sections `01`, `02`, `03`, `section-head`. 
- **Dense but grouped:** `hairline` + `role=region`, `cmdbar`, `.inst-deck`, `.petal-bay`, `.preset-split`, `.theater-grid`, `.pmatrix`, `.runstats`, `.receipt-extras`. 
- **Responsive:** breakpoints `@media 1080/1180/1039/820/640/560`, `@container`, `clamp`, `ResizeObserver`, `RadialDial` `isCompact <1040`, scrollable strips `pgrid-scroll`/`zonelist`/`.dial-compact-rail`, `sticky`, `text-overflow`. **No RTL** (`lang=en`, no `dir`). 
- **Spacing:** hairline 1px + `xs`, `sm`, `md`, `lg`, `xl`; not a strict global 4px scale in this incumbent 4-gen CSS. 
- **Motion layer separate** appended; `@media prefers-reduced-motion`. 

## Elevation & Depth

**Not flat-only.** Honest drift vs `docs/DESIGN.md`/`index.css` header "no shadows". Current `web/src/index.css` uses **`box-shadow`** (`0 18px 34px`, `0 22px 30px`, `inset 0 0 0 1px var(--amber)`, `0 0 8px rgba(255,178,36,.55)`), **3D `perspective`/`rotateX`/`rotateY`, `@keyframes`, `filter:blur`, `mask-image`, `linear-gradient`, `repeating-linear-gradient`.** Depth = tonal layering `--ground`→`--ground-2`→`--panel` + 1px hairline + select shadows + `orb`/`dp-card`/`mem` theater. 

### Shadow Vocabulary (carried in sidecar; not frontmatter `shadows` key)
See `.impeccable/design.json` `extensions.shadows`. 

### Named Rules
**The Hairline-First Rule.** Prefer 1px hairline + tonal layer; shadow is selective (orbital/theater/dp-card), not blanket. *(Current code exceeds this; recorded honestly.)*

## Shapes

**Corner/radius:** **square by default** (`rounded.none`); `border-radius` not used for softness; **`border-radius:50%`** only for `.dot`/circle theater marks; **`rounded.full`.** Borders 1px `--line`. No nested cards. **Conflict:** `docs/DESIGN.md`/header say no rounded; code has `border-radius:50%`. 

## Components

**Operate console.** (Sidecar has self-contained snippets.)

### Buttons
- **Primary** `cmd-run`/`run-again` `button-primary`: **amber `#ffb224`, `#141210`, square, padding ~12px 24px, `transition`, `focus-visible`, `inert`/`disabled` while running; `Cmd+...`.** `.cmd-fresh`,`.ready-run`. 
- **Secondary/Ghost** `.btoggle`,`.chip`,`.cat-tab`,`.dossier-action`,`.linkbtn`,`.csv-btn`,`.cmd-fresh`: hairline `--line`, bone, amber on `.on`, square. 
- **`role=tab`** (`RadialDial`,`cmd-modes`,`cat-rail`,`ftabs`,`geo`,`zone`,`sched`,`petal`): roving `tabIndex`, arrows, `aria-selected`, `aria-controls`, `role=tabpanel`, native keyboard. 
- **`role=switch`.** `aria-checked`,`aria-label`. 

### Inputs / Fields
- **`.bselect`,`.binput`,`.zone-search`,`.bbay input`,`.sr-only`,...** `color-scheme:dark`, hairline, `--ground-2`, `focus-visible`, `aria-label`, **`<label>`/`aria-label`** (`.bselect` now labeled), `::selection`, custom `color-scheme`. No `<img>`. 
- **`role=listbox`.** `role=option`. `aria-selected`. 

### Cards / Containers
**Square hairline** `panel`, not nested. `.pcell`,`.bbay`,`.dossier`,`.preset-dossier`,`.mem-scope`,`.k8-synth`,`.stencil`. 

### Signature Components
- **Gate** `cmd-gate`,`GATE REFUSED`,`role=alert`,`aria-live`,preflight `ValidateResult`,`GateReport`. 
- **EngineTheater** `RadialDial`,`StencilNycMap`,`pmatrix`,**honest** `mem` (`mem-ceil-line`, no synthetic waveform; `MEMORY · 2 GB CEILING`,`ROWS SCANNED`,`aria-hidden` shells),`PIPELINE_STEPS Partition→Prune→Compute→Prove`,`hudAct`,`motion`. **Kept theater.** 
- **`.runstatus`,`.receipt-extras`,`.gate-banner`.** `role=status`,`aria-live`,`role=alert`. 
- **RadialDial.** `role=tablist`,`hud-core role=tabpanel`. 

## Do's and Don'ts

### Do:
- **Do** use `--amber` **only for meaning**; keep `#141210` on-amber. 
- **Do** keep 1px hairline `--line`, warm near-black, dark. 
- **Do** keep functional text **≥11px** + `text-wrap`. 
- **Do** keep **WCAG AA** contrast; `--bone-faint #8a8474`. 
- **Do** keep honest status + provenance; **no synthetic readings**; `aria-live`; `role=alert`. 
- **Do** keep `prefers-reduced-motion`. 
- **Do** preserve `docs/DESIGN.md` separately; real verified numbers. 
- **Do** `role=tablist`,`role=tabpanel` keyboard; `aria-hidden`. 

### Don't:
- **Don't** invent hue/identity; don't invent data/benchmarks; **don't rely on color alone**. 
- **Don't** silently overwrite `docs/DESIGN.md`. 
- **Don't** say `No code written yet` / `Ninety Million` / `Q1-Q4` / `8T` / `ANALOG`; real `1.86 billion`, `Partition→Prune→Compute→Prove`, `W0-W7`. 
- **Don't** ship synthetic instrumentation (`memTrace`,`k8Threads`,`liveRowsOdometer`,`PARITY LOCK`). 
- **Don't** use `opacity` to fake contrast. 
- **Don't** nest cards. 
