# Fluid Painting

A plugin for **IngeTrazo** that lets you paint fluid-like strokes directly in the 3D viewport.  
It supports effects such as smoke, fill, clouds, gelatinous, liquid, dust, compounds, mineral, and fire, with export to PNG, SVG, and GLB.

## Overview

The plugin adds a side panel with controls for creating, selecting, browsing, moving, transforming, and erasing fluid strokes. Each stroke is stored as part of the scene document data and can be exported to different formats.

<img width="596" height="371" alt="Fluid" src="https://github.com/user-attachments/assets/eb9207ba-7094-441f-b322-1c6532eda7b9" />


## Main Features

- Real-time preview while painting fluid strokes.
- 9 fluid presets:
  - Smoke
  - Fill
  - Clouds
  - Gelatinous
  - Liquid
  - Dust
  - Compounds (formerly Foliage; smooth green alternating convex/concave wash with blunt ends, natural green contrast, and organic gaps)
  - Mineral (sculpted, crisp alternating convex/concave gray ribbons)
  - Fire (soft tapered wash blending luminous yellow with brownish-orange depth accents)
- Per-mode customization and presets:
  - Independent `Color` and `Color 2` selection isolated per fluid mode.
  - **Save preset**, **Export...**, and **Import...** per mode, stored locally in `~/.fluid_painting_presets.json` and automatically applied when switching modes.
- Controls for:
  - brush size;
  - softness;
  - opacity;
  - jitter;
  - depth/thickness;
  - distribution profile (`tight`, `even`, `soft`);
  - background clouds and cloud wash (`density`, `cloud size`, `spread`, `tone variation`);
  - compounds / mineral / fire controls (`island tufts`, `partial tufts`, `top light`, `exploded tufts`, `spiky tufts`, and **Gaps / frestas** for negative-space openings);
  - dry drops, hairs/fibers, drop mode (`add`, `subtract`, `both`), drop density, and drop size.
- Click or box selection.
- **Stroke Browser** for multi-selecting, refreshing, selecting all, and deleting strokes directly from the panel (synced with Undo/Redo and document changes).
- Move selected strokes.
- Total or partial eraser with a dedicated **Subtract** tool and adjustable erase **Radius** slider (`6`–`80 px`, default `24 px`) with live preview.
- Transformations:
  - Rotate
  - Scale
  - Copy
  - Mirror
- Paint selected faces using internal strip subdivision (freehand strokes draw without interior fill by default; face painting fills selected faces).
- Undo / Redo for Paint selected faces.
- Export:
  - PNG, with optional transparent background;
  - SVG, with blur filter, transparency, and viewport-matched rendering for Compounds, Mineral, and Fire;
  - GLB, with sculpted/volumetric geometry and configurable opacity.

## Requirements

- IngeTrazo with Python plugin support.
- Python 3.x.
- PySide6.
- NumPy.
- IngeTrazo internal modules:
  - `core.group`
  - `core.history`
  - `core.mesh`
  - `tools.base` or an equivalent module providing `Tool` and `ToolContext`

This plugin was tested on the version of IngeTrazo 0.6.4.2.

## Installation

The Python file must be moved to the IngeTrazo plugins folder.
