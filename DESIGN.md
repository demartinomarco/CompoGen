---
name: CompoGen
description: AI workbench that generates, verifies, and evaluates PlantUML component diagrams — the ICSA 2027 replication package as an interactive instrument.
colors:
  primary: "oklch(0.841 0.238 128.85)"
  primary-foreground: "oklch(0.405 0.101 131.063)"
  background: "oklch(1 0 0)"
  foreground: "oklch(0.153 0.006 107.1)"
  card: "oklch(1 0 0)"
  muted: "oklch(0.966 0.005 106.5)"
  muted-foreground: "oklch(0.58 0.031 107.3)"
  secondary: "oklch(0.967 0.001 286.375)"
  secondary-foreground: "oklch(0.21 0.006 285.885)"
  destructive: "oklch(0.577 0.245 27.325)"
  border: "oklch(0.86 0.008 106.5)"
  ring: "oklch(0.737 0.021 106.9)"
  sidebar: "oklch(0.988 0.003 106.5)"
  chart-1: "oklch(0.785 0.115 274.713)"
  chart-2: "oklch(0.585 0.233 277.117)"
  chart-3: "oklch(0.511 0.262 276.966)"
  chart-4: "oklch(0.457 0.24 277.023)"
  chart-5: "oklch(0.398 0.195 277.366)"
typography:
  title:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "1rem"
    fontWeight: 600
    lineHeight: 1.5
  brand:
    fontFamily: "Geist Mono Variable, monospace"
    fontSize: "1rem"
    fontWeight: 600
    letterSpacing: "-0.02em"
  label:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 600
    letterSpacing: "0.05em"
  body:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.625
  mono:
    fontFamily: "Geist Mono Variable, monospace"
    fontSize: "0.75rem"
    fontWeight: 400
rounded:
  sm: "0.27rem"
  md: "0.36rem"
  lg: "0.45rem"
  xl: "0.63rem"
  "2xl": "0.81rem"
  "4xl": "1.17rem"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.primary-foreground}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  button-outline:
    backgroundColor: "{colors.background}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  button-outline-hover:
    backgroundColor: "{colors.muted}"
  button-ghost-hover:
    backgroundColor: "{colors.muted}"
  button-secondary:
    backgroundColor: "{colors.secondary}"
    textColor: "{colors.secondary-foreground}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  button-destructive:
    backgroundColor: "oklch(0.577 0.245 27.325 / 0.1)"
    textColor: "{colors.destructive}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  badge:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.primary-foreground}"
    rounded: "1.17rem"
    height: "20px"
    padding: "0 8px"
  card:
    backgroundColor: "{colors.card}"
    rounded: "{rounded.xl}"
    padding: "16px"
---

# Design System: CompoGen

## Overview

**Creative North Star: "The Calibration Bench"**

CompoGen is a measurement instrument that happens to have an interface. The bench metaphor holds literally: every surface is a calibrated dial, every verdict is traceable to its model, backend, dataset, and calibration state, and the pipeline itself — thinking steps, tool calls, per-metric reports, leak filtering — is rendered rather than abstracted away. The voice is quiet confidence: a tidy, trustworthy bench with small moments of craft (the mono wordmark beside the logo, the one-pixel press on buttons, the sun/moon crossfade on theme change) instead of ornament.

Density is a feature, not a budget cut. Researchers scan metric tables, traces, and diagram panes at a glance, so controls stay compact (24–32px), section markers are uppercase micro-labels, and content planes are separated by hairlines, rings, and tonal wells rather than chrome. The workbench screens are two-pane instruments — specification in, diagram and trace out — with the experiment's knobs held in a dedicated configuration column.

Honesty is visual. Provisional and stale calibrations carry outline badges, mock mode badged "mock data" in the navbar, the leak-prevention source pill in emerald, and uncalibrated values labeled as such at the point of display. Nothing real-looking may appear uncalibrated, and nothing calibrated may appear unmarked.

**Key Characteristics:**

- Instrument Green is reserved for actions and identity; warm olive-tinted neutrals carry all chrome.
- Geist Mono is the readout voice for every measured value; Geist carries narrative.
- Flat surfaces: rings, hairlines, and tonal wells instead of shadows.
- UML-literal geometry on the diagram canvas (component boxes, lollipop interfaces).
- Provenance is always visible: status, calibration, and mock states are badged where they occur.
- Compact, scannable density with progressive column hiding on narrow screens.

## Colors

