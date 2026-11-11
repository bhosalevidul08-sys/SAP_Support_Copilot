---
name: SAP Support Copilot
description: The three-part carbonless form set — a pre-printed box grid, carbon copies that own whole regions, and a signed or unsigned box for every generated sentence.
colors:
  cool-paper: "#f6f8f7"
  file-copy: "#fbfcfb"
  file-copy-inert: "#f6f8f7"
  ink-rail: "#15202b"
  ink-rail-ink: "#ccdae1"
  ink-rail-ink-strong: "#ffffff"
  ink-rail-line: "#26353f"
  content-ink: "#15202b"
  content-ink-soft: "#4a5a66"
  dropout-blue-rule: "#cfe1e6"
  dropout-blue-rule-strong: "#5a93a5"
  rule-closing: "#15202b"
  copy-2-canary: "#f4ebc0"
  copy-3-pink: "#f6dad6"
  accent-teal: "#19606f"
  accent-teal-on: "#ffffff"
  accent-teal-soft: "#e7f1f3"
  handstamp-red: "#93291a"
  handstamp-red-soft: "#fbeeec"
  warn-on-ink: "#f4ebc0"
  good: "#2b5e3f"
  good-soft: "#e9f2ec"
typography:
  label:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "11px"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0.1em"
  body:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
  title:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.35
  copy-figure:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "21px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.015em"
  page-title:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: 1.3
  article-title:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "17px"
    fontWeight: 600
    lineHeight: 1.3
  record-code:
    fontFamily: "'Cascadia Mono', 'Cascadia Code', Consolas, 'SF Mono', Menlo, ui-monospace, monospace"
    fontSize: "19px"
    fontWeight: 600
    lineHeight: 1.3
  stack-label:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "16px"
    fontWeight: 600
    lineHeight: 1.3
  subhead:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "14px"
    fontWeight: 600
    lineHeight: 1.35
  dense:
    fontFamily: "'Segoe UI Variable Text', 'Segoe UI', -apple-system, BlinkMacSystemFont, system-ui, 'Helvetica Neue', Arial, sans-serif"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: 1.55
  mono:
    fontFamily: "'Cascadia Mono', 'Cascadia Code', Consolas, 'SF Mono', Menlo, ui-monospace, monospace"
    fontSize: "11px"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  none: "0px"
spacing:
  cell: "24px"
  xs: "4px"
  sm: "7px"
  md: "9px"
  lg: "14px"
components:
  button-primary:
    backgroundColor: "{colors.content-ink}"
    textColor: "{colors.file-copy}"
    rounded: "{rounded.none}"
    padding: "6px 10px"
  button-primary-hover:
    backgroundColor: "{colors.content-ink-soft}"
    textColor: "{colors.file-copy}"
    rounded: "{rounded.none}"
    padding: "6px 10px"
  button-ruled:
    backgroundColor: "{colors.file-copy}"
    textColor: "{colors.content-ink}"
    rounded: "{rounded.none}"
    padding: "6px 10px"
  button-ruled-hover:
    backgroundColor: "{colors.accent-teal-soft}"
    textColor: "{colors.content-ink}"
    rounded: "{rounded.none}"
    padding: "6px 10px"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.content-ink-soft}"
    rounded: "{rounded.none}"
    padding: "6px 10px"
  field:
    backgroundColor: "{colors.file-copy}"
    textColor: "{colors.content-ink}"
    rounded: "{rounded.none}"
    padding: "7px 9px"
  badge-plain:
    backgroundColor: "{colors.file-copy}"
    textColor: "{colors.content-ink-soft}"
    rounded: "{rounded.none}"
    padding: "1px 6px"
  badge-stamp:
    backgroundColor: "{colors.handstamp-red-soft}"
    textColor: "{colors.handstamp-red}"
    rounded: "{rounded.none}"
    padding: "1px 6px"
  badge-accent:
    backgroundColor: "{colors.accent-teal-soft}"
    textColor: "{colors.accent-teal}"
    rounded: "{rounded.none}"
    padding: "1px 6px"
  nav-rail:
    backgroundColor: "{colors.ink-rail}"
    textColor: "{colors.ink-rail-ink}"
    rounded: "{rounded.none}"
    width: "168px"
  nav-rail-active:
    backgroundColor: "{colors.copy-2-canary}"
    textColor: "{colors.content-ink}"
    rounded: "{rounded.none}"
