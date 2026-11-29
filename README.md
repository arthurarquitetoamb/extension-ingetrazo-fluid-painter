# Fluid Painting

A plugin for **IngeTrazo** that lets you paint fluid-like strokes directly in the 3D viewport.  
It supports effects such as smoke, fill, clouds, gelatinous, liquid, dust, and foliage, with export to PNG, SVG, and GLB.

## Overview

The plugin adds a side panel with controls for creating, selecting, moving, transforming, and erasing fluid strokes. Each stroke is stored as part of the scene document data and can be exported to different formats.

<img width="596" height="371" alt="Fluid" src="https://github.com/user-attachments/assets/eb9207ba-7094-441f-b322-1c6532eda7b9" />


## Main Features

- Real-time preview while painting fluid strokes.
- 7 fluid presets:
  - Smoke
  - Fill
  - Clouds
  - Gelatinous
  - Liquid
  - Dust
  - Foliage
- Controls for:
  - brush size;
  - softness;
  - opacity;
  - jitter;
  - depth/thickness;
  - distribution profile (`tight`, `even`, `soft`);
  - dry drops;
  - hairs/fibers;
  - drop mode (`add`, `subtract`, `both`);
  - drop density, up to 10x;
  - drop size;
  - interior fill.
- Click or box selection.
- Move selected strokes.
- Total or partial eraser.
- Transformations:
  - Rotate
  - Scale
  - Copy
  - Mirror
- Paint selected faces using internal strip subdivision.
- Undo / Redo for Paint selected faces.
- Export:
  - PNG, with optional transparent background;
  - SVG, with blur filter and transparency;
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

1. Rename the provided file, for example:

   ```text
   fluid_painting.py