A warm, olive-tinted neutral field with one vivid action green, a cool zinc chip family, an indigo data ramp, and a semantic status palette.

### Primary

- **Instrument Green** (`colors.primary`): the action and identity color — default buttons, default badges, link text, sidebar primary accent. It appears on well under 10% of any screen; its rarity is the point.
- **Deep Pine** (`colors.primary-foreground`): the dark green set on Instrument Green fills and badges.

### Secondary

- **Cool Zinc** (`colors.secondary` / `colors.secondary-foreground`): the cool, near-achromatic chip and button family — the Stop button while a run is live, the admin badge. The only cool-hued neutral in an otherwise warm system, which is exactly why secondary chips read as "different kind of thing."

### Tertiary

- **Chart Indigo** (`colors.chart-1` … `colors.chart-5`): a five-step indigo ramp (hue ≈ 275–277) reserved for data visualization series. It never dresses chrome or controls.

### Neutral

- **Warm Paper** (`colors.background`, `colors.card`): pure white in light mode; the page and card planes.
- **Graphite Ink** (`colors.foreground`): warm near-black text (hue ≈ 107, chroma ≈ 0.006) — the warmth comes from hue, never from grey.
- **Olive Ash** (`colors.muted`, `colors.muted-foreground`): warm grey wells and secondary text — hover washes, muted panels, recessed trace wells.
- **Hairline** (`colors.border`, aliased by `colors.input`): the 1px separation that does most of the depth work in this system.
- **Fog** (`colors.sidebar`): the slightly lifted plane of the configuration column.
- **Signal Red** (`colors.destructive`): errors and invalid input; its soft form is a `destructive/10` wash with Signal Red text.
- **Ring** (`colors.ring`): the focus-ring color, drawn at 50% alpha, 3px.

### Status

Verdicts speak in the Tailwind status palettes directly, not in tokens: pass in green-700 (green-400 in dark), fail in red-700 (red-400 in dark), stale or warning in amber-700 (amber-400 in dark), and the leak-prevention source pill in emerald. Status colors are semantic events, never chrome.

**The dark bench.** The `.dark` token block inverts the system: Warm Paper becomes warm near-black Graphite, cards sit one tonal step above it, Instrument Green deepens and lifts for contrast on dark, and borders become white at 18–24% alpha. Theming is fully token-driven (mode-watcher); no component hardcodes a light-only color — the emerald leak pill carries explicit dark variants.

**The Action-Green Rule.** Instrument Green marks actions and identity only — never verdicts. Pass, fail, stale, and leak-protection speak in the status palettes above.

**The Warm-Neutral Rule.** Every chrome neutral carries the warm olive hue (≈ 107). Cool hues appear only in the zinc secondary chips and the indigo chart ramp.

## Typography

**Body Font:** Geist Variable (geometric grotesk)
**Brand / Readout Font:** Geist Mono Variable (monospace)

**Character:** A geometric grotesk for narrative paired with a monospace for every instrument readout. The pairing is the bench's voice: Geist speaks, Geist Mono measures. (Source Sans 3 is loaded in the stylesheet but unwired to any role; it stays dormant until intentionally adopted.)

### Hierarchy

- **Title** (Geist, 600, 1rem): toolbar page titles ("Generate", "Evaluate") and configuration panel headings.
- **Brand** (Geist Mono, 600, 1rem, tracking-tight): the wordmark beside the logo, and sheet/dialog/card titles — the mono voice announcing structure.
- **Label** (Geist, 600, 0.75rem, uppercase, 0.05em tracking, muted): section and field markers inside traces and metric groups ("Time", "Arguments", "Intrinsic · syntactic").
- **Body** (Geist, 400, 0.875rem, leading-relaxed for multi-line prose): specifications, thinking steps, descriptions.
- **Meta** (Geist, 400, 0.75rem, muted): char counts, token counts, timings — the quiet margins of the bench.
- **Mono readout** (Geist Mono, 400/600, 0.75rem): metric values, thresholds, π, item IDs, scores, PlantUML source, tool arguments.

**The Mono Voice Rule.** Every number the bench reports — raw values, thresholds, decisions with π, IDs, scores, code — is set in Geist Mono. Narrative stays in Geist. If a string is a measurement, it wears mono.

## Layout

The shell is a sticky 56px navbar (hairline below, `bg-background/90` with backdrop-blur) over a full-height `min-h-dvh` column. Workbench screens share one grammar: a toolbar strip (hairline below, 12px/20px gutters) carrying the page title, live state, and primary actions; then the working planes.