---

# Design System: SAP Support Copilot

## Overview

**Creative North Star: "The Three-Part Carbonless Form Set."**

The world is a paper form on a desk, imaged in triplicate. The cool-white file copy
(`#f6f8f7`) is the work ground; a box grid printed in drop-out blue (`#cfe1e6`, 24px
cell) is the visible armature everything else is laid onto; blue-black content ink
(`#15202b`) is what the analyst and the model fill in; canary (`#f4ebc0`) and pink
(`#f6dad6`) are whole-region copy fields rather than accent chips — they carry the
second and third carbon copy of the routing cascade, not a decorative tint. One
handstamp red (`#93291a`) marks a box the form cannot vouch for yet — unverified,
ungrounded, declined — and stays calm rather than alarmed. One teal (`#19606f`)
carries selection, links and the accent bar. Zero corner radius, zero shadow, zero
texture or gradient, hairline rules only: the system is recognisable with all content
removed, by the grid, the copy fields and the stepped offset of a carbon stack alone.

Confirmed visual rejections, carried from `PRODUCT.md`: no generic SaaS hero, no
purple/blue gradient, no glassmorphism, no emoji, no oversized rounded cards, no SAP
Fiori imitation. The build adds its own, specific to the form-set device: no paper
texture, torn edge or drop-shadow — the carbon-copy device is drawn with flat colour
fields and a 7px vertical step, never a skeuomorphic rendering of paper.

**Key Characteristics:**
- A pre-printed box grid (`.pre-printed`, drop-out-blue hairlines on a 24px cell) as
  visible structure, not a background decoration.
- Whole-region copy colour (canary, pink) standing in for a pipeline stage, never a
  status accent.
- One handstamp red reserved for "cannot be trusted yet"; one teal for interaction.
- Three type voices from one system stack: an 11px uppercase tracked label voice, a
  13px body voice, and a tabular-numeral mono voice for every id, code and figure.
- Flat at rest: no radius, no shadow, no texture; the one authored motion moment is
  the source drawer's entrance.

## Colors

The palette is paper and ink, not brand colour: every hue names a part of the form,
and the one warm accent (teal) is reserved for the system's own interaction, not
decoration.

### Primary
- **Accent Teal** (`#19606f` light / `#74c3d4` dark): the drop-out blue of the grid,
  intensified, used only for links, the confidence bar's fill, selection and focus.
  Carried as `--accent` / `--focus`.

### Secondary
- **Copy 2 — Canary** (`#f4ebc0` light / `#4a4020` dark): the destination copy's whole
  field in the routing cascade, and the active nav-rail destination's inverted ground.
  Never used as a highlight chip outside those two roles.
- **Copy 3 — Pink** (`#f6dad6` light / `#4f2d29` dark): the tier copy's whole field.
  Same rule: a pipeline stage's region, not a decorative tint.

### Tertiary
- **Handstamp Red** (`#93291a` light / `#e89287` dark): the one mark for a box the
  system cannot vouch for — `Unverified` message codes, stripped/invented citations,
  uncited resolution steps, the fallback-routing note's sibling concerns. Deliberately
  calm (soft-background chip, hatch fill, never a filled alarm block).
- **Good** (`#2b5e3f` light / `#8ccfa6` dark): reserved for the model-reachable health
  dot; not used elsewhere, so it never competes with the handstamp for "something is
  wrong" attention.

