---
version: alpha
name: Tori
description: Mineral / Citrus for a bilingual bicycle and workshop shop.
colors:
  surface: "#f6f8f9"
  text: "#20282d"
  muted: "#4e5b63"
  panel: "#ffffff"
  header: "#f6f8f9"
  stage: "#e7ecee"
  inverse: "#50591b"
  on-inverse: "#ffffff"
  border: "#65737a"
  line: "#cbd4d8"
  bench-night: "#10161f"
  bench-deep: "#344b62"
  bench-halo: "#f9f7ed"
  bench-beam: "#ffffff8c"
  bench-lit: "#f5f8f9"
  bench-shadow: "#20282d39"
  bench-scrim: "#151c2277"
typography:
  heading:
    fontFamily: Manrope Variable
  body:
    fontFamily: Be Vietnam Pro
    fontSize: 1rem
    lineHeight: 1.5
rounded:
  base: 1rem
---

## Overview

Tori sells bicycles, accessories and workshop services. Use a clean, premium storefront with a cinematic opening that puts the interactive Ride Bench first.

## Colors

Use the surface for the page and the panel for cards, purchase areas and overlays. Keep secondary copy in muted ink. Use the softer line for dividers and the stronger border on controls. Pair inverse with on-inverse for primary actions and pressed controls. Use the lighter product stage in dark mode so dark finishes remain visible.

## Themes

Follow the device on the first storefront visit and persist the visitor's choice. Use the same hierarchy of surfaces and actions in both themes.

| Token | Dark |
| --- | --- |
| surface | #171c20 |
| text | #f5f8f9 |
| muted | #c0ccd2 |
| panel | #222a30 |
| header | #171c20 |
| stage | #48545b |
| inverse | #d5e67d |
| on-inverse | #252c0b |
| border | #9bafb9 |
| line | #4a5c66 |
| bench-halo | #64747b |
| bench-beam | #78929f2e |
| bench-shadow | #10151880 |

## Typography

Set headings and the wordmark in Manrope and body copy and controls in Be Vietnam Pro. Keep the bench headline large and tightly set with room for Vietnamese diacritics. Use small uppercase eyebrows for section and product context. Use tabular numerals for changing prices and stock counts.

## Layout

Let the Ride Bench stage run edge to edge. Center and align the controls, goods and workshop sections to the shop content column with fluid side gutters. Use a denser catalogue grid on desktop and two items across on phones. Stack the bench summary and workshop on phones. Use the compact menu when the horizontal storefront navigation no longer fits.

## Elevation & Depth

Build depth in the bench with the lit backdrop and a grounded bike shadow. Keep the headline readable throughout the opening as the stage brightens. Use the same scene framing for the photo and the 3D state. Keep product information and buying actions usable while assets load.

## Shapes

Use the shared radius for content cards and product panels. Keep the existing pill silhouette for shop actions and round markers for the mount points.

## Components

- Actions use the accent for primary and pressed states. Default controls keep their visible border. Hover reinforces the edge, keyboard focus uses an offset outline, and disabled controls use muted text.
- The theme switch exposes its checked state. Navigation identifies the current page, and menus keep keyboard highlighting visible.
- Bench mount points and the item bar select the same item and show the same fit verdict. Spell out fits, conflict and unknown, including the reason where available.
- The bench starts on a still on phones and can start the interactive scene on request. Preserve the still and the fitting controls if the scene cannot load.
- Draw a payment QR code black on white in both themes with a four-module quiet edge, and put its amount, account and transfer text beside it as text with copy buttons: a phone cannot scan its own screen. Say above it that it is test mode.
- Use strong motion on shopping surfaces, including stage changes and product transitions. Keep checkout and admin calm and respect reduced motion.
- The desk pages can run in an app window without browser buttons, so every desk page keeps its own way back. The page without a connection is one panel in the desk theme: what happened, not to take cash, and one button.
- The shop's page without a connection is the same kind of panel in the shop theme. The offer to install is one quiet line in the footer that can be hidden, never a popup.
- A printed receipt is black on white, at most 80 mm wide with 4 mm free on each side, and has no page margin, so the browser adds no header or footer.

## Do's and Don'ts

- Provide Vietnamese and English for all interface text and retain Vietnamese diacritics.
- Use the shared theme tokens for colours and radius. Keep the Ride Bench and bird custom when adopting shared controls.
- Keep buying actions available during animation.

## Shared storefront layout

- Use a 56 px bar below 1024 px with the wordmark, search, the 48 px chat control, cart and menu. Use a single 72 px row from 1024 px. Put language, theme, sound, account and customer notices in the compact menu. Place open notices below the bar in the page flow.
- Set Manrope opening headings at 36/64 px, page headings at 28/36 px and section headings at 22/24 px. Use Be Vietnam Pro at 16 px for body and controls and 14 px for labels and table records. Use 1.25 heading and 1.5 body leading.
- Use 4, 8, 12, 16, 24, 32 and 48 px spacing steps, 16 px gutters and a centered 1200 px content column. Use 48 px minimum control height on compact screens and 44 px on desktop.
- Put the title, a short description and one main action in the shared page header. Fill the primary action, outline secondary actions, use text for utilities and reserve the danger colour for destructive actions. An empty or failed state gives one clear way forward.
- Use a 3:2 product stage with 6% clearance and bottom-aligned, contained bike photos. Show price, name, sizes and stock in that order. Put the favourite control beside the name.
- Use a 40 px table header, 48 px record rows and 16 px cell gutters from 1024 px. On compact screens the same records become labelled cards with 12 px padding. Right-align tabular amounts and place actions last.
- Group footer links by purpose and keep the coursework notice once.