Generate and Evaluate are two-pane grids at `lg` and above (equal columns split by a hairline, output pane at least 60dvh), stacking vertically below it. The configuration column is a 320px right aside (384px at `xl`) with a left hairline on the Fog plane; below 1024px it becomes a right sheet. Below `md` the navbar collapses to a left sheet with the same links. Data and Manage are table-first and hide columns progressively (`md`, `lg` breakpoints) instead of wrapping.

Density is compact and consistent: 24–32px controls, 12–20px gutters, 4–8px gaps inside groups. Each scroll region owns its overflow — step lists cap at 40dvh with internal scroll, panels scroll independently — so the bench never fights for the page scroll.

## Elevation & Depth

Flat by default. Depth is drawn with three devices instead of shadows: rings (`ring-1 ring-foreground/10` on cards and dialogs), hairlines and borders for plane and toolbar separation, and tonal wells (`bg-muted/40`–`/50`, the Fog sidebar) for recessed content. Dialogs enter with a 100ms fade plus a 95→100 zoom (tw-animate-css) and carry no shadow lift. The single shadow in the system is `shadow-sm` on UML component nodes on the diagram canvas, where a node must read as a physical part sitting on the drawing.

**The Ring-Not-Shadow Rule.** Surfaces are flat at rest; separation is rings, borders, and tonal steps. Shadows appear only where an object must read as physical on the canvas.

## Shapes

One radius base — 0.45rem — scales the whole system: sm 0.27rem, md 0.36rem, lg 0.45rem, xl 0.63rem, 2xl 0.81rem, 4xl 1.17rem. Controls and inputs take `lg`; nav links and icon targets take `md`; cards, dialogs, and sheets take `xl`; badges and switch pills are full pills (`4xl`).

The diagram canvas keeps UML geometry literal: a component is a 2px-bordered rounded rectangle carrying a CSS-drawn component glyph (small rectangle with two side ports); a provided interface is an 18px solid-ring lollipop; an interface nobody provides is the same circle with a dashed Signal Red ring. The logo — three component boxes joined by gradient loop edges — is the fixed brand mark; its purple/orange/teal gradient stays inside the mark and is never extended into UI chrome.

**The UML Form Rule.** Diagram syntax stays UML-literal in shape and geometry on the canvas; decoration never enters the drawing.

## Components

### Buttons

- **Shape:** rounded-lg (0.45rem), 1px transparent border, `bg-clip-padding`.
- **Primary:** Instrument Green fill with Deep Pine text; 32px tall (h-8), 10px side padding, 14px medium type; anchors soften to 80% green on hover; press translates 1px down (`active:translate-y-px`) — the bench's tactile signature.
- **Focus / invalid:** 3px ring at 50% alpha in Ring color; invalid swaps to Signal Red ring and border.
- **Outline:** paper fill, Hairline border, muted wash on hover; the default secondary action (Save, Open in Evaluate).
- **Ghost:** no fill; muted wash on hover — icon toggles, navbar triggers, close buttons.
- **Secondary:** Cool Zinc fill — used for live-state actions like Stop.
- **Destructive:** Signal Red at 10% wash with Signal Red text; deepens on hover.
- **Sizes:** xs 24px, sm 28px, default 32px, lg 36px; icon variants square (icon-xs 24 / icon-sm 28 / icon 32 / icon-lg 36).

### Badges

- **Style:** 20px pill (rounded-4xl), 12px medium type, 8px side padding; default is Instrument Green, outline is Hairline border on paper, secondary is Cool Zinc, destructive is a red wash.
- **State:** 10px outline badges carry provenance — "provisional", "stale calibration", status strings; the navbar's "mock data" badge is the system's honesty marker.

### Cards / Panels / Dialogs

- **Corner Style:** rounded-xl (0.63rem).
- **Background:** card/popover planes; depth via `ring-1 ring-foreground/10`, never shadow.
- **Internal Padding:** 16px (dialogs p-4, cards py-4 with 16px content gaps); small cards tighten to 12px.
- **Config panel:** Fog aside with a left hairline and an 44px header row (title + ghost close); content scrolls under the header.

### Inputs / Fields