### Neutral
- **Cool-White Ground** (`#f6f8f7` / `#121a20` dark): the desk the set lies on, under
  the box grid.
- **File Copy** (`#fbfcfb` / `#1b242b` dark): copy 1's own field ground — the ground
  of every ordinary `.field`.
- **Blue-Black Ink** (`#15202b` / `#e7eef1` dark): body text and the shell's filled-in
  content.
- **Ink-2** (`#4a5a66` / `#a2b2bc` dark, 6.5:1 / 7.2:1 on `--sheet`): secondary text,
  labels in their resting state, metadata.
- **Dropout-Blue Rule** (`#cfe1e6` / `#2a3a44` dark): the pre-printed grid and ordinary
  field rules.
- **Rule-2** (`#5a93a5` / `#637d8c` dark): a field's own ruled edge, measured
  3.3:1 light and 3.6:1 dark against `--sheet`, so it clears WCAG 1.4.11's 3:1
  non-text requirement — which the earlier value (`#6aa3b4`, 2.7:1) did not. In
  a design made entirely of hairline boxes the hairline is what identifies a
  field, so this edge is load-bearing, not decorative.
- **Rule-3** (`#15202b` / `#7d98a5` dark): a closing rule — table heads, the carbon
  stack's own copy borders, the nav rail's header/footer dividers.
- **Ink Rail** (`#15202b` / `#0d1317` dark): the permanent nav rail's own ground,
  independent of the light/dark page ground so the rail always reads as the binding
  margin of the set.

### Named Rules
**The Whole-Region Rule.** Canary and pink are never spot accents or highlight chips.
Each owns an entire field — a carbon copy, an active nav destination, a cited SOP
step — because the form's carbon paper covers a whole sheet, not a corner of one.

**The One Handstamp Rule.** Red appears for exactly one category of meaning across the
whole system — a box the system does not yet vouch for (unverified, ungrounded,
stripped, declined) — never for a second, unrelated "danger" or "error" sense. If a
future screen needs a different kind of warning, it gets a new named token, not a
reuse of `--stamp`.

## Typography

**Body / Label / Title Font:** `"Segoe UI Variable Text", "Segoe UI", -apple-system, BlinkMacSystemFont, system-ui, "Helvetica Neue", Arial, sans-serif`
**Mono Font:** `"Cascadia Mono", "Cascadia Code", Consolas, "SF Mono", Menlo, ui-monospace, monospace`

**Character:** A workhorse UI pairing, deliberately unauthored. Both are system
stacks — no web-font request is made at runtime, because a fetch to a font host would
break the project's free-and-local hard constraint, and a plain OS face is the right
object for a form anyway. This is a system rule, not a placeholder: do not add a
hosted or bundled display face later to "finish" the type system.

### Hierarchy
- **Copy figure** (600, 21px, 1.3, -0.015em): the one large number in the system —
  each carbon copy's resolved label (module / destination / tier name) in the routing
  cascade. Clamped to 2 lines; nowhere else gets this size.
- **Title** (600, 15px, 1.35): record headings inside the source drawer, resolution
  summary, panel titles.
- **Body** (400, 13px, 1.5): the default text size for the whole application; also the
  resolution step and record-row text at 12.5px where density requires it.
- **Label** (600, 11px, letter-spacing 0.1em, uppercase): the pre-printed voice —
  field labels, badges, the nav rail's section headers. This is the system's 11px
  floor; measured 5.40–7.22:1 contrast in both themes, never set smaller.
