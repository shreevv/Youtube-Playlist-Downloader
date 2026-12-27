---
name: "Obsidian Precision"
description: "Linear-inspired ultra-crisp charcoal and slate dark utility design system with hairline 1px borders and a restrained red-crimson primary accent."
---

## Overview

Obsidian Precision is built for a focused, offline Windows desktop utility. Inspired by Linear's high-clarity workspace, it pairs deep charcoal-slate surfaces with crisp 1px hairline borders, tabular monospace metrics, and a restrained crimson primary accent reserved strictly for primary actions and active progress.

## Colors

Ultra-crisp neutral charcoal and slate surfaces eliminate visual noise, while a restrained crimson accent signals primary download actions. Semantic emerald, sky, and amber tokens are reserved strictly for queue state indicators.

```yaml
colors:
  primary: "#E11D48"
  on-primary: "#FFFFFF"
  primary-container: "#3B121D"
  on-primary-container: "#FDA4AF"
  secondary: "#94A3B8"
  on-secondary: "#0F172A"
  surface: "#0D0F12"
  surface-container-lowest: "#090A0D"
  surface-container-low: "#12151A"
  surface-container: "#161A20"
  surface-container-high: "#1D222A"
  surface-container-highest: "#252B35"
  on-surface: "#F1F5F9"
  on-surface-variant: "#94A3B8"
  outline: "#475569"
  outline-variant: "#262C36"
  success: "#10B981"
  info: "#38BDF8"
  warning: "#F59E0B"
  error: "#EF4444"
```

## Typography

**Red Hat Text** provides crisp geometric clarity for headings and UI titles, **Instrument Sans** handles high-legibility controls and body copy, and **Red Hat Mono** ensures exact alignment for speeds, percentages, and durations.

```yaml
typography:
  headline-lg:
    fontFamily: "Red Hat Text"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 32px
    letterSpacing: -0.3px
  headline-md:
    fontFamily: "Red Hat Text"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.2px
  title-md:
    fontFamily: "Instrument Sans"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
  body-md:
    fontFamily: "Instrument Sans"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Instrument Sans"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  label-sm:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.2px
  mono-md:
    fontFamily: "Red Hat Mono"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

A fixed-viewport 1280x800 desktop shell with a compact 220px left navigation rail and a structured main workspace. Built on a strict 4px/8px grid.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 12px
  gutter-lg: 16px
  gutter-xl: 24px
  section: 32px
```

## Elevation & Depth

Flat tonal layering with 1px hairline borders (`outline-variant`). No drop shadows, no heavy gradients, and no backdrop blur.

## Shapes

Crisp, technical corner radii for desktop utility precision.

```yaml
rounded:
  sm: 4px
  DEFAULT: 6px
  md: 8px
  lg: 10px
  full: 9999px
```

## Motion & Micro-interaction

Immediate, mechanical state transitions within 120ms.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
```

## Voice & Content Strategy

Direct, concise, technical. Sentence case for all controls and status labels. Tabular numerals for all percentages, transfer rates, and durations.