- **Style:** h-8 (32px), rounded-lg, Hairline border, transparent fill (dark: input at 30%), 10px side padding, 14px type; textareas grow with content (`field-sizing-content`, min 64px) and drop to 12px/relaxed leading for the specification editor.
- **Focus:** border shifts to Ring with the 3px/50% ring; placeholder in Olive Ash.
- **Error / disabled:** Signal Red border and ring on invalid; 50% opacity and pointer cutoff when disabled.

### Switches

- **Style:** pill track with a translating circular thumb; checked state takes Instrument Green in dark, paper in light; 24px default / 18px small sizes.

### Navigation

- **Style:** sticky 56px bar; links are 14px medium pills (rounded-md, 12px/6px padding) in muted type, taking an Olive Ash wash plus full-ink type when active (`aria-current="page"`); hover is the same wash.
- **Icon targets:** 36px square ghost buttons with tooltips; external links open in a new tab.
- **Mobile:** left sheet (288px) with the same link list and logo header.

### Icons

- **Size ladder:** 16px (`size-4`) is the default for every standalone and row-level icon — tooltip/info triggers, close/dismiss buttons, per-row capability and metric markers, hint icons, legend rows. It matches the 16px checkbox, the select caret and the default button icon, so one row of chrome never mixes sizes.
- **14px (`size-3.5`) is reserved for compact containers:** icons inside 24–28px controls (e.g. the size-6 ghost dismiss button in the adjustments alert). Checkbox and badge glyphs keep their primitives' own compact sizes (14px and 12px) and are not part of the ladder.
- **12px (`size-3`) does not appear in app-level sidebar/form markup** — it only survives inside the primitives that define it (badge glyph, xs/icon-sm button default).

### Agentic Trace (signature)

The visible self-correction loop. Each step is a stack of uppercase micro-labels over Geist Mono values: thinking steps as muted prose, tool arguments and outputs in bordered `bg-muted/50` mono wells, search hits in divided bordered lists with mono dataset/score metadata, and a rounded result pill — green wash for Passed/Success, red wash for Failed. Expand/collapse chevrons rotate 90°.

### Metric Report (signature)

Calibrated verdicts as grouped instrument cards. Metric groups open under uppercase labels (Intrinsic · syntactic, …); each metric is a rounded-lg bordered card: name plus provenance badges (provisional, stale calibration) on the left, verdict glyph on the right — lucide Check in green, X in red, Minus in muted — and a three-column definition grid (raw value, threshold, π) set entirely in mono. Stale calibrations surface an amber notice box and mark values "uncalibrated" inline.

### Diagram Canvas (signature)

Code / Image / Graph views of every generated diagram inside a rounded-lg bordered well. The Graph view renders UML-literal nodes (see Shapes) over a pan/zoom surface; the Code view is a shadowless mono textarea; the Image view proxies the sandboxed PlantUML server.

### Leak-Prevention Badge (signature)

The emerald pill next to a loaded source item: shield-check icon, truncated title, clear button. It is the system's only hardcoded chromatic exception (emerald-50/900 light, emerald-950/200 dark) because it announces a product guarantee — the source item and its variants are excluded from every example and search — and it must never be confused with chrome.

## Do's and Don'ts

### Do:

- **Do** keep controls at bench density: 24–32px heights, 12–20px gutters, 4–8px intra-group gaps.
- **Do** set every measured value — metrics, thresholds, π, IDs, scores, code — in Geist Mono.
- **Do** mark sections and fields with 12px uppercase, semibold, muted, 0.05em-tracking labels.
- **Do** separate planes with hairlines, rings, and tonal wells; keep surfaces flat.
- **Do** show provenance where a number appears: calibration status badges, "uncalibrated" labels, the mock-data navbar badge.
- **Do** theme through the token blocks only; dark mode must arrive by swapping tokens, never by component overrides.
- **Do** use lucide icons for app surfaces (phosphor only where shadcn/ui ships it).

### Don't:

- **Don't** use Instrument Green for verdicts or status; it is the action color only.
- **Don't** introduce shadows for elevation; the canvas node shadow is the sole exception.
- **Don't** wire Source Sans 3 into any role until it is deliberately adopted; it ships dormant.
- **Don't** add a third icon family beyond lucide and phosphor.
- **Don't** extend the logo's purple/orange/teal gradient into UI chrome or charts.
- **Don't** build marketing heroes, mascot illustrations, or emoji-as-UI inside the app; verdicts use lucide Check/X/Minus.
- **Don't** break the 0.45rem radius base with one-off radii; the badge/switch pill is the only deliberate outlier.