- **The rest of the shipped ramp.** The four voices above are the system's
  argument; these are the sizes the shell and the records actually use, recorded
  so a later pass does not read them as drift: **20px** page title (the header
  strip's `h1`), **19px** mono for a record's SAP identifier, **17px** a rendered
  KB article's own title, **16px** a carbon copy's resolved label, **14px** the
  rail's product name and a record subhead, **12.5px** the density step for step
  text and record rows. There is deliberately no 12px: 12 and 12.5 coexisting is
  drift, not a step, and every instance was normalised to 12.5px.
- **Mono** (400, 11–13px, tabular numerals): every id, SAP message code, SOP step
  number, confidence percentage and timing figure. `font-variant-numeric: tabular-nums`
  is set globally on `body`, not per-component, so a streaming cell never reflows its
  neighbour.

### Named Rules
**The System-Stack Rule.** Fonts are OS stacks, not a web-font load. Do not add a
font-host request (Google Fonts, a bundled `@font-face`) to this system: it would
violate the free-and-local constraint this project exists under. This is a deliberate
decision recorded for future maintainers, not an unfinished detail.

**The Tabular-Figure Rule.** Any number that can change while a user is reading it —
a confidence percentage, a streaming token count, a KPI — is set in tabular numerals.

## Layout

A fixed, non-reflowing laptop layout, 1280–1680px, no responsive breakpoint below that
and no phone or tablet layout owed (`PRODUCT.md`'s confirmed laptop-only scope). The
shell is a permanent 168px ink-rail nav (no collapse) plus a 52px header strip, with
the work area filling the remainder. The work area sits on `.pre-printed`, the box
grid at a 24px cell, visible under every field.

The triage screen composes three fixed-width bands rather than a fluid grid: the
ticket field and a 232px action rail (Band A); the carbon stack and the message field
fixed at 300px (Band B); causes/neighbours on the left and a 448px resolution panel on
the right (Band C). Every live-streaming cell holds a fixed width so no cell reflows
while tokens or figures arrive — this is a working rule for any new streaming surface,
not just Triage's layout.

Spacing is tight and form-like, not airy: field padding 7–9px, inter-element gaps of
4–9px, the 24px grid cell as the one larger rhythm unit. There is no generous
whitespace tier in this system; density is the point for a repeat user.

## Elevation & Depth

No shadows anywhere, and no tonal-layering substitute either. Depth is conveyed by
flat colour-field stacking and position only: the carbon stack's three copies step
down the page by 7px per copy with a flat border, and the source drawer sits above a
flat scrim. Nothing lifts, glows, or receives a blur.

### Named Rules
**The Flat-Stack Rule.** Where a lifted system would reach for a shadow (a stacked
card, an overlay panel), this system reaches for a flat colour field and a hairline
border instead. A drop-shadow on the carbon stack or the drawer would be a
skeuomorphic paper cue the direction contract explicitly excludes — do not add one.

## Shapes

Zero corner radius everywhere (`--radius-none: 0px`), confirmed on every field,
button, badge, chip and drawer panel. Hairline 1px borders only; the box grid itself
is drawn from the same 1px rule weight. The one non-rectangular mark in the system is
the diagonal hatch fill (`repeating-linear-gradient(135deg, ...)`) used on `.unsigned`
boxes and the low-confidence bar — a non-colour carrier for "unsigned/weak", not a
decorative texture.

## Components

### Buttons
- **Shape:** zero radius, 1px border, no shadow at any state.
- **Primary** (`.ink-filled`): ink background (`#15202b` / light, inverted dark),
  file-copy text, 6px/10px padding; hover darkens to `--ink-2`.
- **Ruled (default/secondary):** file-copy background, content-ink text, `--rule-2`
  border; hover shifts to `--accent-soft` background and `--accent` border.
- **Quiet (tertiary):** transparent background and border, `--ink-2` text; hover
  brings text to full ink and reveals a `--rule-2` border.

### Chips / Badges
- **Style:** 1px border box, 11px uppercase tracked label text, no radius, 1px/6px
  padding. Tones: `plain`, `stamp` (handstamp red), `accent` (teal), `good`, `canary`
  — each a semantic whole-field colour, never arbitrary.
- **Citation chip (signature variant):** a perforated tear-off tab — a dotted left
  border simulating a tear line — distinguishing incident vs. SOP citations by ground
  colour and border colour, with the kind spelled out in the accessible name so colour
  is never the only carrier.

### Cards / Containers (`.field`)
- **Corner style:** zero radius.
- **Background:** `--sheet` by default; a copy ground (`--copy-2`, `--copy-3`) when
  the field is one of the carbon copies.
- **Shadow strategy:** none (see Elevation & Depth).
- **Border:** 1px `--rule-2`.
- **Internal padding:** a bordered label row (9px/5px/4px) over a 9px/7px content pad.

### Inputs / Fields
- **Style:** same `.field` treatment — 1px `--rule-2` border, `--sheet` background, no
  radius, a pre-printed label row across the top rather than a floating label.
- **Focus:** `:focus-visible` gets a 2px solid `--focus` outline, 1px offset; inside
  the ink rail the outline switches to `--rail-ink-strong` so it stays visible against
  the dark field.
- **Error / Unsigned:** `.unsigned` — a `--stamp`-bordered box with a diagonal hatch
  fill, used for an uncited step or an unreachable-model notice, never a plain red
  block.

### Navigation (`NavRail`)
- **Style:** a permanent 168px ink-coloured rail, never collapsing. Links inherit the
  rail's own ink colour (`[data-rail] a { color: inherit }`) rather than the page's
  teal link colour, specifically to keep nav contrast at 11.53:1 light / 9.53:1 dark —
  do not remove that override to "simplify" the CSS; it is load-bearing for contrast.
- **Default/hover/active:** default rows sit on the rail ink; hover darkens to
  `--rail-line`; the active destination inverts to the canary copy field with
  content-ink text, matching the carbon-set logic that a field is "stamped," not tinted.
- **No mobile treatment:** laptop-only scope; the rail never collapses to icons-only
  or an off-canvas drawer.

### Carbon Stack (signature component)
`frontend/src/triage/CarbonStack.tsx`. The routing cascade drawn as three stepped
carbon copies of one record — module (copy 1, file-copy ground), destination (copy 2,
canary), tier (copy 3, pink) — each stepped down 7px further than the last, each
carrying its own confidence figure/bar/hatch, resolving into a fourth, wider ink-field
box naming the team. This is the one component every future "multi-stage result"
screen should reuse rather than reinvent as a stepper or a wizard.

## Do's and Don'ts

### Do:
- **Do** keep every live-streaming cell fixed-width with tabular numerals, so no cell
  reflows while a figure or token arrives.
- **Do** carry every encoded state with a non-colour carrier — a spelled-out word, a
  figure, a bar fill, a diagonal hatch, a `▸` mark, a count — per the AA
  use-of-colour requirement this system was built against.
- **Do** reserve canary and pink for whole-region copy fields (a pipeline stage, an
  active destination, a cited step), never as a spot accent.
- **Do** keep the system stack for type; a hosted or bundled font would break the
  free-and-local constraint this build runs under.
- **Do** keep zero radius and hairline-only rules across every new component; the
  system is recognisable by its grid and flat fields alone.

### Don't:
- **Don't** add a drop-shadow, paper texture, or torn-edge cue anywhere, including on
  the carbon stack or the source drawer — the direction contract excludes
  skeuomorphic paper rendering by name, and depth is carried by flat stacking only.
- **Don't** reuse handstamp red for a second, unrelated warning category; it means
  "this box is not yet vouched for," and only that.
- **Don't** add rounded corners, gradients, glassmorphism or emoji anywhere in this
  system — binding exclusions from `PRODUCT.md`, confirmed by the shipped build
  (zero instances found).
- **Don't** add a kicker/eyebrow label pattern above headings; none exists in the
  shipped build, and the pre-printed 11px label voice already carries that role as a
  field label, not a decorative kicker.
- **Don't** design a responsive/mobile layout for these screens; the product's
  confirmed viewport scope is laptop-only (1280–1680px).
