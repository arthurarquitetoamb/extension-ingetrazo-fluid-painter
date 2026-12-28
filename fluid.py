#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Fluid Painting -- IngeTrazo plugin.

Illustrates fluid-like strokes on the viewport: smoke, fill,
clouds, gelatinous, liquid, dust, foliage. Smoke, Clouds, Dust
and Foliage are based on the Dust background game: soft
overlapping clouds of analogous tones, denser at the centre and
dissolving at the edges and open ends. Fill, Gelatinous and
Liquid remain exactly as they were.

Features:
- SVG export: blur filter + transparency.
- GLB export: fixed sculpt (volumetric) only + opacity/transparency option.
- Paint selected face: every selected face is filled by the
  active fluid brush itself, clipped to the face with holes
  left empty -- background clouds in Smoke, Clouds and Dust,
  exploded, spiky island and partial tufts in Foliage,
  larger unexploded tufts in Clouds, soft-shell body dabs in
  Fill, Gelatinous and Liquid -- never only flat colour.
- Fill follows Croquis on Model as modulation of that deposit:
  Fill colour and Fill 2 are the dab family, Fill opacity
  opening at 100% scales its strength, Solid/Linear/Radial
  gradient with a draggable Gradient tone X/Y midpoint moves
  dabs toward Fill 2, Fill pattern with Pattern angle and
  Pattern scale strengthens and enlarges dabs in that rhythm,
  and Fill contour None or Fluid governs the edge separately.
  The pattern tile and stroke width scale with zoom as part of
  the model. Fill patterns export/import as JSON, including
  the fill settings of a Croquis on Model Shapes or Pen
  pattern.
- Smoke and Dust are background washes only: soft clouds of
  analogous tones, with no grains, drops, hairs or hard body
  line. Smoke drifts upward and spreads widest and Dust keeps
  its sand background exactly. Clouds take the Foliage tuft
  character larger and unexploded: filled near-circular islands
  and partial tufts of varied size, spaced pale top light.
  Cloud density, cloud size, spread and tone variation are
  remembered per background mode in the session and freeze into
  each stroke.
- Foliage uses the same analogous-cloud background game as
  concentrated tufts: filled, near-circular islands of varied
  size grouped along the stroke, mixed with partial tufts --
  filled sectors, segments and crescents of a circle -- so the
  canopy does not read as repeated whole discs. Each tuft has a
  deeper green core, close intermediate green lobes and spaced
  lighter green touches on its lit upper side, only in the part
  present, with quieter gaps between tufts. The tones stay in a
  narrow analogous green family, with no near-black or grey
  reading. There are no individually drawn leaves, roots or
  hard lines. Island tufts, partial tufts, exploded tufts,
  spiky tufts and top light freeze into each new stroke; the
  tufts burst outward into smaller fragments and bristle with
  broad, irregular outward lobes while staying one dispersed
  green family, never thin hairs or drawn leaves. Panel
  Color and Color 2 govern new strokes and
  painted faces in every mode and are never silently replaced
  by a mode preset.
- Fill, Gelatinous and Liquid are the exceptions: they keep
  their previous body painting and do not use the background
  clouds. Fill interior remains a separate face-zone option.
- Transform: Rotate, Scale, Copy, Mirror.
- Undo / Redo support.
"""

from __future__ import annotations

import json
import math
import os
import time
import uuid
import traceback
import sys
from typing import List, Optional, Sequence, Tuple

try:
    import numpy as np
    GEOM_OK = True
    GEOM_ERR = None
except ImportError as exc:
    GEOM_OK = False
    GEOM_ERR = exc

CORE_OK = False
CORE_ERR = None
try:
    from core.group import Group, iter_placements
    from core.history import SnapshotImport
    from core.mesh import Mesh
    CORE_OK = True
except ImportError as exc:
    CORE_ERR = exc

Tool = None
ToolContext = None
TOOL_OK = False
TOOL_ERR = None
for _path in ("tools.base", "core.tools", "tools", "base"):
    try:
        mod = __import__(_path, fromlist=["Tool", "ToolContext"])
        Tool = getattr(mod, "Tool", None)
        ToolContext = getattr(mod, "ToolContext", None)
        if Tool is not None:
            TOOL_OK = True
            break
    except Exception as exc:
        TOOL_ERR = exc

from PySide6.QtCore import Qt, QTimer, QPointF, QRectF
from PySide6.QtGui import (
    QColor, QImage, QPainter, QPen, QBrush, QVector3D, QPolygonF,
    QLinearGradient, QRadialGradient, QPainterPath, QTransform,
)
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
    QAbstractItemView, QFileDialog, QGroupBox, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSlider,
    QSpinBox, QVBoxLayout, QWidget, QInputDialog,
)

PLUGIN_NAME = "Fluid Painting"
EPS = 1e-9
TAU = math.pi * 2.0

FLUIDS = {
    # Smoke, Clouds, Dust and Foliage are based on the Dust
    # background game: overlapping soft clouds of analogous tones.
    # Their preset only changes the cloud profile -- how round or
    # elongated, how far the wash spreads, how strongly it
    # deposits and whether it drifts -- never back to a hard body,
    # grains, drops or hairs. Fill, Gelatinous and Liquid are the
    # exceptions and keep their previous body painting exactly.
    "smoke": {"color": "#b0b0b0", "color2": "#ffffff", "soft": 0.95,
              "alpha": 0.35, "jitter": 0.60, "profile": "soft", "size": 40,
              "depth": 0.0, "label": "Smoke",
              "background": {"density": 0.72, "cloud_size": 0.42,
                             "spread": 0.72, "tone_variation": 0.38},
              "cloud_profile": {"rx": 1.12, "ry": 1.22, "side": 0.52,
                                "reach": 1.12, "alpha": 0.72,
                                "angle": 0.38, "end": 1.35,
                                "drift_y": -0.10}},
    "fill": {"color": "#f5f0e8", "color2": "#ffffff", "soft": 0.85,
             "alpha": 0.55, "jitter": 0.40, "profile": "soft", "size": 34,
             "depth": 0.0, "label": "Fill"},
    "clouds": {"color": "#e8f0f8", "color2": "#ffffff", "soft": 0.98,
               "alpha": 0.45, "jitter": 0.30, "profile": "soft", "size": 50,
               "depth": 0.0, "label": "Clouds",
               "background": {"density": 0.74, "cloud_size": 0.50,
                              "spread": 0.62, "tone_variation": 0.30},
               "cloud_profile": {"rx": 1.18, "ry": 1.42, "side": 0.46,
                                 "reach": 1.08, "alpha": 0.78,
                                 "angle": 0.30, "end": 1.15,
                                 "drift_y": 0.0}},
    "gelatinous": {"color": "#7ec8a0", "color2": "#b8e8d0", "soft": 0.70,
                   "alpha": 0.70, "jitter": 0.25, "profile": "tight", "size": 36,
                   "depth": 0.0, "label": "Gelatinous"},
    "liquid": {"color": "#2e86c1", "color2": "#85c1e9", "soft": 0.50,
               "alpha": 0.75, "jitter": 0.10, "profile": "tight", "size": 28,
               "depth": 0.0, "label": "Liquid"},
    # Dust is only soft analogous-tone background clouds, with no
    # grains. Its profile is the neutral one, so the approved Dust
    # wash keeps the exact geometry it had before Smoke, Clouds
    # and Foliage joined the same background language.
    "dust": {"color": "#c4a882", "color2": "#e8d8c0", "soft": 0.90,
             "alpha": 0.90, "jitter": 0.60, "profile": "even", "size": 24,
             "depth": 0.0, "label": "Dust",
             "background": {"density": 0.70, "cloud_size": 0.45,
                            "spread": 0.50, "tone_variation": 0.60},
             "cloud_profile": {"rx": 1.0, "ry": 1.0, "side": 0.42,
                               "reach": 1.0, "alpha": 1.0,
                               "angle": 0.22, "end": 1.0,
                               "drift_y": 0.0}},
    # Foliage is built from the same background-cloud game as
    # concentrated tufts: filled near-circular islands of
    # varied size in close analogous greens, mixed with partial
    # sector, segment and crescent tufts, each with a deeper
    # core, intermediate lobes and spaced lit touches above in
    # the part present, and no individually drawn leaves. Tone
    # variation opens low and is compressed again in the lobe
    # colour, so the family stays
    # green and calm rather than black, yellow or grey.
    "foliage": {"color": "#1b5e20", "color2": "#48a64d", "soft": 0.78,
                "alpha": 0.82, "jitter": 0.55, "profile": "soft", "size": 24,
                "depth": 0.0, "label": "Compounds",
                "background": {"density": 0.62, "cloud_size": 0.36,
                               "spread": 0.62, "tone_variation": 0.30},
                "cloud_profile": {"rx": 1.05, "ry": 0.98, "side": 0.46,
                                  "reach": 1.05, "alpha": 0.82,
                                  "angle": 0.28, "end": 1.0,
                                  "drift_y": 0.0}},
    "mineral": {"color": "#787e84", "color2": "#b8bec4", "soft": 0.78,
                "alpha": 0.82, "jitter": 0.55, "profile": "soft", "size": 24,
                "depth": 0.0, "label": "Mineral",
                "background": {"density": 0.62, "cloud_size": 0.36,
                               "spread": 0.62, "tone_variation": 0.30},
                "cloud_profile": {"rx": 1.05, "ry": 0.98, "side": 0.46,
                                  "reach": 1.05, "alpha": 0.82,
                                  "angle": 0.28, "end": 1.0,
                                  "drift_y": 0.0}},
    "fire": {"color": "#a84a12", "color2": "#ffe44d", "soft": 0.78,
             "alpha": 0.82, "jitter": 0.55, "profile": "soft", "size": 24,
             "depth": 0.0, "label": "Fire",
             "background": {"density": 0.62, "cloud_size": 0.36,
                            "spread": 0.62, "tone_variation": 0.30},
             "cloud_profile": {"rx": 1.05, "ry": 0.98, "side": 0.46,
                               "reach": 1.05, "alpha": 0.82,
                               "angle": 0.28, "end": 1.0,
                               "drift_y": 0.0}},
}
BACKGROUND_FLUIDS = frozenset(("smoke", "clouds", "dust", "foliage", "mineral", "fire"))
# The three exceptions keep their previous body painting.
BODY_FLUIDS = frozenset(("fill", "gelatinous", "liquid"))
# Profile shapes both paintings. For Fill, Gelatinous and Liquid
# it keeps the previous shell falloff. For the background modes
# Tight keeps the wash narrower, stronger and more elongated;
# Soft lets it spread wider, weaker and rounder. Even is neutral,
# which is what keeps the approved Dust geometry unchanged.
PROFILES = {
    "tight": {"core_drop": 0.86, "decay": 0.48, "steps": 9,
              "reach": 0.86, "alpha": 1.10, "rx": 1.08, "ry": 0.82},
    "even": {"core_drop": 0.70, "decay": 0.58, "steps": 12,
             "reach": 1.0, "alpha": 1.0, "rx": 1.0, "ry": 1.0},
    "soft": {"core_drop": 0.35, "decay": 0.67, "steps": 16,
             "reach": 1.10, "alpha": 0.88, "rx": 1.04, "ry": 1.18},
}

# Background clouds for Smoke, Clouds, Dust and Foliage: soft
# clouds of analogous tone, no grains. Density crowds and strengthens the clouds,
# cloud_size scales each cloud, spread how far the wash reaches
# past the band and tone_variation how far each cloud strays in
# hue from the stroke colour while staying in the same family.
# Each mode opens at its own defaults; Dust keeps 70/45/50/60.
DUST_CLOUD_DEFAULTS = dict(FLUIDS["dust"]["background"])
BACKGROUND_KEYS = ("density", "cloud_size", "spread",
                   "tone_variation")
SAND_COLOR = "#c4a882"
SAND_LIGHT = "#e8d8c0"
# The graphite of a rejected pencil attempt: a Dust stroke or a
# panel still carrying it is brought back to sand.
GRAPHITE_COLORS = frozenset(("#343941", "#6b7280"))
# Foliage islands: island tufts govern how many concentrated,
# near-circular filled islands group along the stroke and how
# varied and porous their sizes are; partial tufts govern what
# share of them is born incomplete, as a filled sector, segment
# or crescent of a circle mixed among the whole islands; top
# light governs how much spaced lighter-green light is laid on
# each tuft upper side, always leaving quieter gaps between
# touches and tufts.
FOLIAGE_SHAPES = (("Teardrops (tessellated)", "teardrops"),)
FOLIAGE_SHAPE_NAMES = frozenset(("teardrops",))
FOLIAGE_MASS_DEFAULTS = {"clusters": 0.58, "partial": 0.52,
                         "top_light": 0.60, "exploded": 0.45,
                         "spiky": 0.38, "gaps": 0.35,
                         "shape": "teardrops"}
# Clouds take the same tuft character, larger and unexploded:
# fewer, bigger near-circular filled islands, a moderate share
# partial, and spaced pale top light.
CLOUD_MASS_DEFAULTS = {"clusters": 0.62, "partial": 0.28,
                       "top_light": 0.52, "exploded": 0.0}

# Fill, following Croquis on Model: the same gradient and pattern
# vocabulary, so a fill recipe reads the same in both plugins. The
# angle parameter economises the directional textures: Lines is
# horizontal at 0 deg, vertical at 90 and diagonal at 45/-45;
# Crossed lines is a grid at 0 and a crosshatch at 45.
FILL_GRADIENTS = (("Solid", "solid"), ("Linear", "linear"),
                  ("Radial", "radial"))
FILL_GRADIENT_NAMES = frozenset(value for _label, value in FILL_GRADIENTS)
FILL_PATTERNS = (("Solid", "solid"), ("Lines", "lines"),
                 ("Crossed lines", "crossed"), ("Dots", "dots"),
                 ("Stipple", "stipple"), ("Checker", "checker"),
                 ("Waves", "waves"), ("Zigzag", "zigzag"),
                 ("Brick", "brick"), ("Scales", "scales"))
FILL_PATTERN_NAMES = frozenset(value for _label, value in FILL_PATTERNS)
LEGACY_FILL_PATTERNS = {
    "diagonal": ("lines", -45.0), "horizontal": ("lines", 0.0),
    "vertical": ("lines", 90.0), "crosshatch": ("crossed", -45.0),
    "grid": ("crossed", 0.0),
}
FILL_CONTOURS = (("None", "none"), ("Fluid", "fluid"))

_CURRENT = {
    "fluid": "smoke", "color": "#b0b0b0", "color2": "#ffffff",
    "soft": 0.95, "alpha": 0.35, "jitter": 0.60,
    "profile": "soft", "size": 40, "depth": 0.0,
    "fill": False, "custom_colors": {}, "custom_colors2": {},
    "glb_opacity": 1.0,
    # Fill snapshot source, as in Croquis on Model Shapes. Fill
    # opacity opens at 100% and is its own control: it no longer
    # rides on the stroke opacity at 60%.
    "fill_color": "#b0b0b0", "fill2": "#ffffff", "fill_alpha": 1.0,
    "fill_grad": "solid", "fill_pattern": "solid",
    "fill_pattern_angle": 45.0, "fill_pattern_scale": 1.0,
    "fill_tone": 0.5, "fill_tone_y": 0.5, "fill_contour": "none",
    "fill_custom_colors": {},
    # Background-cloud settings for the chosen mode, frozen into
    # each new stroke. They are remembered per mode below, so
    # returning to Dust always finds its approved defaults unless
    # Dust itself was adjusted in this session.
    "background_density": FLUIDS["smoke"]["background"]["density"],
    "background_cloud_size": FLUIDS["smoke"]["background"]["cloud_size"],
    "background_spread": FLUIDS["smoke"]["background"]["spread"],
    "background_tone_variation":
        FLUIDS["smoke"]["background"]["tone_variation"],
    # Foliage mass settings, frozen into each new stroke.
    "foliage_clusters": FOLIAGE_MASS_DEFAULTS["clusters"],
    "foliage_partial": FOLIAGE_MASS_DEFAULTS["partial"],
    "foliage_top_light": FOLIAGE_MASS_DEFAULTS["top_light"],
    "foliage_exploded": FOLIAGE_MASS_DEFAULTS["exploded"],
    "foliage_spiky": FOLIAGE_MASS_DEFAULTS["spiky"],
    "foliage_gaps": FOLIAGE_MASS_DEFAULTS["gaps"],
    "foliage_shape": FOLIAGE_MASS_DEFAULTS["shape"],
    "cloud_clusters": CLOUD_MASS_DEFAULTS["clusters"],
    "cloud_partial": CLOUD_MASS_DEFAULTS["partial"],
    "cloud_top_light": CLOUD_MASS_DEFAULTS["top_light"],
}

_BACKGROUND_BY_FLUID = {
    key: dict(FLUIDS[key]["background"]) for key in BACKGROUND_FLUIDS}
_CACHE = {"key": None, "doc": None}
_APP = None
_SHOW = {"visible": True}
_SELECTION = {"scene": None, "ids": set()}
_ERASER_MODE = {"partial": False, "radius": 24.0}
_PRESET_FILE = os.path.join(os.path.expanduser("~"), ".fluid_painting_presets.json")
_SAVED_PRESETS = {}


def _load_saved_presets():
    global _SAVED_PRESETS
    try:
        if os.path.isfile(_PRESET_FILE):
            with open(_PRESET_FILE, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                _SAVED_PRESETS = {k: v for k, v in data.items() if isinstance(v, dict)}
    except Exception as exc:
        dlog(f"preset load failed: {exc}")


def _persist_saved_presets():
    try:
        with open(_PRESET_FILE, "w", encoding="utf-8") as fh:
            json.dump(_SAVED_PRESETS, fh, indent=2)
    except Exception as exc:
        dlog(f"preset save failed: {exc}")


def _mode_settings_snapshot(fluid_key=None):
    key = str(fluid_key or _CURRENT.get("fluid", "smoke")).lower()
    snap = {
        "fluid": key,
        "color": _CURRENT.get("color", "#b0b0b0"),
        "color2": _CURRENT.get("color2", "#ffffff"),
        "size": int(_CURRENT.get("size", 40)),
        "soft": float(_CURRENT.get("soft", 0.85)),
        "alpha": float(_CURRENT.get("alpha", 0.5)),
        "jitter": float(_CURRENT.get("jitter", 0.4)),
        "depth": float(_CURRENT.get("depth", 0.0)),
        "profile": str(_CURRENT.get("profile", "soft")),
        "fill": bool(_CURRENT.get("fill", False)),
        "fill_color": _CURRENT.get("fill_color", "#b0b0b0"),
        "fill2": _CURRENT.get("fill2", "#ffffff"),
        "fill_alpha": float(_CURRENT.get("fill_alpha", 1.0)),
        "fill_grad": str(_CURRENT.get("fill_grad", "solid")),
        "fill_pattern": str(_CURRENT.get("fill_pattern", "solid")),
        "fill_pattern_angle": float(_CURRENT.get("fill_pattern_angle", 45.0)),
        "fill_pattern_scale": float(_CURRENT.get("fill_pattern_scale", 1.0)),
        "fill_tone": float(_CURRENT.get("fill_tone", 0.5)),
        "fill_tone_y": float(_CURRENT.get("fill_tone_y", 0.5)),
        "fill_contour": str(_CURRENT.get("fill_contour", "none")),
    }
    if key in BACKGROUND_FLUIDS:
        snap["background"] = {
            "density": float(_CURRENT.get("background_density", 0.7)),
            "cloud_size": float(_CURRENT.get("background_cloud_size", 0.45)),
            "spread": float(_CURRENT.get("background_spread", 0.5)),
            "tone_variation": float(_CURRENT.get("background_tone_variation", 0.4)),
        }
    if key in ("foliage", "mineral", "fire"):
        snap["foliage_masses"] = {
            "clusters": float(_CURRENT.get("foliage_clusters", FOLIAGE_MASS_DEFAULTS["clusters"])),
            "partial": float(_CURRENT.get("foliage_partial", FOLIAGE_MASS_DEFAULTS["partial"])),
            "top_light": float(_CURRENT.get("foliage_top_light", FOLIAGE_MASS_DEFAULTS["top_light"])),
            "exploded": float(_CURRENT.get("foliage_exploded", FOLIAGE_MASS_DEFAULTS["exploded"])),
            "spiky": float(_CURRENT.get("foliage_spiky", FOLIAGE_MASS_DEFAULTS["spiky"])),
            "gaps": float(_CURRENT.get("foliage_gaps", FOLIAGE_MASS_DEFAULTS["gaps"])),
            "shape": str(_CURRENT.get("foliage_shape", FOLIAGE_MASS_DEFAULTS["shape"])),
        }
    if key == "clouds":
        snap["cloud_masses"] = {
            "clusters": float(_CURRENT.get("cloud_clusters", CLOUD_MASS_DEFAULTS["clusters"])),
            "partial": float(_CURRENT.get("cloud_partial", CLOUD_MASS_DEFAULTS["partial"])),
            "top_light": float(_CURRENT.get("cloud_top_light", CLOUD_MASS_DEFAULTS["top_light"])),
        }
    return snap


def _apply_mode_settings(fluid_key, settings):
    if not isinstance(settings, dict):
        return
    key = str(fluid_key or _CURRENT.get("fluid", "smoke")).lower()
    if key not in FLUIDS:
        return
    if "color" in settings:
        col = _clean_color(settings["color"], FLUIDS[key]["color"])
        _CURRENT["color"] = col
        _CURRENT.setdefault("custom_colors", {})[key] = col
    if "color2" in settings:
        col2 = _clean_color(settings["color2"], FLUIDS[key]["color2"])
        _CURRENT["color2"] = col2
        _CURRENT.setdefault("custom_colors2", {})[key] = col2
    for num_k, cur_k, lo, hi in (
        ("size", "size", 1, 200),
        ("soft", "soft", 0.0, 1.0),
        ("alpha", "alpha", 0.05, 1.0),
        ("jitter", "jitter", 0.0, 1.0),
        ("depth", "depth", 0.0, 1.0),
    ):
        if num_k in settings:
            val = max(lo, min(hi, _num(settings[num_k], _CURRENT.get(cur_k, lo))))
            _CURRENT[cur_k] = int(round(val)) if cur_k == "size" else float(val)
    if settings.get("profile") in PROFILES:
        _CURRENT["profile"] = settings["profile"]
    if "fill" in settings:
        _CURRENT["fill"] = bool(settings["fill"])
    if any(k in settings for k in ("fill_color", "fill2", "fill_alpha", "fill_grad", "fill_pattern", "fill_contour")):
        fs = _clean_fill_style(settings, _CURRENT.get("color", "#b0b0b0"))
        if fs:
            _CURRENT.update({
                "fill_color": fs["fill_color"], "fill2": fs["fill2"],
                "fill_alpha": fs["fill_alpha"], "fill_grad": fs["fill_grad"],
                "fill_pattern": fs["fill_pattern"],
                "fill_pattern_angle": fs["fill_pattern_angle"],
                "fill_pattern_scale": fs["fill_pattern_scale"],
                "fill_tone": fs["fill_tone"], "fill_tone_y": fs["fill_tone_y"],
                "fill_contour": fs["fill_contour"],
            })
            if "fill_color" in settings or "fill2" in settings:
                _CURRENT.setdefault("fill_custom_colors", {})[key] = {
                    "fill_color": fs["fill_color"], "fill2": fs["fill2"],
                }
    if key in BACKGROUND_FLUIDS and isinstance(settings.get("background"), dict):
        bg = _clean_background_clouds(settings["background"], key)
        if bg:
            _BACKGROUND_BY_FLUID[key] = dict(bg)
            for bg_k, bg_v in bg.items():
                _CURRENT["background_" + bg_k] = bg_v
    if key in ("foliage", "mineral", "fire") and isinstance(settings.get("foliage_masses"), dict):
        fm = _clean_foliage_masses(settings["foliage_masses"])
        if fm:
            _CURRENT["foliage_clusters"] = fm["clusters"]
            _CURRENT["foliage_partial"] = fm["partial"]
            _CURRENT["foliage_top_light"] = fm["top_light"]
            _CURRENT["foliage_exploded"] = fm["exploded"]
            _CURRENT["foliage_spiky"] = fm["spiky"]
            _CURRENT["foliage_gaps"] = fm.get("gaps", FOLIAGE_MASS_DEFAULTS["gaps"])
            _CURRENT["foliage_shape"] = fm.get("shape", "tufts")
    if key == "clouds" and isinstance(settings.get("cloud_masses"), dict):
        cm = _clean_cloud_masses(settings["cloud_masses"])
        if cm:
            _CURRENT["cloud_clusters"] = cm["clusters"]
            _CURRENT["cloud_partial"] = cm["partial"]
            _CURRENT["cloud_top_light"] = cm["top_light"]

_load_saved_presets()
_UNDO_STACK = []
_REDO_STACK = []


def dlog(message: str) -> None:
    try:
        print(f"[FluidPainting] {message}")
        sys.stdout.flush()
    except Exception:
        pass


def _raw(app, scene):
    data = getattr(scene, "plugin_data", {}) or {}
    return data.get(getattr(app, "key", "fluid_painting"))


def _clean_point(raw):
    try:
        return (float(raw[0]), float(raw[1]), float(raw[2]))
    except (TypeError, ValueError, IndexError, KeyError):
        return None


def _num(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _pattern_angle(value, default=45.0):
    return (_num(value, default) + 180.0) % 360.0 - 180.0


def _migrated_fill_pattern(pattern, angle=None):
    name = str(pattern or "solid")
    if name in LEGACY_FILL_PATTERNS:
        migrated, legacy_angle = LEGACY_FILL_PATTERNS[name]
        return migrated, _pattern_angle(
            legacy_angle if angle is None else angle, legacy_angle)
    if name not in FILL_PATTERN_NAMES:
        name = "solid"
    return name, _pattern_angle(45.0 if angle is None else angle)


def _clean_color(value, fallback):
    text = str(value or "")
    if len(text) == 7 and text[0] == "#":
        try:
            int(text[1:], 16)
            return text.lower()
        except ValueError:
            pass
    return fallback


def _clean_fill_style(raw, fallback_color="#b0b0b0", fallback_alpha=1.0):
    """One fill snapshot, validated; None when there is nothing usable."""
    if not isinstance(raw, dict):
        return None
    pattern, angle = _migrated_fill_pattern(
        raw.get("fill_pattern"),
        raw.get("fill_pattern_angle")
        if "fill_pattern_angle" in raw else None)
    scale = max(0.25, min(3.0, _num(raw.get("fill_pattern_scale"), 1.0)))
    if ("fill_pattern_angle" not in raw
            and str(raw.get("fill_pattern") or "")
            in ("diagonal", "crosshatch")):
        scale = max(0.25, min(3.0, scale / math.sqrt(2.0)))
    contour = str(raw.get("fill_contour") or raw.get("contour") or "none")
    if contour == "pen":
        contour = "fluid"
    if contour not in ("none", "fluid"):
        contour = "none"
    grad = str(raw.get("fill_grad") or "solid")
    return {
        "fill_color": _clean_color(raw.get("fill_color"), fallback_color),
        "fill2": _clean_color(raw.get("fill2"), fallback_color),
        "fill_alpha": max(0.05, min(1.0, _num(
            raw.get("fill_alpha"), fallback_alpha))),
        "fill_grad": grad if grad in FILL_GRADIENT_NAMES else "solid",
        "fill_pattern": pattern,
        "fill_pattern_angle": angle,
        "fill_pattern_scale": scale,
        "fill_tone": max(0.05, min(0.95, _num(raw.get("fill_tone"), 0.5))),
        "fill_tone_y": max(0.05, min(0.95, _num(
            raw.get("fill_tone_y"), _num(raw.get("fill_tone"), 0.5)))),
        "fill_contour": contour,
        # Paint selected face fills the interior with the active
        # fluid brush, not only flat colour. The marker is what
        # separates those faces from older flat colour zones,
        # which keep opening exactly as they were made.
        "fluid_face": bool(raw.get("fluid_face", False)),
    }


def _fill_snapshot():
    """The panel fill settings, frozen into a new stroke.

    Unless Fill colour/Fill 2 were chosen explicitly, the face
    family is the panel Color/Color 2 at birth, never a stale
    fill field left by an earlier mode or preset.
    """
    fluid_key = _CURRENT.get("fluid", "smoke")
    fill_custom = (_CURRENT.get("fill_custom_colors") or {}).get(fluid_key)
    return _clean_fill_style({
        "fill_color": (fill_custom.get("fill_color", _CURRENT.get("color"))
                       if fill_custom else _CURRENT.get("color")),
        "fill2": (fill_custom.get("fill2", _CURRENT.get("color2"))
                  if fill_custom else _CURRENT.get("color2")),
        "fill_alpha": _CURRENT.get("fill_alpha", 1.0),
        "fill_grad": _CURRENT.get("fill_grad", "solid"),
        "fill_pattern": _CURRENT.get("fill_pattern", "solid"),
        "fill_pattern_angle": _CURRENT.get("fill_pattern_angle", 45.0),
        "fill_pattern_scale": _CURRENT.get("fill_pattern_scale", 1.0),
        "fill_tone": _CURRENT.get("fill_tone", 0.5),
        "fill_tone_y": _CURRENT.get("fill_tone_y", 0.5),
        "fill_contour": _CURRENT.get("fill_contour", "none"),
    }, _CURRENT.get("color", "#b0b0b0"))


def _legacy_fill_style(color, alpha):
    """How a pre-fill-system stroke filled: flat colour at 60% of the
    stroke opacity, with the fluid edge around it. Kept exact so old
    drawings open as they were made."""
    return {"fill_color": _clean_color(color, "#b0b0b0"),
            "fill2": _clean_color(color, "#b0b0b0"),
            "fill_alpha": max(0.05, min(1.0, _num(alpha, 0.5) * 0.6)),
            "fill_grad": "solid", "fill_pattern": "solid",
            "fill_pattern_angle": 45.0, "fill_pattern_scale": 1.0,
            "fill_tone": 0.5, "fill_tone_y": 0.5,
            "fill_contour": "fluid", "fluid_face": False}


def _fx01(value, default=0.0):
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return float(default)


def _background_defaults(fluid):
    """Opening background-cloud settings for one background mode."""
    fluid = str(fluid or "").lower()
    if fluid not in BACKGROUND_FLUIDS:
        fluid = "smoke"
    return dict(FLUIDS[fluid]["background"])


def _clean_background_clouds(raw, fluid="dust"):
    """One background-cloud snapshot; None when absent.

    A snapshot from the Dust grain attempt is accepted too: its
    dot density and dot size become cloud density and cloud size,
    so an older Dust stroke loads as background only, with no
    grains left in it. Missing fields fall back to the defaults
    of the stroke mode, not always to Dust.
    """
    if not isinstance(raw, dict):
        return None
    mapped = dict(raw)
    if "cloud_size" not in mapped and "dot_size" in mapped:
        mapped["cloud_size"] = mapped.get("dot_size")
    defaults = _background_defaults(fluid)
    return {key: _fx01(mapped.get(key), defaults[key])
            for key in BACKGROUND_KEYS}


def _clean_dust_clouds(raw):
    """Legacy name: a Dust background-cloud snapshot."""
    return _clean_background_clouds(raw, "dust")


def _dust_clouds_from_pencil(raw):
    """Convert a graphite pencil Dust snapshot to background clouds."""
    if not isinstance(raw, dict):
        return None
    return _clean_background_clouds({
        "density": 0.35 + 0.55 * _fx01(raw.get("powder"), 0.45),
        "cloud_size": _fx01(raw.get("powder_size"), 0.40),
        "spread": _fx01(raw.get("spread"), 0.35),
        "tone_variation": DUST_CLOUD_DEFAULTS["tone_variation"],
    }, "dust")


def _background_clouds_snapshot():
    """The panel background settings, frozen into a new stroke."""
    fluid = str(_CURRENT.get("fluid") or "smoke").lower()
    if fluid not in BACKGROUND_FLUIDS:
        # Fill, Gelatinous and Liquid remain as they were: no
        # background-cloud snapshot is frozen into their strokes.
        return None
    return _clean_background_clouds({
        "density": _CURRENT.get("background_density"),
        "cloud_size": _CURRENT.get("background_cloud_size"),
        "spread": _CURRENT.get("background_spread"),
        "tone_variation": _CURRENT.get("background_tone_variation"),
    }, fluid)


def _dust_clouds_snapshot():
    """Legacy name: the Dust background snapshot, Dust only."""
    if _CURRENT.get("fluid") != "dust":
        return None
    return _background_clouds_snapshot()


def _clean_foliage_masses(raw):
    """One Foliage mass snapshot, validated; None when absent.

    Older snapshots are converted rather than kept in a rejected
    language: current/root density becomes island tufts, and
    eddies/branching becomes a restrained amount of top light.
    """
    if not isinstance(raw, dict):
        return None
    if ("clusters" in raw or "top_light" in raw
            or "partial" in raw or "partial_tufts" in raw
            or "islands" in raw or "tufts" in raw):
        return {
            "clusters": _fx01(
                raw.get("clusters", raw.get("islands",
                                            raw.get("tufts"))),
                FOLIAGE_MASS_DEFAULTS["clusters"]),
            # A snapshot from before partial tufts joins them at
            # the opening share, mixed among its whole islands.
            "partial": _fx01(
                raw.get("partial", raw.get("partial_tufts")),
                FOLIAGE_MASS_DEFAULTS["partial"]),
            "top_light": _fx01(
                raw.get("top_light"),
                FOLIAGE_MASS_DEFAULTS["top_light"]),
            "exploded": _fx01(
                raw.get("exploded", raw.get("exploded_tufts")),
                FOLIAGE_MASS_DEFAULTS["exploded"]),
            # A snapshot from before spiky tufts joins them at
            # the opening share, bristling outward.
            "spiky": _fx01(
                raw.get("spiky", raw.get("spiky_tufts")),
                FOLIAGE_MASS_DEFAULTS["spiky"]),
            "gaps": _fx01(
                raw.get("gaps", raw.get("frestas")),
                FOLIAGE_MASS_DEFAULTS["gaps"]),
            "shape": (str(raw.get("shape"))
                      if str(raw.get("shape")) in FOLIAGE_SHAPE_NAMES
                      else FOLIAGE_MASS_DEFAULTS["shape"]),
        }
    density = raw.get("density", raw.get("root_density"))
    movement = raw.get("eddies", raw.get("branching"))
    return {
        "clusters": _fx01(
            density, FOLIAGE_MASS_DEFAULTS["clusters"]),
        "partial": FOLIAGE_MASS_DEFAULTS["partial"],
        "top_light": (
            FOLIAGE_MASS_DEFAULTS["top_light"] if movement is None
            else 0.25 + 0.50 * _fx01(movement, 0.66)),
        "exploded": FOLIAGE_MASS_DEFAULTS["exploded"],
        "spiky": FOLIAGE_MASS_DEFAULTS["spiky"],
        "gaps": FOLIAGE_MASS_DEFAULTS["gaps"],
        "shape": FOLIAGE_MASS_DEFAULTS["shape"],
    }


def _foliage_masses_snapshot():
    """The panel Foliage mass settings, frozen into a stroke."""
    if _CURRENT.get("fluid") not in ("foliage", "mineral", "fire"):
        return None
    return _clean_foliage_masses({
        "clusters": _CURRENT.get("foliage_clusters"),
        "partial": _CURRENT.get("foliage_partial"),
        "top_light": _CURRENT.get("foliage_top_light"),
        "exploded": _CURRENT.get("foliage_exploded"),
        "spiky": _CURRENT.get("foliage_spiky"),
        "gaps": _CURRENT.get("foliage_gaps", FOLIAGE_MASS_DEFAULTS["gaps"]),
        "shape": _CURRENT.get("foliage_shape", FOLIAGE_MASS_DEFAULTS["shape"]),
    })


def _clean_cloud_masses(raw):
    """Cloud tuft snapshot; larger foliage-like tufts, unexploded."""
    if not isinstance(raw, dict):
        return None
    return {
        "clusters": _fx01(raw.get("clusters", raw.get("tufts")),
                          CLOUD_MASS_DEFAULTS["clusters"]),
        "partial": _fx01(raw.get("partial", raw.get("partial_tufts")),
                         CLOUD_MASS_DEFAULTS["partial"]),
        "top_light": _fx01(raw.get("top_light"),
                           CLOUD_MASS_DEFAULTS["top_light"]),
        # Clouds keep the tufts as they are, never exploded.
        "exploded": 0.0,
    }


def _cloud_masses_snapshot():
    if _CURRENT.get("fluid") != "clouds":
        return None
    return _clean_cloud_masses({
        "clusters": _CURRENT.get("cloud_clusters"),
        "partial": _CURRENT.get("cloud_partial"),
        "top_light": _CURRENT.get("cloud_top_light"),
    })

def _clean_stroke(raw):
    if not isinstance(raw, dict):
        return None
    pts = []
    for p in (raw.get("p") or []):
        got = _clean_point(p)
        if got is not None:
            pts.append(got)
    if len(pts) < 2:
        return None
    try:
        soft = float(raw.get("soft", 0.5))
    except (TypeError, ValueError):
        soft = 0.5
    try:
        alpha = float(raw.get("a", 0.5))
    except (TypeError, ValueError):
        alpha = 0.5
    try:
        jitter = float(raw.get("jt", 0.3))
    except (TypeError, ValueError):
        jitter = 0.3
    try:
        width = float(raw.get("w", 30))
    except (TypeError, ValueError):
        width = 30
    try:
        depth = float(raw.get("depth", 0.0))
    except (TypeError, ValueError):
        depth = 0.0
    holes = []
    for loop in (raw.get("holes") or []):
        cleaned = []
        for p in (loop or []):
            got = _clean_point(p)
            if got is not None:
                cleaned.append(got)
        if len(cleaned) >= 3:
            holes.append(cleaned)
    fill = bool(raw.get("fill", False))
    fill_style = _clean_fill_style(
        raw.get("fill_style"), str(raw.get("c") or "#b0b0b0"))
    if fill and fill_style is None:
        fill_style = _legacy_fill_style(raw.get("c"), alpha)
    ref = _num(raw.get("ref"), 0.0)
    fluid = str(raw.get("fluid") or "smoke").lower()
    if fluid not in FLUIDS:
        fluid = "smoke"
    background_clouds = None
    if fluid in BACKGROUND_FLUIDS:
        background_clouds = _clean_background_clouds(
            raw.get("background_clouds") or raw.get("dust_clouds")
            or raw.get("screentone_dust"), fluid)
        if background_clouds is None:
            # Smoke, Clouds and Foliage join Dust in the
            # background-cloud language, however old the stroke,
            # at their own mode defaults. Fill, Gelatinous and
            # Liquid are untouched by this.
            background_clouds = _background_defaults(fluid)
    foliage_masses = None
    if fluid in ("foliage", "mineral", "fire"):
        foliage_masses = _clean_foliage_masses(
            raw.get("foliage_masses") or raw.get("flow_foliage")
            or raw.get("root_foliage"))
        if foliage_masses is None:
            # An older Foliage stroke joins the island-tuft
            # island language at the defaults.
            foliage_masses = dict(FOLIAGE_MASS_DEFAULTS)
    cloud_masses = None
    if fluid in ("foliage", "clouds"):
        cloud_masses = _clean_cloud_masses(raw.get("cloud_masses"))
        if cloud_masses is None:
            cloud_masses = dict(CLOUD_MASS_DEFAULTS)
    color = str(raw.get("c") or "#b0b0b0")
    color2 = str(raw.get("c2") or "#ffffff")
    if isinstance(raw.get("pencil_dust"), dict):
        # A graphite pencil Dust stroke converts to sand background
        # clouds: the pencil attempt was rejected, so its strokes
        # are not left graphite. A colour the user chose for that
        # stroke is kept; only the graphite preset pair comes back
        # to sand.
        background_clouds = _dust_clouds_from_pencil(
            raw.get("pencil_dust"))
        if color.lower() in GRAPHITE_COLORS:
            color = SAND_COLOR
        if color2.lower() in GRAPHITE_COLORS:
            color2 = SAND_LIGHT
        alpha = max(alpha, 0.85)
    return {
        "id": str(raw.get("id") or uuid.uuid4().hex[:12]),
        "kind": str(raw.get("kind") or ""),
        "holes": holes,
        "fill_style": fill_style if fill else None,
        "ref": ref if ref > 0.0 else None,
        "fluid": fluid,
        "c": color,
        "c2": color2,
        "w": max(1.0, min(200.0, width)),
        "p": pts,
        "soft": max(0.0, min(1.0, soft)),
        "a": max(0.05, min(1.0, alpha)),
        "jt": max(0.0, min(1.0, jitter)),
        "pf": str(raw.get("pf") or "soft"),
        "depth": max(0.0, min(1.0, depth)),
        "background_clouds": background_clouds,
        # Legacy alias, kept in step so a file written now still
        # opens as background clouds in the previous version.
        "dust_clouds": background_clouds,
        "foliage_masses": foliage_masses,
        "cloud_masses": cloud_masses,
        "fill": fill,
        "normal": _clean_point(raw.get("normal")),
    }


def _clean_doc(raw):
    strokes = []
    if isinstance(raw, dict):
        for s in (raw.get("strokes") or []):
            c = _clean_stroke(s)
            if c is not None:
                strokes.append(c)
    return {"strokes": strokes}


def document(app, scene=None):
    global _CACHE
    if app is None:
        return _clean_doc(None)
    if scene is None:
        scene = getattr(app, "scene", None)
    if scene is None:
        return _clean_doc(None)
    key = (id(scene), getattr(scene, "version", 0))
    if _CACHE["key"] == key and _CACHE["doc"] is not None:
        return _CACHE["doc"]
    doc = _clean_doc(_raw(app, scene))
    _CACHE["key"] = key
    _CACHE["doc"] = doc
    return doc


def _stroke_data(s):
    style = s.get("fill_style")
    return {
        "id": s["id"], "kind": str(s.get("kind") or ""),
        "fluid": s["fluid"], "c": s["c"], "c2": s["c2"],
        "w": round(s["w"], 1),
        "p": [[round(x, 4), round(y, 4), round(z, 4)] for x, y, z in s["p"]],
        "holes": [[[round(x, 4), round(y, 4), round(z, 4)]
                   for x, y, z in loop]
                  for loop in (s.get("holes") or [])],
        "soft": round(s["soft"], 3), "a": round(s["a"], 3),
        "jt": round(s["jt"], 3), "pf": s["pf"],
        "depth": round(s.get("depth", 0.0), 3),
        "background_clouds": (
            dict(s["background_clouds"])
            if isinstance(s.get("background_clouds"), dict)
            else dict(s["dust_clouds"])
            if isinstance(s.get("dust_clouds"), dict) else None),
        "dust_clouds": (
            dict(s["background_clouds"])
            if isinstance(s.get("background_clouds"), dict)
            else dict(s["dust_clouds"])
            if isinstance(s.get("dust_clouds"), dict) else None),
        "foliage_masses": (dict(s["foliage_masses"])
                           if isinstance(s.get("foliage_masses"), dict)
                           else None),
        "cloud_masses": (dict(s["cloud_masses"])
                         if isinstance(s.get("cloud_masses"), dict)
                         else None),
        "fill": bool(s.get("fill", False)),
        "fill_style": (dict(style) if isinstance(style, dict) else None),
        "ref": (round(float(s["ref"]), 4) if s.get("ref") else None),
        "normal": None if s.get("normal") is None else [round(v, 6) for v in s["normal"]],
    }


def _store(app, doc, push_undo=True):
    if app is None:
        return
    if push_undo:
        try:
            import copy
            snap = copy.deepcopy(doc)
            _UNDO_STACK.append(snap)
            if len(_UNDO_STACK) > 64:
                _UNDO_STACK.pop(0)
            _REDO_STACK.clear()
        except Exception:
            pass
    try:
        app.set_document_data({"version": 1, "strokes": [
            _stroke_data(s) for s in doc["strokes"]
        ]})
    except Exception as exc:
        dlog(f"_store error: {exc}")
    _CACHE["key"] = None


def undo_last(app, scene):
    global _UNDO_STACK, _REDO_STACK
    if not _UNDO_STACK:
        return False
    try:
        import copy
        cur = copy.deepcopy(document(app, scene))
        prev = _UNDO_STACK.pop()
        _REDO_STACK.append(cur)
        doc = _clean_doc(prev)
        _store(app, doc, push_undo=False)
        _CACHE["key"] = None
        _CACHE["doc"] = doc
        return True
    except Exception as exc:
        dlog(f"undo error: {exc}")
        return False


def redo_last(app, scene):
    global _UNDO_STACK, _REDO_STACK
    if not _REDO_STACK:
        return False
    try:
        import copy
        cur = copy.deepcopy(document(app, scene))
        nxt = _REDO_STACK.pop()
        _UNDO_STACK.append(cur)
        doc = _clean_doc(nxt)
        _store(app, doc, push_undo=False)
        _CACHE["key"] = None
        _CACHE["doc"] = doc
        return True
    except Exception as exc:
        dlog(f"redo error: {exc}")
        return False


def all_strokes(app, scene=None):
    return document(app, scene)["strokes"]


def _project(viewport, points):
    try:
        import numpy as np
        arr = np.asarray(points, dtype=float).reshape(-1, 3)
        px, py, front = viewport.world_to_pixels(arr)
        return [(float(x), float(y), bool(f)) for x, y, f in zip(px, py, front)]
    except Exception:
        out = []
        for p in points:
            got = None
            try:
                got = viewport._world_to_pixel(QVector3D(*p))
            except Exception:
                pass
            if got is None:
                out.append((0.0, 0.0, False))
            else:
                out.append((float(got[0]), float(got[1]), True))
        return out


def _runs(pts):
    runs, run = [], []
    for p in pts:
        if p[2]:
            run.append(p)
        else:
            if run:
                runs.append(run)
            run = []
    if run:
        runs.append(run)
    return runs


def _bbox_diag(points):
    if not points:
        return 0.0
    dims = len(points[0])
    spans = []
    for axis in range(dims):
        values = [pt[axis] for pt in points]
        spans.append(max(values) - min(values))
    return math.sqrt(sum(span * span for span in spans))


def _px_per_unit(points, pts):
    """Screen pixels per world unit along the least foreshortened
    segment, so orbiting keeps the thickness and only zoom and
    distance change it, as in Croquis on Model."""
    best = 0.0
    for a, b, pa, pb in zip(points, points[1:], pts, pts[1:]):
        if not (pa[2] and pb[2]):
            continue
        world = math.dist(a, b)
        if world <= 1e-9:
            continue
        screen = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
        best = max(best, screen / world)
    if best > 0.0:
        return best
    world = _bbox_diag(points)
    screen = _bbox_diag([(x, y) for x, y, front in pts if front])
    if world <= 1e-9 or screen <= 1e-9:
        return None
    return screen / world


def _reference_scale(viewport, points):
    """Screen pixels per world unit at this zoom and depth.

    Stored on a new stroke as its creation reference, as in Croquis
    on Model, so its width and fill pattern tile keep the same
    proportion to the model when the zoom changes.
    """
    return _px_per_unit(points, _project(viewport, points))


def _zoom_factor(stroke, pts):
    """Current zoom against the stroke creation zoom; 1 for old
    strokes, which keep their screen-pixel width as they were made."""
    ref = stroke.get("ref")
    if not ref:
        return 1.0
    current = _px_per_unit(stroke.get("p") or [], pts)
    if not current:
        return 1.0
    return max(0.02, min(50.0, current / float(ref)))


def _contour_none(stroke):
    style = stroke.get("fill_style") or {}
    return (stroke.get("kind") in ("face_fill", "fill_fragment")
            and style.get("fill_contour") == "none")


def _map_stroke_points(stroke, fn):
    """Move every point of a stroke, hole loops included."""
    stroke["p"] = [fn(x, y, z) for x, y, z in stroke["p"]]
    if stroke.get("holes"):
        stroke["holes"] = [[fn(x, y, z) for x, y, z in loop]
                           for loop in stroke["holes"]]


def _soft_shells(width, soft, alpha, profile):
    prof = PROFILES.get(profile, PROFILES["even"])
    steps = prof["steps"]
    core = width * (1.0 - prof["core_drop"] * soft)
    decay = prof["decay"]
    fractions = [i / (steps - 1.0) for i in range(steps)]
    alphas = [alpha * (decay ** i) for i in range(steps)]
    target = alpha
    low, high = 0.05, 4.0
    for _ in range(18):
        middle = (low + high) / 2.0
        kept = 1.0
        for value in alphas:
            kept *= 1.0 - min(1.0, value * middle)
        if 1.0 - kept < target:
            low = middle
        else:
            high = middle
    scale = (low + high) / 2.0
    alphas = [min(1.0, v * scale) for v in alphas]
    return [(core + (width - core) * t, a) for t, a in zip(fractions, alphas)]


def _hash_text(text):
    state = 0
    for char in str(text):
        state = (state * 131 + ord(char)) & 0x7FFFFFFF
    return state


def _noise(seed, a, b):
    value = (seed * 73856093) ^ (a * 19349663) ^ (b * 83492791)
    value &= 0x7FFFFFFF
    value ^= value >> 13
    value = (value * 1274126177) & 0x7FFFFFFF
    value ^= value >> 11
    return ((value % 20001) / 10000.0) - 1.0


_JITTER = {}


def _jitter_noise(seed, shell, count):
    key = (seed, shell, count)
    got = _JITTER.get(key)
    if got is not None:
        return got
    if len(_JITTER) > 96:
        _JITTER.clear()
    span = 8
    anchors = [(i, _noise(seed, shell, i), _noise(seed, shell, i + 104729))
               for i in range(0, count + span, span)]
    got = []
    for index in range(count):
        slot = index // span
        t = (index - slot * span) / float(span)
        _i0, x0, y0 = anchors[slot]
        _i1, x1, y1 = anchors[min(slot + 1, len(anchors) - 1)]
        got.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    _JITTER[key] = got
    return got


def _jitter(pts, amount, seed, shell):
    if amount <= 0.05 or not pts:
        return pts
    noise = _jitter_noise(seed, shell, len(pts))
    return [(x + nx * amount, y + ny * amount, front)
            for (x, y, front), (nx, ny) in zip(pts, noise)]


def _jitter_amount(jitter, width):
    return jitter * width * 0.22


def _mix_colors(first, second, t):
    t = max(0.0, min(1.0, t))
    return QColor(
        int(round(first.red() * (1 - t) + second.red() * t)),
        int(round(first.green() * (1 - t) + second.green() * t)),
        int(round(first.blue() * (1 - t) + second.blue() * t)),
    )


def _shell_color(base_color, color2, shell, total, grad_mode):
    first = QColor(base_color)
    if grad_mode != "out" or not color2 or total < 2:
        return first
    other = QColor(color2)
    if not other.isValid():
        return first
    return _mix_colors(first, other, shell / (total - 1.0))


def _gradient_geometry(style, x0, x1, y0, y1):
    """Gradient endpoints/centre and midpoint stop for a fill.

    Gradient tone X/Y is the draggable midpoint inside the filled
    area: for Linear the diagonal axis shifts so the midpoint blend
    sits at that X/Y point; for Radial the point is the centre.
    """
    tone_x = max(0.05, min(0.95, _num(style.get("fill_tone"), 0.5)))
    tone_y = max(0.05, min(0.95, _num(style.get("fill_tone_y"), 0.5)))
    width, height = x1 - x0, y1 - y0
    mid_x, mid_y = x0 + tone_x * width, y0 + tone_y * height
    return {"start": (mid_x - tone_x * width, mid_y - tone_x * height),
            "end": (mid_x + (1.0 - tone_x) * width,
                    mid_y + (1.0 - tone_x) * height),
            "centre": (mid_x, mid_y),
            "radius": max(1.0, math.hypot(width, height) / 2.0),
            "stop": tone_x if style.get("fill_grad") != "radial" else 0.5}


def _fill_brush(style, bbox):
    """One colour, or the two-colour gradient the snapshot asks for."""
    alpha = max(0.0, min(1.0, _num(style.get("fill_alpha"), 1.0)))
    first = QColor(style.get("fill_color") or "#b0b0b0")
    first.setAlphaF(alpha)
    mode = str(style.get("fill_grad") or "solid")
    if mode not in FILL_GRADIENT_NAMES or mode == "solid":
        return QBrush(first)
    other = QColor(style.get("fill2") or style.get("fill_color"))
    if not other.isValid():
        return QBrush(first)
    other.setAlphaF(alpha)
    geo = _gradient_geometry(style, bbox.left(), bbox.right(),
                             bbox.top(), bbox.bottom())
    if mode == "radial":
        gradient = QRadialGradient(QPointF(*geo["centre"]), geo["radius"])
    else:
        gradient = QLinearGradient(QPointF(*geo["start"]),
                                   QPointF(*geo["end"]))
    middle = _mix_colors(first, other, 0.5)
    middle.setAlphaF(alpha)
    gradient.setColorAt(0.0, first)
    gradient.setColorAt(geo["stop"], middle)
    gradient.setColorAt(1.0, other)
    return QBrush(gradient)


def _paint_fill_pattern(painter, path, style, seed, zoom=1.0):
    """Fill pattern texture clipped to the filled zone, as in Croquis.

    One painter for Lines, Crossed lines, Dots, Stipple, Checker,
    Waves, Zigzag, Brick and Scales. Pattern scale 100% is an 8 px
    tile at the creation zoom; the tile scales with zoom, and
    Pattern angle rotates the whole texture. Stipple is seeded per
    stroke so it never shimmers while orbiting.
    """
    pattern = str(style.get("fill_pattern") or "solid")
    if pattern == "solid" or path.isEmpty():
        return
    angle = _pattern_angle(style.get("fill_pattern_angle"), 45.0)
    alpha = max(0.0, min(1.0, _num(style.get("fill_alpha"), 1.0)))
    shade = QColor(style.get("fill_color") or "#b0b0b0")
    shade.setAlphaF(alpha)
    area = path.boundingRect()
    tile = 8.0 * max(0.25, min(3.0, _num(
        style.get("fill_pattern_scale"), 1.0))) * zoom
    tile = max(tile, math.hypot(area.width(), area.height()) / 600.0)
    line_w = max(0.7, tile / 8.0)
    left, right = area.left(), area.right()
    top, bottom = area.top(), area.bottom()
    painter.save()
    if angle:
        centre = area.center()
        cx, cy = centre.x(), centre.y()
        radius = math.hypot(area.width(), area.height()) / 2.0
        left, right = cx - radius, cx + radius
        top, bottom = cy - radius, cy + radius
        painter.translate(cx, cy)
        painter.rotate(angle)
        painter.translate(-cx, -cy)
        rad = math.radians(angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        inverse = QTransform(
            cos_a, -sin_a, sin_a, cos_a,
            cx - (cos_a * cx + sin_a * cy),
            cy - (-sin_a * cx + cos_a * cy))
        painter.setClipPath(path.transformed(inverse),
                            Qt.ClipOperation.IntersectClip)
    else:
        painter.setClipPath(path, Qt.ClipOperation.IntersectClip)
    painter.setPen(QPen(shade, line_w))
    painter.setBrush(Qt.NoBrush)
    x0 = math.floor(left / tile) * tile
    y0 = math.floor(top / tile) * tile

    def rows(step=tile):
        y = y0
        while y <= bottom + step:
            yield y
            y += step

    def cols(step=tile):
        x = x0
        while x <= right + step:
            yield x
            x += step

    if pattern in ("lines", "crossed"):
        for y in rows():
            painter.drawLine(QPointF(left, y), QPointF(right, y))
        if pattern == "crossed":
            for x in cols():
                painter.drawLine(QPointF(x, top), QPointF(x, bottom))
    elif pattern in ("dots", "stipple", "checker"):
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(shade))
        for j, y in enumerate(rows()):
            for i, x in enumerate(cols()):
                if pattern == "checker":
                    if (i + j) % 2 == 0:
                        painter.drawRect(QRectF(x, y, tile, tile))
                elif pattern == "dots":
                    offset = tile * 0.5 if j % 2 else 0.0
                    painter.drawEllipse(
                        QPointF(x + tile * 0.5 + offset, y + tile * 0.5),
                        max(0.7, tile * 0.16), max(0.7, tile * 0.16))
                else:
                    for k in range(3):
                        if _noise(seed, i * 3 + k, j) < -0.15:
                            continue
                        dx = (_noise(seed, i, j * 3 + k) * 0.5 + 0.5) * tile
                        dy = (_noise(seed, j, i * 3 + k) * 0.5 + 0.5) * tile
                        r = max(0.5, tile * 0.09
                                * (0.6 + 0.4 * abs(_noise(seed, i + k, j))))
                        painter.drawEllipse(QPointF(x + dx, y + dy), r, r)
        painter.setBrush(Qt.NoBrush)
    elif pattern in ("waves", "zigzag"):
        for y in rows():
            wave = QPainterPath()
            wave.moveTo(left, y + tile * 0.5)
            x = left
            up = True
            while x < right:
                nxt = min(right, x + tile)
                if pattern == "waves":
                    wave.cubicTo(x + tile * 0.33,
                                 y + (0.05 if up else 0.95) * tile,
                                 x + tile * 0.67,
                                 y + (0.05 if up else 0.95) * tile,
                                 nxt, y + tile * 0.5)
                else:
                    wave.lineTo(x + tile * 0.5,
                                y + (0.08 if up else 0.92) * tile)
                    wave.lineTo(nxt, y + tile * 0.5)
                x = nxt
                up = not up
            painter.drawPath(wave)
    elif pattern == "brick":
        for j, y in enumerate(rows(tile * 0.5)):
            painter.drawLine(QPointF(left, y), QPointF(right, y))
            offset = tile if j % 2 else 0.0
            x = x0 - tile + offset
            while x <= right + tile:
                painter.drawLine(QPointF(x, y), QPointF(x, y + tile * 0.5))
                x += tile * 2.0
    elif pattern == "scales":
        for j, y in enumerate(rows(tile * 0.5)):
            offset = tile * 0.5 if j % 2 else 0.0
            x = x0 - tile + offset
            while x <= right + tile:
                painter.drawArc(QRectF(x, y - tile * 0.5, tile, tile),
                                180 * 16, 180 * 16)
                x += tile
    painter.restore()


def _fill_path(runs, holes_pts=None):
    path = QPainterPath()
    for run in runs:
        if len(run) >= 3:
            path.addPolygon(QPolygonF([QPointF(p[0], p[1]) for p in run]))
            path.closeSubpath()
    for loop in (holes_pts or []):
        front = [p for p in loop if p[2]]
        if len(front) >= 3:
            path.addPolygon(QPolygonF([QPointF(p[0], p[1]) for p in front]))
            path.closeSubpath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    return path


def _paint_fill_zone(painter, runs, stroke, holes_pts=None, zoom=1.0):
    """The filled colour zone: gradient, pattern over it, holes empty.

    Texture over the gradient when one is asked for, so the dragged
    tone still shows under the pattern; with a solid gradient the
    texture alone is the fill, as in Croquis on Model.
    """
    style = stroke.get("fill_style")
    if not isinstance(style, dict):
        style = _legacy_fill_style(stroke.get("c"), stroke.get("a", 0.5))
    path = _fill_path(runs, holes_pts)
    if path.isEmpty():
        return
    painter.setPen(Qt.NoPen)
    if str(style.get("fill_pattern") or "solid") != "solid":
        if str(style.get("fill_grad") or "solid") in ("linear", "radial"):
            painter.setBrush(_fill_brush(style, path.boundingRect()))
            painter.drawPath(path)
        _paint_fill_pattern(painter, path, style,
                            _hash_text(stroke.get("id", "draft")), zoom)
    else:
        painter.setBrush(_fill_brush(style, path.boundingRect()))
        painter.drawPath(path)
    painter.setBrush(Qt.NoBrush)


def _is_fluid_face(stroke):
    """A Paint selected face interior painted by the fluid brush.

    Only faces born with the marker take the new interior; an
    older face fill, with no marker in its snapshot, keeps the
    flat colour zone it was made with.
    """
    style = stroke.get("fill_style") or {}
    return (stroke.get("kind") in ("face_fill", "fill_fragment")
            and bool(style.get("fluid_face")))


def _face_pattern_factor(style, x, y, bbox, seed, zoom=1.0):
    """How strongly the fill pattern deposits at one point.

    The Croquis pattern does not draw flat lines over a fluid
    face: it modulates the brush deposit itself, so Lines,
    Dots, Checker and the rest strengthen, weaken, enlarge and
    shrink the fluid dabs in that rhythm, at the pattern angle
    and scale. Returns a factor near 0..1.
    """
    pattern = str(style.get("fill_pattern") or "solid")
    if pattern == "solid":
        return 0.72
    left, top, right, bottom = bbox
    tile = 8.0 * max(0.25, min(3.0, _num(
        style.get("fill_pattern_scale"), 1.0))) * zoom
    tile = max(tile, math.hypot(right - left, bottom - top) / 600.0)
    angle = math.radians(_pattern_angle(
        style.get("fill_pattern_angle"), 45.0))
    cx, cy = (left + right) / 2.0, (top + bottom) / 2.0
    dx, dy = x - cx, y - cy
    rx = dx * math.cos(angle) + dy * math.sin(angle)
    ry = -dx * math.sin(angle) + dy * math.cos(angle)
    u = (rx / tile) % 1.0
    v = (ry / tile) % 1.0
    cell_x = math.floor(rx / tile)
    cell_y = math.floor(ry / tile)
    if pattern == "lines":
        return 0.5 + 0.5 * math.sin(v * TAU)
    if pattern == "crossed":
        return max(0.5 + 0.5 * math.sin(u * TAU),
                   0.5 + 0.5 * math.sin(v * TAU))
    if pattern == "dots":
        offset = 0.5 if cell_y % 2 else 0.0
        dist = math.hypot((u - 0.5 - offset + 0.5) % 1.0 - 0.5,
                          v - 0.5)
        return max(0.0, 1.0 - dist * 2.4)
    if pattern == "stipple":
        return 0.5 + 0.5 * _noise(seed, cell_x, cell_y)
    if pattern == "checker":
        return 0.92 if (cell_x + cell_y) % 2 == 0 else 0.16
    if pattern == "waves":
        return 0.5 + 0.5 * math.sin((v + 0.18 * math.sin(u * TAU)) * TAU)
    if pattern == "zigzag":
        tri = 1.0 - abs(2.0 * u - 1.0)
        return 0.5 + 0.5 * math.sin((v + 0.30 * tri) * TAU)
    if pattern == "brick":
        row = math.floor(ry / (tile * 0.5))
        uu = ((rx + (tile if row % 2 else 0.0)) / tile) % 1.0
        vv = (ry / (tile * 0.5)) % 1.0
        mortar = min(uu, 1.0 - uu, vv, 1.0 - vv)
        return 0.18 + 0.82 * min(1.0, mortar * 5.0)
    if pattern == "scales":
        row = math.floor(ry / (tile * 0.5))
        uu = ((rx + (tile * 0.5 if row % 2 else 0.0)) / tile) % 1.0
        dist = math.hypot(uu - 0.5, v - 0.15)
        return max(0.0, 1.0 - abs(dist - 0.42) * 3.2)
    return 0.72


def _face_gradient_factor(style, x, y, bbox):
    """Where one deposit sits in the fill gradient, 0..1.

    Solid deposits stay at the fill colour family; Linear and
    Radial move each dab toward Fill 2, with the dragged tone
    X/Y point as the midpoint or centre, as in Croquis.
    """
    mode = str(style.get("fill_grad") or "solid")
    if mode not in ("linear", "radial"):
        return 0.0
    left, top, right, bottom = bbox
    geo = _gradient_geometry(style, left, right, top, bottom)
    if mode == "radial":
        cx, cy = geo["centre"]
        return max(0.0, min(1.0, math.hypot(x - cx, y - cy)
                            / max(1.0, geo["radius"])))
    sx, sy = geo["start"]
    ex, ey = geo["end"]
    dx, dy = ex - sx, ey - sy
    denom = dx * dx + dy * dy
    if denom <= 1e-9:
        return 0.0
    raw = max(0.0, min(1.0, ((x - sx) * dx + (y - sy) * dy) / denom))
    # The dragged tone X is where the midpoint blend sits along
    # the axis, so deposits before it hold the fill colour
    # longer and deposits after it move faster to Fill 2.
    stop = max(0.05, min(0.95, geo["stop"]))
    if raw < stop:
        return 0.5 * raw / stop
    return 0.5 + 0.5 * (raw - stop) / (1.0 - stop)


def _face_fluid_deposits(runs, holes_pts, stroke, width, zoom=1.0):
    """Brush deposits filling one painted face interior.

    The interior is painted by the active fluid brush, clipped
    to the face and its holes by the caller: Smoke, Clouds and
    Dust lay their analogous-tone background clouds over the
    area, Foliage lays island and partial tufts over it, and
    Fill, Gelatinous and Liquid lay overlapping soft-shell dabs
    of their own body. The Croquis fill snapshot modulates the
    deposit -- Fill colour and Fill 2 are the dab family, Fill
    opacity scales its strength, gradient and tone X/Y move it
    toward Fill 2 across the face, and pattern, angle and scale
    strengthen and enlarge dabs in that rhythm -- instead of
    painting a flat zone under the fluid. Deposits are
    ``(x, y, rx, ry, angle, alpha, colour)`` in painting order,
    so the viewport, PNG and SVG lay the same interior.
    """
    import random
    style = stroke.get("fill_style")
    if not isinstance(style, dict):
        style = _legacy_fill_style(stroke.get("c"), stroke.get("a", 0.5))
    flat = [p for run in runs for p in run if len(p) >= 2]
    if len(flat) < 3:
        return []
    xs = [float(p[0]) for p in flat]
    ys = [float(p[1]) for p in flat]
    bbox = (min(xs), min(ys), max(xs), max(ys))
    left, top, right, bottom = bbox
    if right - left < 1.0 or bottom - top < 1.0:
        return []
    width = max(1.0, float(width))
    fluid = str(stroke.get("fluid") or "smoke").lower()
    if fluid not in FLUIDS:
        fluid = "smoke"
    preset = FLUIDS[fluid]
    seed = _hash_text(str(stroke.get("id", "draft")) + "-face")
    rng = random.Random((seed ^ 0xFACE) & 0x7FFFFFFF)
    fill_alpha = max(0.0, min(1.0, _num(style.get("fill_alpha"), 1.0)))
    fill_color = str(style.get("fill_color") or stroke.get("c")
                     or preset["color"])
    fill2 = str(style.get("fill2") or stroke.get("c2")
                or preset["color2"])
    # The dab family is the fill snapshot colours, so changing
    # Fill colour recolours the fluid deposit, while the mode
    # keeps its own analogous play around them.
    adapted = dict(stroke)
    adapted["c"] = fill_color
    adapted["c2"] = fill2
    deposits = []

    def add_deposit(x, y, rx, ry, angle, alpha, shade):
        factor = _face_pattern_factor(style, x, y, bbox, seed, zoom)
        grad = _face_gradient_factor(style, x, y, bbox)
        if grad > 0.0:
            shade = _mix_colors(shade, QColor(fill2), grad * 0.88)
        alpha = alpha * fill_alpha * (0.36 + 0.82 * factor)
        size = 0.76 + 0.36 * factor
        deposits.append((x, y, max(0.5, rx * size),
                         max(0.5, ry * size), angle,
                         max(0.0, min(1.0, alpha)), shade.name()))

    if fluid == "clouds":
        # Island and partial tufts spread over the face area in
        # staggered, jittered rows, clipped by the face. Row
        # spacing follows the brush width, so tufts keep their
        # size against the model as zoom changes.
        # A faint green wash under the tufts tints the gaps
        # between islands without closing them: the tufts stay
        # the reading, the face does not fall back to paper.
        wash_y = top - width * 0.5
        while wash_y <= bottom + width * 0.5:
            wash_x = left - width * 0.5
            while wash_x <= right + width * 0.5:
                add_deposit(wash_x + rng.gauss(0.0, width * 0.25),
                            wash_y + rng.gauss(0.0, width * 0.25),
                            width * 1.25, width * 1.05, 0.0, 0.24,
                            QColor(fill_color))
                wash_x += width * 1.35
            wash_y += width * 1.35
        row_step = width * (1.62 if fluid == "clouds" else 1.15)
        rows = max(1, min(70, int((bottom - top) / row_step) + 2))
        for row in range(rows):
            y = top - row_step * 0.35 + row * row_step
            y += rng.gauss(0.0, width * 0.10)
            offset = width * (0.45 if row % 2 else 0.0)
            run = [[(left - width * 1.2 - offset, y, True),
                    (right + width * 1.2, y, True)]]
            row_stroke = dict(adapted)
            row_stroke["id"] = f"{stroke.get('id', 'draft')}-face-{row}"
            geo = _tuft_geometry(run, row_stroke,
                                 width * (1.55 if fluid == "foliage"
                                          else 1.30), zoom, fluid)
            for (x, yy, rx, ry, angle, alpha, tone, layer,
                 _island) in geo["lobes"]:
                shade = (_cloud_lobe_color(row_stroke, tone, 1.0, layer)
                         if fluid == "clouds" else
                         _foliage_lobe_color(row_stroke, tone, 1.0, layer))
                add_deposit(x, yy, rx, ry, angle, alpha * 1.45, shade)
        return deposits

    if fluid in BACKGROUND_FLUIDS:
        # Smoke, Clouds and Dust: the same analogous-cloud
        # background game, spread over the face area instead of
        # along a stroke band. Density crowds the dabs, cloud
        # size scales them, spread widens their scatter and
        # tone variation drifts each dab in its family; Smoke
        # keeps its upward drift and rounder, wider clouds,
        # Clouds stay paler and rounder, Dust keeps its sand
        # wash profile exactly in character.
        shape = preset["cloud_profile"]
        snap = _clean_background_clouds(
            stroke.get("background_clouds") or stroke.get("dust_clouds"),
            fluid) or _background_defaults(fluid)
        density = _fx01(snap.get("density"),
                        preset["background"]["density"])
        cloud_size = _fx01(snap.get("cloud_size"),
                           preset["background"]["cloud_size"])
        spread = _fx01(snap.get("spread"),
                       preset["background"]["spread"])
        variation = _fx01(snap.get("tone_variation"),
                          preset["background"]["tone_variation"])
        profile = PROFILES.get(str(stroke.get("pf") or preset["profile"]),
                               PROFILES["even"])
        soft_ratio = max(0.25, min(2.5, _num(stroke.get("soft"),
                                             preset["soft"])
                                   / max(0.05, preset["soft"])))
        jitter_ratio = max(0.0, min(2.5, _num(stroke.get("jt"),
                                              preset["jitter"])
                                    / max(0.05, preset["jitter"])))
        size_scale = 0.65 + 1.05 * cloud_size
        alpha_scale = (shape["alpha"] * profile["alpha"]
                       * (1.0 - 0.18 * (soft_ratio - 1.0)))
        base = max(0.05, min(1.0, float(stroke.get("a",
                                                    preset["alpha"]))))
        spacing = width * (0.92 - 0.52 * density)
        area = (right - left + width) * (bottom - top + width)
        if area / max(1.0, spacing * spacing) > 2600:
            spacing = math.sqrt(area / 2600.0)
        y = top - spacing * 0.5
        row = 0
        while y <= bottom + spacing * 0.5:
            x = left - spacing * 0.5 + (spacing * 0.5 if row % 2 else 0.0)
            while x <= right + spacing * 0.5:
                jx = rng.gauss(0.0, spacing * 0.34
                               * (0.7 + 0.3 * jitter_ratio))
                jy = rng.gauss(0.0, spacing * 0.34
                               * (0.7 + 0.3 * jitter_ratio))
                alpha = base * rng.uniform(0.30, 0.58)
                alpha *= 0.55 + 0.95 * density
                alpha *= alpha_scale * 1.80
                tone = (rng.random() * 2.0 - 1.0) * variation
                shade = _analogous_cloud_color(adapted, tone, 1.0)
                add_deposit(
                    x + jx + rng.gauss(0.0, width * 0.10 * spread),
                    y + jy + shape["drift_y"] * width,
                    width * size_scale * rng.uniform(0.55, 1.10)
                    * shape["rx"] * profile["rx"],
                    width * size_scale * rng.uniform(0.42, 0.72)
                    * shape["ry"] * profile["ry"]
                    * (1.0 + 0.12 * (soft_ratio - 1.0)),
                    rng.uniform(-shape["angle"], shape["angle"])
                    * (0.65 + 0.35 * jitter_ratio),
                    alpha, shade)
                x += spacing
            y += spacing
            row += 1
        return deposits

    # Fill, Gelatinous and Liquid: overlapping soft-shell dabs
    # of the mode body. Fill is broad and matte, Gelatinous is
    # translucent and layered, Liquid is tighter and stronger
    # with a small lit offset; softness, profile and jitter
    # shape every dab as they shape the stroke body.
    soft = float(stroke.get("soft", preset["soft"]))
    alpha_base = float(stroke.get("a", preset["alpha"]))
    jitter = float(stroke.get("jt", preset["jitter"]))
    profile = str(stroke.get("pf", preset["profile"]))
    shells = _soft_shells(width, soft, alpha_base, profile)
    if len(shells) > 6:
        # A face dab needs the shell falloff, not every shell:
        # six sampled shells keep the body character without
        # thousands of deposits over a large face.
        picks = [round(i * (len(shells) - 1) / 5.0) for i in range(6)]
        shells = [shells[i] for i in picks]
    spacing = width * (0.90 - 0.30 * soft)
    area = (right - left + width) * (bottom - top + width)
    if area / max(1.0, spacing * spacing) > 1500:
        spacing = math.sqrt(area / 1500.0)
    amount = _jitter_amount(jitter, width) * 0.55
    y = top - spacing * 0.4
    row = 0
    while y <= bottom + spacing * 0.4:
        x = left - spacing * 0.4 + (spacing * 0.5 if row % 2 else 0.0)
        while x <= right + spacing * 0.4:
            cx = x + rng.gauss(0.0, spacing * 0.30 + amount)
            cy = y + rng.gauss(0.0, spacing * 0.30 + amount)
            dab_scale = rng.uniform(0.82, 1.28)
            # A broad soft base under each dab keeps the body
            # continuous across the face; the shells above it
            # carry the mode texture.
            add_deposit(cx, cy, spacing * 1.28, spacing * 1.12,
                        0.0, alpha_base * 0.80,
                        QColor(fill_color))
            squish = {"fill": 1.0, "gelatinous": 0.92,
                      "liquid": 0.78}.get(fluid, 1.0)
            squish *= rng.uniform(0.88, 1.12)
            angle = rng.gauss(0.0, 0.16 + 0.30 * jitter)
            for shell, (shell_width, shell_alpha) in enumerate(shells):
                if shell_alpha <= 0.004:
                    continue
                shade = _shell_color(fill_color, fill2, shell,
                                     len(shells),
                                     "out" if fill2 != fill_color
                                     else "off")
                drift = rng.uniform(-0.07, 0.07)
                if drift > 0.0:
                    shade = _mix_colors(shade, QColor("#ffffff"), drift)
                elif drift < 0.0:
                    shade = _mix_colors(shade, QColor("#000000"), -drift)
                add_deposit(cx, cy, shell_width * 0.95 * dab_scale,
                            shell_width * 0.95 * squish * dab_scale,
                            angle,
                            shell_alpha * 1.85, shade)
            if fluid in ("gelatinous", "liquid") and rng.random() < 0.38:
                # A small lit offset inside the dab, stronger in
                # Liquid, so the body reads wet rather than flat.
                shade = _mix_colors(QColor(fill_color), QColor("#ffffff"),
                                    0.55 if fluid == "liquid" else 0.38)
                add_deposit(cx - width * 0.10, cy - width * 0.12,
                            width * 0.20, width * 0.13, angle,
                            alpha_base * (0.30 if fluid == "liquid"
                                          else 0.20), shade)
            x += spacing
        y += spacing
        row += 1
    return deposits


def _paint_face_fluid_interior(painter, runs, stroke, holes_pts=None,
                               width=30.0, zoom=1.0):
    """The painted face interior: fluid brush, clipped to the face.

    Deposits are laid over the whole face area and clipped by
    the face outline with its holes empty, so no dab crosses
    into a hole or outside the face.
    """
    path = _fill_path(runs, holes_pts)
    if path.isEmpty():
        return
    deposits = _face_fluid_deposits(runs, holes_pts, stroke, width, zoom)
    painter.save()
    painter.setClipPath(path, Qt.ClipOperation.IntersectClip)
    painter.setPen(Qt.NoPen)
    for x, y, rx, ry, angle, alpha, colour in deposits:
        shade = QColor(colour)
        shade.setAlphaF(max(0.0, min(1.0, alpha)))
        gradient = QRadialGradient(QPointF(0.0, 0.0), 1.0)
        gradient.setColorAt(0.0, shade)
        middle = QColor(shade)
        middle.setAlphaF(shade.alphaF() * 0.76)
        gradient.setColorAt(0.58, middle)
        rim = QColor(shade)
        rim.setAlphaF(0.0)
        gradient.setColorAt(1.0, rim)
        painter.save()
        painter.translate(x, y)
        painter.rotate(math.degrees(angle))
        painter.scale(max(0.5, rx), max(0.5, ry))
        painter.setBrush(QBrush(gradient))
        painter.drawEllipse(QPointF(0.0, 0.0), 1.0, 1.0)
        painter.restore()
    painter.restore()
    painter.setBrush(Qt.NoBrush)


def _paint_body(painter, pts, stroke, holes_pts=None, zoom=1.0,
                skip_fill=False):
    runs = _runs(pts)
    if not runs:
        return
    width = float(stroke.get("w", 30))
    soft = float(stroke.get("soft", 0.8))
    alpha = float(stroke.get("a", 0.5))
    jitter = float(stroke.get("jt", 0.3))
    profile = str(stroke.get("pf", "soft"))
    color = str(stroke.get("c", "#b0b0b0"))
    color2 = str(stroke.get("c2", "#ffffff"))
    grad_mode = "out" if color2 and color2 != color else "off"
    seed = _hash_text(stroke.get("id", "draft"))
    amount = _jitter_amount(jitter, width)
    shells = _soft_shells(width, soft, alpha, profile)

    if stroke.get("fill") and not skip_fill:
        _paint_fill_zone(painter, runs, stroke, holes_pts, zoom)
        if _contour_none(stroke):
            return

    for shell, (shell_width, shell_alpha) in enumerate(shells):
        if shell_alpha <= 0.004:
            continue
        wobble = _jitter(pts, amount, seed, shell)
        shade = _shell_color(color, color2, shell, len(shells), grad_mode)
        shade.setAlphaF(max(0.0, min(1.0, shell_alpha)))
        pen = QPen(shade, max(0.5, shell_width))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        pen.setStyle(Qt.SolidLine)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        for run in _runs(wobble):
            if len(run) == 1:
                radius = max(0.5, shell_width / 2.0)
                painter.drawEllipse(QPointF(run[0][0], run[0][1]), radius, radius)
                continue
            poly = QPolygonF([QPointF(p[0], p[1]) for p in run])
            painter.drawPolyline(poly)


# ---------------------------------------------------------------------------
# Smoke, Clouds, Dust and Foliage as background only, after Dust.
# There are no grains at all: the stroke is soft clouds of
# analogous tone, overlapping
# into a wash that is denser at the centre, thins past the band
# edges and dissolves at the open ends. Density crowds and
# strengthens the clouds, cloud size scales them, spread widens
# the wash and tone variation drifts each cloud in hue while
# staying in the same family as the stroke colour. The mode
# profile only changes the cloud shape and behaviour: Smoke
# rounder, wider and drifting up; Clouds rounder and paler;
# Foliage filled island and partial tufts from the same game;
# Dust neutral, keeping its approved geometry exactly.
# Softness, jitter and Profile
# shape the clouds too, normalised by the mode preset so opening
# a mode paints its designed wash. The seed is the stroke id, so
# the wash never shimmers between frames or while orbiting, and
# the width arriving here is already zoom-scaled, so the clouds
# grow and shrink with the model. Counts follow stroke length
# over width, so zooming keeps the same coverage, only larger.
# ---------------------------------------------------------------------------
def _stroke_segments(run):
    """``(segments, total, closed)`` for one run of screen points."""
    pts = [(float(x), float(y)) for x, y, _front in run]
    closed = (len(pts) > 2
              and math.hypot(pts[0][0] - pts[-1][0],
                             pts[0][1] - pts[-1][1]) <= 1.0)
    if closed and pts[0] != pts[-1]:
        pts = pts + [pts[0]]
    segments = []
    total = 0.0
    for a, b in zip(pts, pts[1:]):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length <= 1e-9:
            continue
        segments.append((a, b, length, total))
        total += length
    return segments, total, closed


def _sample_run(segments, total, dist):
    """Centre point and tangent at one distance along a run."""
    dist = max(0.0, min(total, dist))
    seg = segments[-1]
    for item in segments:
        if item[3] + item[2] >= dist:
            seg = item
            break
    a, b, length, start = seg
    t = (dist - start) / length if length > 0 else 0.0
    return ((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t),
            ((b[0] - a[0]) / length, (b[1] - a[1]) / length))


def _background_cloud_geometry(runs, stroke, width, zoom=1.0):
    """Background clouds for one background-mode stroke.

    Clouds are ``(x, y, rx, ry, angle, alpha, tone)`` soft
    ellipses of analogous tone. Alphas already carry the stroke
    opacity, so the viewport painter and the SVG export lay the
    exact same wash. The random sequence is the Dust sequence for
    every background mode; the profile only scales the values, so
    Dust itself -- neutral profile, Even, preset softness and
    jitter -- reproduces its previous geometry cloud for cloud.
    """
    import random
    fluid = str(stroke.get("fluid") or "smoke").lower()
    if fluid not in BACKGROUND_FLUIDS:
        fluid = "smoke"
    preset = FLUIDS[fluid]
    shape = preset["cloud_profile"]
    snap = _clean_background_clouds(
        stroke.get("background_clouds") or stroke.get("dust_clouds"),
        fluid) or _background_defaults(fluid)
    base = max(0.05, min(1.0, float(stroke.get("a", 0.9))))
    seed = _hash_text(stroke.get("id", "draft"))
    rng = random.Random((seed ^ 0xC10D5) & 0x7FFFFFFF)
    density = _fx01(snap.get("density"), preset["background"]["density"])
    cloud_size = _fx01(snap.get("cloud_size"),
                       preset["background"]["cloud_size"])
    spread = _fx01(snap.get("spread"), preset["background"]["spread"])
    variation = _fx01(snap.get("tone_variation"),
                      preset["background"]["tone_variation"])
    width = max(1.0, float(width))
    profile = PROFILES.get(str(stroke.get("pf") or preset["profile"]),
                           PROFILES["even"])
    # Softness and jitter are relative to the mode preset: at the
    # preset values every factor is 1, so each mode opens as
    # designed and Dust is unchanged. Softer weakens and rounds
    # the clouds; more jitter scatters and turns them more.
    soft_ratio = max(0.25, min(2.5, _num(stroke.get("soft"),
                                         preset["soft"])
                               / max(0.05, preset["soft"])))
    jitter_ratio = max(0.0, min(2.5, _num(stroke.get("jt"),
                                          preset["jitter"])
                                / max(0.05, preset["jitter"])))
    reach = (0.80 + 0.50 * spread) * shape["reach"] * profile["reach"]
    size_scale = 0.65 + 1.05 * cloud_size
    side_sigma = shape["side"] * (0.75 + 0.25 * jitter_ratio)
    angle_jitter = shape["angle"] * (0.65 + 0.35 * jitter_ratio)
    alpha_scale = (shape["alpha"] * profile["alpha"]
                   * (1.0 - 0.18 * (soft_ratio - 1.0)))
    rx_scale = shape["rx"] * profile["rx"]
    ry_scale = (shape["ry"] * profile["ry"]
                * (1.0 + 0.12 * (soft_ratio - 1.0)))
    clouds = []
    for run in runs:
        segments, total, closed = _stroke_segments(run)
        if total < 1.0 or not segments:
            continue
        # Density crowds the clouds along the stroke; even at zero
        # a faint wash remains, and at full density the clouds
        # overlap into a near-solid background.
        step = width * (0.85 - 0.55 * density)
        count = max(3, min(1400, int(total / max(4.0, step)) + 1))
        for index in range(count):
            if fluid == "dust":
                # The approved Dust wash keeps its exact random
                # placement, cloud for cloud.
                dist = rng.random() * total
            else:
                # Smoke, Clouds and Foliage stratify the same
                # random draw along the stroke, so their wider,
                # fainter clouds cannot cluster and leave a gap.
                dist = (index + rng.random()) * total / count
            (px, py), (tx, ty) = _sample_run(segments, total, dist)
            nx, ny = -ty, tx
            side = max(-1.15, min(1.15, rng.gauss(0.0, side_sigma)))
            offset = side * width * 0.5 * reach
            alpha = base * rng.uniform(0.24, 0.50)
            alpha *= 0.50 + 0.90 * density
            alpha *= 1.0 - 0.35 * min(1.0, abs(side))
            alpha *= alpha_scale
            if not closed:
                end = (min(dist, total - dist)
                       / max(1.0, width * 1.1 * shape["end"]))
                alpha *= max(0.08, min(1.0, end))
            clouds.append((
                px + nx * offset,
                py + ny * offset + shape["drift_y"] * width,
                width * size_scale * rng.uniform(0.55, 1.10) * rx_scale,
                width * size_scale * rng.uniform(0.26, 0.50) * ry_scale,
                math.atan2(ty, tx) + rng.uniform(-angle_jitter,
                                                  angle_jitter),
                max(0.0, min(1.0, alpha)),
                (rng.random() * 2.0 - 1.0) * variation))
    return {"clouds": clouds, "count": len(clouds)}


def _dust_cloud_geometry(runs, stroke, width, zoom=1.0):
    """Legacy name: the background clouds of a Dust stroke."""
    return _background_cloud_geometry(runs, stroke, width, zoom)


def _analogous_cloud_color(stroke, tone, alpha):
    """One background-cloud colour, analogous to the stroke colour.

    The hue strays at most about 24 degrees to either side of the
    stroke colour, with a small saturation and value drift, so
    the wash stays in the same family instead of turning into a
    contrasting colour. Dust keeps its exact previous colour
    play; the other modes also lighten towards a pale version of
    their own colour on the positive side and deepen on the
    negative side, which is what lets grey Smoke and near-white
    Clouds vary in tone without inventing a foreign hue.
    """
    fluid = str(stroke.get("fluid") or "").lower()
    base = QColor(str(stroke.get("c", SAND_COLOR)))
    if not base.isValid():
        base = QColor(SAND_COLOR)
    hue, sat, value, _alpha = base.getHsvF()
    if fluid == "dust":
        if hue < 0.0:
            hue = 0.09
        shade = QColor.fromHsvF(
            (hue + tone * 0.067) % 1.0,
            max(0.0, min(1.0, sat * (1.0 + 0.05 * abs(tone)))),
            max(0.0, min(1.0, value * (1.0 + 0.10 * tone))))
        shade.setAlphaF(max(0.0, min(1.0, alpha)))
        return shade
    if hue < 0.0:
        hue = 0.58
    tone = max(-1.0, min(1.0, float(tone)))
    shade = QColor.fromHsvF(
        (hue + tone * 0.055) % 1.0,
        max(0.0, min(1.0, sat * (1.0 - 0.18 * max(0.0, tone)
                                  + 0.10 * max(0.0, -tone)))),
        max(0.0, min(1.0, value * (1.0 + 0.16 * tone))))
    if tone > 0.0:
        # A saturated panel colour stays itself; only pale preset
        # families wash toward white as before.
        shade = _mix_colors(shade, QColor("#ffffff"),
                            tone * 0.28 * (1.0 - 0.72 * min(1.0, sat)))
    shade.setAlphaF(max(0.0, min(1.0, alpha)))
    return shade


def _paint_background_clouds(painter, runs, stroke, width, zoom=1.0):
    """Background only: analogous-tone clouds, no grains or body."""
    geo = _background_cloud_geometry(runs, stroke, width, zoom)
    painter.setPen(Qt.NoPen)
    for x, y, rx, ry, angle, alpha, tone in geo["clouds"]:
        shade = _analogous_cloud_color(stroke, tone, alpha)
        gradient = QRadialGradient(QPointF(0.0, 0.0), 1.0)
        gradient.setColorAt(0.0, shade)
        rim = QColor(shade)
        rim.setAlphaF(0.0)
        gradient.setColorAt(1.0, rim)
        painter.save()
        painter.translate(x, y)
        painter.rotate(math.degrees(angle))
        painter.scale(max(0.5, rx), max(0.5, ry))
        painter.setBrush(QBrush(gradient))
        painter.drawEllipse(QPointF(0.0, 0.0), 1.0, 1.0)
        painter.restore()
    painter.setBrush(Qt.NoBrush)


def _paint_dust_clouds(painter, runs, stroke, width, zoom=1.0):
    """Legacy name: Dust as background only, no grains."""
    _paint_background_clouds(painter, runs, stroke, width, zoom)


# ---------------------------------------------------------------------------
# Foliage as concentrated tufts, translated from the Dust
# background game. The stroke is not a continuous band: it is a
# group of filled, near-circular islands of varied size laid
# along the path, mixed with partial tufts -- filled sectors,
# segments and crescents of a circle -- each built from
# overlapping soft clouds of close analogous greens. Every tuft
# has its own deeper core, intermediate lobes filling the part
# present out to a porous rim, and spaced lighter-green touches
# on its lit upper side, while quieter gaps remain between
# touches and between tufts. There are no individual leaves,
# roots, strands, drops, hairs or grains. Background clouds
# govern how filled each tuft is, its size, how far centres
# stray from the path and analogous tone variation; island
# tufts govern how many tufts group along the stroke and how
# varied their sizes are, partial tufts what share is born
# incomplete, and top light governs the spaced lit touches.
# The seed is the stroke id and counts follow length over
# width, so the tufts scale with zoom as part of the model
# and never shimmer while orbiting.
# ---------------------------------------------------------------------------
def _tuft_geometry(runs, stroke, width, zoom=1.0, mode="foliage"):
    """Filled island and partial tufts for one Foliage stroke.

    Lobes are ``(x, y, rx, ry, angle, alpha, tone, layer,
    island)`` with layer shadow, mid or highlight, already in
    painting order. ``islands`` records each tuft centre and
    radius and ``island_details`` whether it is whole or a
    partial sector, segment or crescent, with the fraction of
    the circle present, so the mixed reading is measurable, not
    only visual. Alphas carry the stroke opacity, so the
    viewport painter and the SVG export lay the same tufts.
    """
    import random
    mode = "clouds" if mode == "clouds" else "foliage"
    preset = FLUIDS[mode]
    background = _clean_background_clouds(
        stroke.get("background_clouds") or stroke.get("dust_clouds"),
        mode) or _background_defaults(mode)
    if mode == "clouds":
        masses = _clean_cloud_masses(
            stroke.get("cloud_masses")) or dict(CLOUD_MASS_DEFAULTS)
    else:
        masses = _clean_foliage_masses(
            stroke.get("foliage_masses") or stroke.get("flow_foliage")
            or stroke.get("root_foliage")) or dict(FOLIAGE_MASS_DEFAULTS)
    base = max(0.05, min(1.0, float(stroke.get("a", preset["alpha"]))))
    seed = _hash_text(stroke.get("id", "draft"))
    rng = random.Random((seed ^ 0xF01A6E) & 0x7FFFFFFF)
    # A separate stream decides partial tufts, so turning the
    # share to zero returns the whole-island geometry exactly.
    partial_rng = random.Random((seed ^ 0x9A27C1) & 0x7FFFFFFF)
    # A separate stream lays the spiky outward lobes, so
    # turning Spiky tufts to zero returns the previous
    # gathered/exploded geometry exactly.
    spiky_rng = random.Random((seed ^ 0x591C7) & 0x7FFFFFFF)
    density = _fx01(background.get("density"),
                    preset["background"]["density"])
    cloud_size = _fx01(background.get("cloud_size"),
                       preset["background"]["cloud_size"])
    spread = _fx01(background.get("spread"),
                   preset["background"]["spread"])
    variation = _fx01(background.get("tone_variation"),
                      preset["background"]["tone_variation"])
    tufts = _fx01(masses.get("clusters"),
                  FOLIAGE_MASS_DEFAULTS["clusters"])
    partial_share = _fx01(masses.get("partial"),
                          FOLIAGE_MASS_DEFAULTS["partial"])
    top_light = _fx01(masses.get("top_light"),
                      FOLIAGE_MASS_DEFAULTS["top_light"])
    exploded = (_fx01(masses.get("exploded"),
                      FOLIAGE_MASS_DEFAULTS["exploded"])
                if mode == "foliage" else 0.0)
    # Spiky tufts bristle only in Foliage. Clouds keep their
    # larger tufts as they are, neither exploded nor spiky.
    spiky = (_fx01(masses.get("spiky"),
                   FOLIAGE_MASS_DEFAULTS["spiky"])
             if mode == "foliage" else 0.0)
    # Cloud tufts are the foliage tufts made larger, as they are:
    # same filled near-circular islands, no explosion.
    tuft_scale = 1.58 if mode == "clouds" else 1.0
    width = max(1.0, float(width))
    profile = PROFILES.get(str(stroke.get("pf") or preset["profile"]),
                           PROFILES["even"])
    # Softness and jitter are relative to the Foliage preset, as
    # in the other background modes: opening Foliage paints the
    # designed tufts, softer rounds and weakens each island, and
    # more jitter lets centres and rims stray further.
    soft_ratio = max(0.25, min(2.5, _num(stroke.get("soft"),
                                         preset["soft"])
                               / max(0.05, preset["soft"])))
    jitter_ratio = max(0.0, min(2.5, _num(stroke.get("jt"),
                                          preset["jitter"])
                                / max(0.05, preset["jitter"])))
    size_scale = 0.62 + 1.02 * cloud_size
    alpha_scale = (profile["alpha"]
                   * (1.0 - 0.14 * (soft_ratio - 1.0)))
    roundness = 1.0 + 0.10 * (soft_ratio - 1.0)
    # More tufts means more, smaller islands grouped closer,
    # with shadow gaps still showing between many of them;
    # fewer means larger, calmer islands. Island radius follows
    # cloud size, so the background controls keep their meaning.
    spacing = width * (1.30 - 0.56 * tufts) * (1.34 if mode == "clouds" else 1.0)
    island_scale = 1.14 - 0.30 * tufts
    centre_sigma = (0.20 + 0.42 * spread) * (0.72 + 0.28 * jitter_ratio)
    lobes = []
    islands = []
    island_details = []
    highlight_islands = 0

    for run in runs:
        segments, total, closed = _stroke_segments(run)
        if total < 1.0 or not segments:
            continue
        ys = [float(point[1]) for point in run]
        y_top, y_bottom = min(ys), max(ys)
        y_span = y_bottom - y_top
        count = max(1, min(420, int(total / max(3.0, spacing)) + 1))
        for index in range(count):
            island_id = len(islands)
            # Stratified with bounded jitter: islands stay
            # irregularly grouped without merging into one band
            # or opening a long empty stretch.
            dist = ((index + 0.30 + 0.40 * rng.random())
                    * total / count)
            (px, py), (tx, ty) = _sample_run(segments, total, dist)
            nx, ny = -ty, tx
            if closed:
                end_factor = 1.0
            else:
                end_factor = 0.58 + 0.42 * min(
                    1.0, min(dist, total - dist) / max(1.0, width))
            # Light belongs to the upper side. On a tall run the
            # upper islands receive it; on a level band every
            # island can, in its own upper half.
            if y_span > width * 0.75:
                vertical_rank = 1.0 - (py - y_top) / max(1.0, y_span)
            else:
                vertical_rank = 0.74
            vertical_rank = max(0.0, min(1.0, vertical_rank))

            # Varied island sizes are the point: a broad spread
            # of scales, widened by the tuft setting, never a
            # repeated module. The slow sine keeps neighbours
            # from all landing on the same size by chance.
            size_roll = rng.random()
            if size_roll < 0.22:
                varied = rng.uniform(0.58, 0.78)
            elif size_roll < 0.78:
                varied = rng.uniform(0.80, 1.12)
            else:
                varied = rng.uniform(1.14, 1.42)
            varied *= 1.0 + 0.10 * math.sin(index * 2.399963) * (
                0.45 + 0.55 * tufts)
            radius = (width * 0.64 * size_scale * island_scale
                      * varied * (0.82 + 0.18 * end_factor)
                      * tuft_scale)
            radius *= 0.92 + 0.16 * spread
            # Island centres concentrate near the path; spread
            # lets the group breathe sideways, jitter breaks
            # any mechanical alignment.
            side = max(-1.0, min(1.0, rng.gauss(0.0, centre_sigma)))
            along_centre = rng.gauss(
                0.0, width * 0.10 * (0.6 + 0.4 * jitter_ratio))
            cx = px + tx * along_centre + nx * side * width * 0.5
            cy = py + ty * along_centre + ny * side * width * 0.5

            # Partial tufts: a share of the islands is born
            # incomplete, as a filled sector, segment or
            # crescent of the circle, mixed among whole islands
            # so the canopy stops reading as repeated discs. The
            # present fraction stays between about one third and
            # three quarters, and a partial tuft grows a little
            # to compensate for its missing part.
            partial = None
            if partial_rng.random() < partial_share:
                kind_roll = partial_rng.random()
                if kind_roll < 0.45:
                    kind = "sector"
                elif kind_roll < 0.75:
                    kind = "segment"
                else:
                    kind = "crescent"
                fraction = partial_rng.uniform(0.34, 0.76)
                direction = partial_rng.uniform(0.0, TAU)
                radius *= partial_rng.uniform(1.10, 1.28)
                partial = {"kind": kind, "fraction": fraction,
                           "direction": direction}
            # Exploded foliage tufts: each tuft opens outward,
            # lobes travelling away from its centre and breaking
            # into smaller fragments, while the tuft still reads
            # as one dispersed green chumaco. Clouds never burst.
            burst = 0.0
            if exploded > 0.0:
                burst = exploded * partial_rng.uniform(0.55, 1.30)
            islands.append((cx, cy, radius))
            island_details.append({
                "centre": (cx, cy), "radius": radius,
                "partial": partial is not None,
                "kind": partial["kind"] if partial else "whole",
                "fraction": (partial["fraction"] if partial
                             else 1.0),
                "direction": (partial["direction"] if partial
                              else 0.0),
                "exploded": burst,
                "spiky": spiky,
                "spike_count": 0,
                "spike_lengths": [],
                "spike_tip_ratios": [],
                "spike_angles": [],
            })

            def present_margin(ox, oy):
                """Signed room inside the present part, or None.

                Positive means the lobe centre sits inside the
                part of the circle that exists, by that many
                pixels; negative means it falls in the missing
                part. Whole islands return None.
                """
                if partial is None:
                    return None
                dx, dy = math.cos(partial["direction"]), math.sin(
                    partial["direction"])
                fraction = partial["fraction"]
                if partial["kind"] == "sector":
                    # Present wedge centred on the direction,
                    # spanning the present fraction of the turn.
                    half = math.pi * fraction
                    along = ox * dx + oy * dy
                    across = -ox * dy + oy * dx
                    dist = math.hypot(ox, oy)
                    if dist < 1e-6:
                        return radius * 0.20
                    # Distance to the nearer radial edge.
                    return (along * math.sin(half)
                            - abs(across) * math.cos(half))
                if partial["kind"] == "segment":
                    # Present side of a chord: the cut sits at
                    # this projection along the direction, so a
                    # larger fraction keeps more of the circle.
                    cut = radius * (2.0 * fraction - 1.0) * 0.92
                    return cut - (ox * dx + oy * dy)
                # Crescent: the circle minus a cutting disc
                # pushed toward the direction. A smaller present
                # fraction lets the cut bite deeper.
                cut_centre = radius * (0.30 + 0.55 * fraction)
                cut_radius = radius * (1.28 - 0.62 * fraction)
                return (math.hypot(ox - dx * cut_centre,
                                   oy - dy * cut_centre)
                        - cut_radius)

            def present_centroid():
                """Where the present part balances, as an offset."""
                if partial is None:
                    return (0.0, 0.0)
                dx, dy = math.cos(partial["direction"]), math.sin(
                    partial["direction"])
                fraction = partial["fraction"]
                if partial["kind"] == "sector":
                    reach = radius * (0.16 + 0.30 * fraction)
                    return (dx * reach, dy * reach)
                if partial["kind"] == "segment":
                    reach = radius * (0.58 - 0.42 * fraction)
                    return (-dx * reach, -dy * reach)
                reach = radius * (0.62 - 0.38 * fraction)
                return (-dx * reach, -dy * reach)

            def add_lobe(layer, offset_radius, lobe_radius,
                         alpha, upper_bias=0.0, centre_shift=None):
                """One near-circular cloud inside this tuft.

                In a partial tuft the centre is resampled until
                it lands in the part present, and the lobe
                shrinks near the cut, so the missing part stays
                missing while the cut edge stays porous rather
                than ruled. Returns False only when a lit touch
                finds no present upper side to sit on.
                """
                shift_x, shift_y = centre_shift or (0.0, 0.0)
                ox = oy = 0.0
                margin = None
                for _attempt in range(28):
                    angle = rng.uniform(0.0, TAU)
                    reach = offset_radius * math.sqrt(rng.random())
                    ox = math.cos(angle) * reach + shift_x
                    oy = math.sin(angle) * reach + shift_y
                    if upper_bias:
                        oy = (-abs(oy - shift_y) * upper_bias
                              + shift_y
                              - radius * rng.uniform(0.08, 0.30))
                    if partial is None:
                        break
                    margin = present_margin(ox, oy)
                    if margin is not None and margin < 0.0:
                        continue
                    if upper_bias and oy > radius * 0.18:
                        # Light does not move to the lower side
                        # just because the upper part is missing.
                        continue
                    break
                else:
                    if upper_bias:
                        return False
                    # Fall back to the balance point of the part
                    # present, with a little scatter, rather
                    # than dropping the lobe.
                    base_x, base_y = present_centroid()
                    ox = base_x + rng.gauss(0.0, radius * 0.10)
                    oy = base_y + rng.gauss(0.0, radius * 0.10)
                    margin = present_margin(ox, oy)
                if partial is not None:
                    if margin is None:
                        margin = present_margin(ox, oy)
                    room = max(0.0, margin or 0.0)
                    # Smaller near the cut and overall a little
                    # tighter, so soft rims do not refill the
                    # missing part.
                    lobe_radius *= 0.74 + 0.24 * min(
                        1.0, room / max(1.0, radius * 0.55))
                if burst > 0.0:
                    # Travel outward from the tuft centre; the
                    # farther a lobe sits, the more it separates,
                    # and every lobe breaks a little smaller.
                    ox *= 1.0 + 0.92 * burst
                    oy *= 1.0 + 0.92 * burst
                    lobe_radius *= max(0.55, 1.0 - 0.30 * burst)
                    alpha *= max(0.62, 1.0 - 0.14 * burst)
                # Near-circular by construction: the two radii
                # stay close, whatever the stroke direction.
                squish = rng.uniform(0.78, 1.28) * roundness
                squish = max(0.70, min(1.42, squish))
                lobes.append((
                    cx + ox, cy + oy,
                    max(0.5, lobe_radius * math.sqrt(squish)),
                    max(0.5, lobe_radius / math.sqrt(squish)),
                    rng.uniform(0.0, math.pi),
                    max(0.0, min(1.0, alpha)),
                    (rng.random() * 2.0 - 1.0) * variation,
                    layer, island_id))
                return True

            # Shadow core: large filled clouds centred in the
            # tuft, so it reads solid and dark inside, never as
            # a ring or an outline. In a partial tuft the core
            # sits at the balance point of the part present and
            # the counts follow the present fraction, so the
            # filled part keeps the same density as a whole
            # island instead of crowding into less area.
            present = partial["fraction"] if partial else 1.0
            centroid = present_centroid()
            shadow_count = 3 + (1 if rng.random() < density else 0)
            shadow_count += 1 if rng.random() < 0.45 * tufts else 0
            if partial:
                shadow_count = max(2, int(round(
                    shadow_count * (0.68 + 0.32 * present))))
            for _ in range(shadow_count):
                alpha = base * rng.uniform(0.34, 0.56)
                alpha *= 0.50 + 0.82 * density
                alpha *= alpha_scale * end_factor
                add_lobe("shadow",
                         radius * (0.34 if partial else 0.48),
                         radius * rng.uniform(0.42, 0.64), alpha,
                         centre_shift=centroid)

            # Intermediate lobes fill the tuft out to its rim:
            # smaller touches concentrated inside the radius,
            # thinning at the edge so the silhouette is porous
            # but still recognisably one near-circular island,
            # or the present part of one.
            mid_count = 6 + int(round(4.0 * density))
            mid_count += 1 if rng.random() < 0.55 * tufts else 0
            if partial:
                mid_count = max(4, int(round(
                    mid_count * (0.72 + 0.28 * present))))
            for _ in range(mid_count):
                rim = rng.random()
                if rim > 0.82 and rng.random() < 0.42 * (1.0 - density):
                    continue
                alpha = base * rng.uniform(0.42, 0.68)
                alpha *= 0.54 + 0.76 * density
                alpha *= 1.0 - 0.30 * rim
                alpha *= alpha_scale * end_factor
                add_lobe("mid", radius * (0.14 + 0.66 * rim),
                         radius * rng.uniform(0.27, 0.48), alpha,
                         centre_shift=(centroid[0] * 0.55,
                                       centroid[1] * 0.55))

            if burst > 0.0:
                # Small fragments thrown past the rim complete the
                # explosion without becoming grains or leaves.
                fragments = int(round(5.0 * burst))
                for _fragment in range(fragments):
                    alpha = base * rng.uniform(0.30, 0.52)
                    alpha *= 0.50 + 0.70 * density
                    alpha *= alpha_scale * end_factor
                    add_lobe("mid", radius * rng.uniform(0.72, 1.02),
                             radius * rng.uniform(0.22, 0.38), alpha,
                             centre_shift=(centroid[0] * 0.4,
                                           centroid[1] * 0.4))

            if spiky > 0.0:
                # Spiky tufts: broad, irregular lobes bristle
                # outward from the rim, like a ruffled chumaco.
                # Each spike is an elongated analogous-tone
                # cloud whose long axis points away from the
                # tuft centre, wide enough never to read as a
                # hair, a root or a drawn leaf. Partial tufts
                # bristle only from the part present, and an
                # exploded tuft throws its spikes a little
                # farther out with the fragments.
                spike_count = int(round(
                    (4.0 + 8.0 * spiky)
                    * (0.68 + 0.32 * present)
                    * spiky_rng.uniform(0.82, 1.18)))
                spike_count = max(2, spike_count)
                base_angle = spiky_rng.uniform(0.0, TAU)
                placed_spikes = 0
                attempts = 0
                while placed_spikes < spike_count and attempts < spike_count * 8:
                    attempts += 1
                    # Stratified around the tuft with bounded
                    # jitter, so the bristle surrounds it
                    # without becoming a regular star.
                    angle = (base_angle
                             + TAU * placed_spikes / spike_count
                             + spiky_rng.uniform(-0.24, 0.24))
                    ux, uy = math.cos(angle), math.sin(angle)
                    length = (radius * (0.34 + 0.62 * spiky)
                              * spiky_rng.uniform(0.72, 1.34)
                              * (1.0 + 0.22 * burst))
                    half_length = length * 0.5
                    centre_dist = (radius * spiky_rng.uniform(0.72, 0.94)
                                   * (1.0 + 0.30 * burst))
                    ox = ux * centre_dist + centroid[0] * 0.35
                    oy = uy * centre_dist + centroid[1] * 0.35
                    if partial is not None:
                        # The base and middle of the spike must
                        # sit in the part present; only its tip
                        # may cross the porous cut edge.
                        base_margin = present_margin(
                            ox - ux * half_length * 0.55,
                            oy - uy * half_length * 0.55)
                        mid_margin = present_margin(ox, oy)
                        if ((base_margin is not None and base_margin < 0.0)
                                or (mid_margin is not None
                                    and mid_margin < -radius * 0.10)):
                            continue
                    spike_width = (radius * (0.19 - 0.055 * spiky)
                                   * spiky_rng.uniform(0.82, 1.30))
                    alpha = base * spiky_rng.uniform(0.38, 0.62)
                    alpha *= 0.54 + 0.76 * density
                    alpha *= alpha_scale * end_factor
                    alpha *= max(0.68, 1.0 - 0.10 * burst)
                    if uy < -0.28 and spiky_rng.random() < 0.55 * top_light:
                        layer = "highlight"
                    elif uy > 0.45 and spiky_rng.random() < 0.45:
                        layer = "shadow"
                    else:
                        layer = "mid"
                    lobes.append((
                        cx + ox, cy + oy,
                        max(0.5, half_length),
                        max(0.5, spike_width),
                        angle,
                        max(0.0, min(1.0, alpha)),
                        (spiky_rng.random() * 2.0 - 1.0) * variation,
                        layer, island_id))
                    detail = island_details[island_id]
                    detail["spike_count"] += 1
                    detail["spike_lengths"].append(length / max(1.0, radius))
                    detail["spike_tip_ratios"].append(
                        (centre_dist + half_length) / max(1.0, radius))
                    detail["spike_angles"].append(angle % TAU)
                    placed_spikes += 1

            # Lit touches: deliberately spaced in the upper half
            # of the tuft, never a solid cap, and only where
            # that upper part is present. Even at full top light
            # some tufts stay in shadow, so dark tufts keep
            # showing between lit ones.
            light_chance = top_light * (0.22 + 0.66 * vertical_rank)
            if rng.random() >= light_chance:
                continue
            touches = 1 + (1 if rng.random() < 0.42 * top_light else 0)
            touches += 1 if (radius > width * 0.62
                             and rng.random() < 0.35 * top_light) else 0
            placed = 0
            for _touch in range(touches):
                alpha = base * (0.44 + 0.66 * top_light)
                alpha *= rng.uniform(0.70, 1.0)
                alpha *= 0.38 + 0.62 * vertical_rank
                alpha *= alpha_scale * end_factor
                if add_lobe("highlight", radius * 0.50,
                            radius * rng.uniform(0.24, 0.42), alpha,
                            upper_bias=1.0):
                    placed += 1
            if placed:
                highlight_islands += 1

    order = {"shadow": 0, "mid": 1, "highlight": 2}
    lobes.sort(key=lambda lobe: order[lobe[7]])
    counts = {layer: sum(1 for lobe in lobes if lobe[7] == layer)
              for layer in order}
    partial_islands = sum(1 for detail in island_details
                          if detail["partial"])
    return {"lobes": lobes, "counts": counts,
            "islands": islands,
            "island_details": island_details,
            "clusters": len(islands),
            "partial_islands": partial_islands,
            "whole_islands": len(islands) - partial_islands,
            "highlight_clusters": highlight_islands,
            "highlight_islands": highlight_islands,
            "mean_burst": (sum(d["exploded"] for d in island_details)
                           / max(1, len(island_details))),
            "mean_radius": (sum(d["radius"] for d in island_details)
                            / max(1, len(island_details))),
            "spike_count": sum(d["spike_count"]
                               for d in island_details),
            "mean_spikes_per_tuft": (
                sum(d["spike_count"] for d in island_details)
                / max(1, len(island_details))),
            "mean_spike_length": (
                sum(sum(d["spike_lengths"]) for d in island_details)
                / max(1, sum(d["spike_count"]
                             for d in island_details))),
            "mean_spike_tip_ratio": (
                sum(sum(d["spike_tip_ratios"])
                    for d in island_details)
                / max(1, sum(d["spike_count"]
                             for d in island_details)))}


def _foliage_island_geometry(runs, stroke, width, zoom=1.0):
    return _tuft_geometry(runs, stroke, width, zoom, "foliage")


def _cloud_tuft_geometry(runs, stroke, width, zoom=1.0):
    """Larger foliage-like tufts for Clouds, unexploded."""
    return _tuft_geometry(runs, stroke, width, zoom, "clouds")


def _foliage_mass_geometry(runs, stroke, width, zoom=1.0):
    """Legacy name: the Foliage island-tuft geometry."""
    return _foliage_island_geometry(runs, stroke, width, zoom)


def _foliage_lobe_color(stroke, tone, alpha, layer):
    """One lobe colour, in close analogous greens.

    The three layers stay in a narrow band around the stroke
    colour: the core is only moderately deeper, the mid lobes
    stay near the base, and the lit touches are only moderately
    lighter and a little warmer. Saturation keeps a green floor
    in every layer, so no lobe reads near-black, yellow or grey,
    even over a pale ground. The stored tone is compressed
    before use, so an older stroke saved with a wide tone
    variation also calms down, while the panel control still
    moves the family in the promised direction. A custom colour
    keeps its own hue family under the same narrow structure.
    """
    base = QColor(str(stroke.get("c", "#2e7d32")))
    if not base.isValid():
        base = QColor("#2e7d32")
    companion = QColor(str(stroke.get("c2", "#66bb6a")))
    if not companion.isValid():
        companion = QColor("#66bb6a")
    # Compress the frozen tone: the opening variation already
    # sits low, and this keeps even a wide saved variation
    # inside the close green family.
    tone = max(-1.0, min(1.0, float(tone))) * 0.38
    hue, sat, value, _alpha = base.getHsvF()
    if hue < 0.0:
        hue = 0.34
    # A green floor on saturation is what removes the grey
    # reading; the ceiling keeps the family from turning neon.
    # Panel colour governs: keep its hue and most of its
    # saturation/value, only narrowing the layer play around it.
    # The preset green still lands in the approved close family.
    sat = max(0.34, min(0.88, sat))
    value = max(0.20, min(0.86, value))
    if layer == "shadow":
        shade = QColor.fromHsvF(
            (hue + 0.006 + tone * 0.006) % 1.0,
            max(0.36, min(0.90, sat * 1.05 + 0.02)),
            max(0.14, min(0.78, value * (0.74 + 0.05 * tone))))
    elif layer == "highlight":
        light_hue, light_sat, light_value, _a = companion.getHsvF()
        if light_hue < 0.0:
            light_hue = hue
        # Stay near the base hue, only a little warmer, and do
        # not let a pale saved companion wash the touch to grey.
        warm_hue = hue + max(-0.020, min(0.004,
                                         light_hue - hue - 0.012))
        shade = QColor.fromHsvF(
            (warm_hue + tone * 0.008) % 1.0,
            max(0.30, min(0.90, max(sat * 0.94, light_sat))),
            max(0.26, min(0.96,
                          value * 1.28 + 0.04 * tone)))
        shade = _mix_colors(shade, companion, 0.12)
        h2, s2, v2, _a2 = shade.getHsvF()
        if h2 >= 0.0 and s2 < 0.34:
            shade = QColor.fromHsvF(h2, 0.34, v2)
    else:
        shade = QColor.fromHsvF(
            (hue + tone * 0.014) % 1.0,
            max(0.32, min(0.90,
                          sat * (1.0 - 0.04 * max(0.0, tone)
                                 + 0.03 * max(0.0, -tone)))),
            max(0.16, min(0.92, value * (1.0 + 0.11 * tone))))
        if tone > 0.0:
            shade = _mix_colors(shade, companion, tone * 0.14)
            h2, s2, v2, _a2 = shade.getHsvF()
            if h2 >= 0.0 and s2 < 0.50:
                shade = QColor.fromHsvF(h2, 0.50, v2)
    # A slightly fuller deposit keeps the rim green over a pale
    # ground instead of washing out to grey at low alpha.
    shade.setAlphaF(max(0.0, min(1.0, alpha * 1.18)))
    return shade


def _cloud_lobe_color(stroke, tone, alpha, layer):
    """One cloud-tuft lobe, in the panel colour family.

    Shadow is only moderately deeper, mid stays at the panel
    colour and highlight moves toward Color 2 on the upper side,
    so the preset reads pale blue-grey while a chosen colour
    remains unmistakably itself.
    """
    base = QColor(str(stroke.get("c", "#e8f0f8")))
    if not base.isValid():
        base = QColor("#e8f0f8")
    companion = QColor(str(stroke.get("c2", "#ffffff")))
    if not companion.isValid():
        companion = QColor("#ffffff")
    tone = max(-1.0, min(1.0, float(tone))) * 0.55
    hue, sat, value, _a = base.getHsvF()
    if hue < 0.0:
        hue = 0.58
    if layer == "shadow":
        shade = QColor.fromHsvF(
            (hue + tone * 0.008) % 1.0,
            max(0.0, min(1.0, sat * 1.28 + 0.035)),
            max(0.08, min(1.0, value * (0.82 + 0.04 * tone))))
    elif layer == "highlight":
        shade = _mix_colors(base, companion, 0.58)
        h2, s2, v2, _a2 = shade.getHsvF()
        if h2 >= 0.0:
            shade = QColor.fromHsvF(
                (h2 + tone * 0.006) % 1.0,
                max(0.0, min(1.0, s2 * (1.0 - 0.10 * max(0.0, tone)))),
                max(0.10, min(1.0, v2 * (1.0 + 0.05 * tone))))
    else:
        shade = QColor.fromHsvF(
            (hue + tone * 0.010) % 1.0,
            max(0.0, min(1.0, sat * (1.0 + 0.08 * abs(tone)))),
            max(0.08, min(1.0, value * (1.0 + 0.07 * tone))))
        if tone > 0.0:
            shade = _mix_colors(shade, companion, tone * 0.20)
    shade.setAlphaF(max(0.0, min(1.0, alpha * 1.10)))
    return shade


def _foliage_lobe_shape_transform(shape, seed, idx, rx, ry, angle):
    """Adjusted (rx, ry, angle) for flames or multi-dir teardrops."""
    if shape == "flames":
        sway = _noise(seed, idx, 71) * 0.45
        return max(0.6, rx * 1.50), max(0.5, ry * 0.56), -math.pi * 0.5 + sway
    if shape == "teardrops":
        dir_ang = _noise(seed, idx, 97) * math.pi
        return max(0.6, rx * 1.28), max(0.5, ry * 0.66), dir_ang
    return max(0.5, rx), max(0.5, ry), angle


def _unit_foliage_path(shape):
    """Unit QPainterPath in [-1..1] pointing along +X."""
    path = QPainterPath()
    if shape == "flames":
        path.moveTo(-0.85, 0.0)
        path.cubicTo(-0.65, -0.95, 0.15, -0.55, 1.05, 0.0)
        path.cubicTo(0.20, 0.42, -0.55, 0.98, -0.85, 0.0)
        path.closeSubpath()
        return path
    if shape == "teardrops":
        path.moveTo(1.0, 0.0)
        path.cubicTo(0.45, -0.35, -0.25, -0.95, -0.78, -0.55)
        path.cubicTo(-1.08, -0.25, -1.08, 0.25, -0.78, 0.55)
        path.cubicTo(-0.25, 0.95, 0.45, 0.35, 1.0, 0.0)
        path.closeSubpath()
        return path
    return None


def _svg_foliage_shape_d(shape):
    """Unit SVG path data matching _unit_foliage_path."""
    if shape == "flames":
        return ("M -0.85,0 C -0.65,-0.95 0.15,-0.55 1.05,0 "
                "C 0.20,0.42 -0.55,0.98 -0.85,0 Z")
    if shape == "teardrops":
        return ("M 1,0 C 0.45,-0.35 -0.25,-0.95 -0.78,-0.55 "
                "C -1.08,-0.25 -1.08,0.25 -0.78,0.55 "
                "C -0.25,0.95 0.45,0.35 1,0 Z")
    return ""


def _dist_to_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    span = dx * dx + dy * dy
    if span <= 1e-9:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / span))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _compound_gap_open(seed, dist, side, width, gaps):
    """Smooth negative-space opening mask ("frestas") without hard cutouts.

    Returns a visibility multiplier in [0.0, 1.0]: 1.0 means keep full mass,
    0.0 means leave an airy opening so the background breathes through.
    """
    if gaps <= 0.005:
        return 1.0
    scale = max(12.0, width * (1.25 - 0.35 * gaps))
    u = dist / scale
    v = side * 1.45
    iu = int(math.floor(u))
    fu = u - iu
    su = fu * fu * (3.0 - 2.0 * fu)
    iv = int(math.floor(v))
    fv = v - iv
    sv = fv * fv * (3.0 - 2.0 * fv)
    n00 = _noise(seed, iu, iv + 41)
    n10 = _noise(seed, iu + 1, iv + 41)
    n01 = _noise(seed, iu, iv + 42)
    n11 = _noise(seed, iu + 1, iv + 42)
    nx0 = n00 + (n10 - n00) * su
    nx1 = n01 + (n11 - n01) * su
    field = (nx0 + (nx1 - nx0) * sv) * 0.5 + 0.5
    edge_bias = 0.08 * min(1.0, abs(side))
    threshold = 0.14 + 0.54 * gaps - edge_bias
    softness = 0.14
    if field <= threshold - softness:
        return 0.0
    if field >= threshold + softness:
        return 1.0
    t = (field - (threshold - softness)) / (2.0 * softness)
    return t * t * (3.0 - 2.0 * t)


def _compound_shape_path(concave=False, bend=0.52):
    """Normalized organic silhouette centered at origin in [-1..1].

    concave=False: smooth outward convex swell.
    concave=True: unmistakable inward-scooped crescent bay.
    """
    p = QPainterPath()
    b = max(0.22, min(0.82, float(bend)))
    if not concave:
        p.moveTo(-1.05, 0.10)
        p.cubicTo(-0.55, -(0.62 + b * 0.58), 0.55, -(0.62 + b * 0.58), 1.05, 0.10)
        p.cubicTo(0.55, 0.42 + b * 0.30, -0.55, 0.42 + b * 0.30, -1.05, 0.10)
    else:
        p.moveTo(-1.12, 0.36)
        p.cubicTo(-0.50, -(0.54 + b * 0.48), 0.50, -(0.54 + b * 0.48), 1.12, 0.36)
        p.cubicTo(0.38, -(0.22 + b * 0.12), -0.38, -(0.22 + b * 0.12), -1.12, 0.36)
    p.closeSubpath()
    return p


def _svg_compound_shape_d(concave=False, bend=0.52):
    """Exact SVG path matching _compound_shape_path."""
    b = max(0.22, min(0.82, float(bend)))
    if not concave:
        top = -(0.62 + b * 0.58)
        bot = 0.42 + b * 0.30
        return (f"M -1.05,0.10 C -0.55,{top:.3f} 0.55,{top:.3f} 1.05,0.10 "
                f"C 0.55,{bot:.3f} -0.55,{bot:.3f} -1.05,0.10 Z")
    top = -(0.54 + b * 0.48)
    bay = -(0.22 + b * 0.12)
    return (f"M -1.12,0.36 C -0.50,{top:.3f} 0.50,{top:.3f} 1.12,0.36 "
            f"C 0.38,{bay:.3f} -0.38,{bay:.3f} -1.12,0.36 Z")


def _build_compound_ribbons(runs, stroke, width):
    """Build continuous ribbon polygons (Mineral) and smooth radial samples (Compounds).

    Returns list of (points_list, alpha_scale, tone, depth, samples)
    where samples is [(cx, cy, rx, ry, angle)] matching the exact convex/concave envelope.
    """
    import random
    _fl = stroke.get("fluid")
    fkey = _fl if _fl in ("mineral", "fire") else "foliage"
    preset = FLUIDS[fkey]
    bg = _clean_background_clouds(
        stroke.get("background_clouds") or stroke.get("dust_clouds"),
        fkey) or _background_defaults(fkey)
    masses = _clean_foliage_masses(stroke.get("foliage_masses")) or dict(FOLIAGE_MASS_DEFAULTS)
    spread = _fx01(bg.get("spread"), preset["background"]["spread"])
    variation = _fx01(bg.get("tone_variation"), preset["background"]["tone_variation"])
    gaps = _fx01(masses.get("gaps"), FOLIAGE_MASS_DEFAULTS["gaps"])
    jitter_val = _fx01(stroke.get("jt"), preset["jitter"])
    seed = _hash_text(stroke.get("id", "draft"))
    rng = random.Random((seed ^ 0x51B0B7) & 0x7FFFFFFF)
    width = max(4.0, float(width))
    half_base = width * (0.28 + 0.32 * spread)
    ribbons = []
    phase = (_noise(seed, 3, 19) * 0.5 + 0.5) * TAU
    # Cycle length for one full convex -> concave wave
    cycle = max(24.0, width * 2.15)

    for run in runs:
        segments, total, closed = _stroke_segments(run)
        if total < 2.0 or not segments:
            continue
        step = max(2.2, width * 0.12)
        n_steps = max(14, min(420, int(total / step) + 1))
        for layer_idx in range(3):
            l_phase = phase + layer_idx * 0.52
            l_freq = (TAU / cycle) * (1.0 + layer_idx * 0.10)
            l_scale = 1.0 - layer_idx * 0.14
            l_alpha = (0.40, 0.30, 0.22)[layer_idx]
            l_tone = (layer_idx - 1) * 0.32 * variation
            top_pts = []
            bot_pts = []
            samples = []
            for s in range(n_steps + 1):
                dist = (s / float(n_steps)) * total
                (px, py), (tx, ty) = _sample_run(segments, total, dist)
                nx, ny = -ty, tx
                end_fade = (1.0 if closed else
                            (max(0.10, min(1.0, min(dist, total - dist) / max(1.0, width * 0.8)))
                             if fkey == "fire" else
                             max(0.84, min(1.0, min(dist, total - dist) / max(1.0, width * 0.24)))
                             if fkey == "foliage" else
                             max(0.56, min(1.0, min(dist, total - dist) / max(1.0, width * 0.42)))))
                open_k = _compound_gap_open(seed, dist, 0.0, width, gaps)
                if open_k <= 0.04 and len(top_pts) >= 3:
                    poly = top_pts + list(reversed(bot_pts))
                    ribbons.append((poly, l_alpha, l_tone, 0.10 + layer_idx * 0.14, samples))
                    top_pts, bot_pts, samples = [], [], []
                    continue
                if open_k <= 0.04:
                    continue
                # Explicit alternating convex (+) and concave (-) silhouette oscillation
                w_top = math.sin(dist * l_freq + l_phase)
                w_bot = math.sin(dist * l_freq + l_phase + math.pi * 0.88)
                n_jit = _noise(seed, s, 71 + layer_idx * 13) * 0.14 * jitter_val
                if fkey == "foliage":
                    r_top = half_base * l_scale * end_fade * open_k * max(0.28, 0.78 + 0.22 * w_top + n_jit * 0.65)
                    r_bot = half_base * l_scale * end_fade * open_k * max(0.28, 0.78 + 0.22 * w_bot - n_jit * 0.65)
                    spine_shift = math.sin(dist * l_freq * 0.5 + l_phase) * half_base * 0.06
                else:
                    r_top = half_base * l_scale * end_fade * open_k * max(0.16, 0.66 + 0.44 * w_top + n_jit)
                    r_bot = half_base * l_scale * end_fade * open_k * max(0.16, 0.66 + 0.44 * w_bot - n_jit)
                    # Gentle spine undulation so the whole mass flows organically
                    spine_shift = math.sin(dist * l_freq * 0.5 + l_phase) * half_base * 0.12
                tx_p = px + nx * (r_top + spine_shift)
                ty_p = py + ny * (r_top + spine_shift)
                bx_p = px - nx * (r_bot - spine_shift)
                by_p = py - ny * (r_bot - spine_shift)
                top_pts.append((tx_p, ty_p))
                bot_pts.append((bx_p, by_p))
                # Soft radial stamp centered inside the sculpted convex/concave envelope
                cx_s = (tx_p + bx_p) * 0.5
                cy_s = (ty_p + by_p) * 0.5
                ry_s = max(2.4, (r_top + r_bot) * 0.62)
                if fkey == "foliage":
                    # Cap aspect ratio relative to ry_s so pinched gap rims stay soft & round
                    # (never collapsing into thin crisscrossing X-shaped needles)
                    if open_k < 0.22:
                        continue
                    jn = _noise(seed, s, 83 + layer_idx * 17) * ry_s * 0.22
                    cx_s += nx * jn
                    cy_s += ny * jn
                    rx_s = min(ry_s * 1.38, max(ry_s * 0.96, step * 2.15))
                    ang_s = math.atan2(ty, tx) + _noise(seed, s, 109 + layer_idx * 19) * 0.75
                else:
                    rx_s = max(ry_s * 1.35, step * 3.4)
                    ang_s = math.atan2(ty, tx)
                samples.append((cx_s, cy_s, rx_s, ry_s, ang_s))
            if len(top_pts) >= 3:
                poly = top_pts + list(reversed(bot_pts))
                ribbons.append((poly, l_alpha, l_tone, 0.10 + layer_idx * 0.14, samples))
    return ribbons


def _compound_masses_geometry(runs, stroke, width, zoom=1.0):
    """Smooth alternating convex/concave ribbon masses with wispy tone-matched dissolving edges.

    Zero dark contrasting specks ("grumos"): all edge crumbling stays in the same
    soft luminous tonal band as the parent mass.
    """
    import random
    _fl = stroke.get("fluid")
    fkey = _fl if _fl in ("mineral", "fire") else "foliage"
    preset = FLUIDS[fkey]
    bg = _clean_background_clouds(
        stroke.get("background_clouds") or stroke.get("dust_clouds"),
        fkey) or _background_defaults(fkey)
    masses = _clean_foliage_masses(stroke.get("foliage_masses")) or dict(FOLIAGE_MASS_DEFAULTS)
    base_alpha = max(0.05, min(1.0, float(stroke.get("a", preset["alpha"]))))
    density = _fx01(bg.get("density"), preset["background"]["density"])
    cloud_size = _fx01(bg.get("cloud_size"), preset["background"]["cloud_size"])
    spread = _fx01(bg.get("spread"), preset["background"]["spread"])
    variation = _fx01(bg.get("tone_variation"), preset["background"]["tone_variation"])
    top_light = _fx01(masses.get("top_light"), FOLIAGE_MASS_DEFAULTS["top_light"])
    gaps = _fx01(masses.get("gaps"), FOLIAGE_MASS_DEFAULTS["gaps"])
    jitter_val = _fx01(stroke.get("jt"), preset["jitter"])
    seed = _hash_text(stroke.get("id", "draft"))
    rng = random.Random((seed ^ 0x9A71C1) & 0x7FFFFFFF)
    width = max(4.0, float(width))
    reach = width * (0.30 + 0.34 * spread)
    size_scale = 0.65 + 0.90 * cloud_size
    wave_phase = (_noise(seed, 3, 19) * 0.5 + 0.5) * TAU
    wave_freq = max(0.008, TAU / max(24.0, width * 2.15))

    ribbons = _build_compound_ribbons(runs, stroke, width)
    wisps = []

    for run in runs:
        segments, total, closed = _stroke_segments(run)
        if total < 2.0 or not segments:
            continue
        # Soft alternating convex/concave edge wisps (tone-matched, never dark specks)
        step = max(4.5, width * (0.44 - 0.16 * density))
        count = max(10, min(680, int(total / step) + 4))
        for i in range(count):
            dist = (i + rng.uniform(0.20, 0.80)) * (total / count)
            dist = max(0.0, min(total, dist))
            (px, py), (tx, ty) = _sample_run(segments, total, dist)
            nx, ny = -ty, tx
            side_sign = 1.0 if (i & 1) == 0 else -1.0
            w_val = math.sin(dist * wave_freq + wave_phase + (0.0 if side_sign > 0 else math.pi * 0.88))
            # Concave shapes sit inside troughs; convex wisps feather crests
            concave = (w_val < 0.0)
            side = side_sign * (0.42 + 0.28 * max(0.0, w_val) + rng.uniform(-0.08, 0.08) * jitter_val)
            side = max(-0.88, min(0.88, side))
            open_k = _compound_gap_open(seed, dist, side, width, gaps)
            if open_k <= 0.05:
                continue
            end_fade = (1.0 if closed else
                        max(0.22, min(1.0, min(dist, total - dist) / max(1.0, width * 0.85))))
            ox = px + nx * side * reach
            oy = py + ny * side * reach
            rx = max(3.2, width * rng.uniform(0.22, 0.42) * size_scale * (0.65 + 0.35 * open_k))
            ry = max(2.2, width * rng.uniform(0.11, 0.24) * size_scale * (0.65 + 0.35 * open_k))
            flip = math.pi if (concave and side_sign < 0.0) else 0.0
            ang = math.atan2(ty, tx) + w_val * 0.22 + flip + rng.uniform(-0.18, 0.18)
            tone = (w_val * 0.42 + rng.uniform(-0.35, 0.35)) * variation
            layer = "highlight" if (w_val > 0.25 and rng.random() < top_light) else "mid"
            alpha = base_alpha * rng.uniform(0.16, 0.32) * end_fade * open_k
            bend = rng.uniform(0.36, 0.72)
            depth = 0.44 + (_noise(seed, i, 41) * 0.5 + 0.5) * 0.46
            wisps.append((ox, oy, rx, ry, ang,
                          max(0.03, min(1.0, alpha)), tone, layer, depth, concave, bend))
    striations = []
    if False and fkey == "foliage":
        core_limit = reach * 0.40
        for run in runs:
            segments, total, closed = _stroke_segments(run)
            end_margin = 0.0 if closed else (width * 0.95)
            usable = total - 2.0 * end_margin
            if usable < max(12.0, width * 0.8) or not segments:
                continue
            nuc_step = max(180.0, width * 11.0)
            nuc_count = max(1, min(12, int(usable / nuc_step) + 1))
            for ni in range(nuc_count):
                dist = end_margin + (ni + rng.uniform(0.22, 0.78)) * (usable / nuc_count)
                dist = max(end_margin, min(total - end_margin, dist))
                gate = _noise(seed, ni, 127) * 0.5 + 0.5
                if gate < 0.62:
                    continue
                core_side = rng.uniform(-0.16, 0.16)
                open_k = _compound_gap_open(seed, dist, core_side, width, gaps)
                if open_k < 0.72:
                    continue
                n_strands = 1
                for si in range(n_strands):
                    s_len = min(usable * 0.45, width * rng.uniform(0.45, 0.90))
                    if s_len < 6.0:
                        continue
                    start_d = dist - s_len * rng.uniform(0.35, 0.65)
                    start_d = max(end_margin, min(total - end_margin - s_len, start_d))
                    s_phase = rng.uniform(0.0, TAU)
                    # Gentle single S-curve wave (never angular zigzag)
                    s_freq = rng.uniform(0.45, 0.85) * TAU / max(16.0, s_len)
                    s_amp = min(core_limit * 0.42, width * rng.uniform(0.05, 0.12))
                    s_base_side = max(-0.14, min(0.14, core_side + rng.uniform(-0.08, 0.08)))
                    base_thick = min(core_limit * 0.28, width * rng.uniform(0.032, 0.068))
                    n_pts = max(12, min(28, int(s_len / max(2.0, width * 0.08))))
                    for k in range(n_pts):
                        u = k / float(max(1, n_pts - 1))
                        d_k = start_d + u * s_len
                        if not closed and (d_k <= end_margin or d_k >= total - end_margin):
                            continue
                        (px, py), (tx, ty) = _sample_run(segments, total, d_k)
                        nx, ny = -ty, tx
                        wave_n = math.sin(u * s_len * s_freq + s_phase) * s_amp
                        side_off = s_base_side * reach + wave_n
                        if abs(side_off) >= core_limit:
                            continue
                        edge_guard = 1.0 - (abs(side_off) / core_limit) ** 2
                        end_guard = (1.0 if closed else
                                     max(0.0, min(1.0, (min(d_k, total - d_k) - end_margin) / max(1.0, width * 0.45))))
                        if end_guard <= 0.05:
                            continue
                        pt_open = _compound_gap_open(seed, d_k, side_off / max(1.0, reach), width, gaps)
                        if pt_open < 0.72:
                            continue
                        sx = px + nx * side_off
                        sy = py + ny * side_off
                        taper = math.sin(u * math.pi)
                        rx_st = max(2.8, (s_len / max(1, n_pts - 1)) * 2.15)
                        ry_st = max(1.4, base_thick * (0.45 + 0.75 * taper) * (0.60 + 0.40 * edge_guard))
                        slope = math.cos(u * s_len * s_freq + s_phase) * s_amp * s_freq
                        ang_st = math.atan2(ty, tx) + math.atan(slope * 0.65)
                        alpha_st = base_alpha * 0.16 * (0.40 + 0.60 * taper) * edge_guard * end_guard
                        if alpha_st > 0.02:
                            striations.append((sx, sy, rx_st, ry_st, ang_st,
                                               max(0.02, min(0.32, alpha_st))))
    return {"ribbons": ribbons, "wisps": wisps, "striations": striations}


def _paint_foliage_masses(painter, runs, stroke, width, zoom=1.0):
    """Compounds: fluid particles. Clouds: island tufts."""
    fl = stroke.get("fluid")
    mode = "clouds" if fl == "clouds" else (fl if fl in ("mineral", "fire") else "foliage")
    painter.setPen(Qt.NoPen)
    if mode in ("foliage", "mineral", "fire"):
        # Mineral keeps the crisp sculpted convex/concave ribbons;
        # Compounds (foliage) and Fire use the continuous soft radial wash.
        is_mineral = (mode == "mineral")
        is_fire = (mode == "fire")
        bg_stroke = dict(stroke)
        base_a = max(0.05, min(1.0, float(stroke.get("a", 0.82))))
        bg_stroke["a"] = base_a
        geo = _compound_masses_geometry(runs, stroke, width, zoom)
        painter.setPen(Qt.NoPen)
        striations = geo.get("striations", ()) if (not is_mineral and not is_fire) else ()
        for poly, l_alpha, tone, _d, samples in geo["ribbons"]:
            if len(poly) < 3:
                continue
            if is_fire:
                # Fire: ~90% luminous yellow (c2) body with ~10% visible brownish-orange (c) depth
                c_br = QColor(stroke.get("c", FLUIDS["fire"]["color"]))
                c_yl = QColor(stroke.get("c2", FLUIDS["fire"]["color2"]))
                shade = _mix_colors(c_yl, c_br, 0.06)
            elif not is_mineral:
                # Compounds: fire-style contrast in greens (bright body + deep-green accents)
                c_dk = QColor(stroke.get("c", FLUIDS["foliage"]["color"]))
                c_lt = QColor(stroke.get("c2", FLUIDS["foliage"]["color2"]))
                shade = _mix_colors(c_lt, c_dk, 0.14)
            else:
                c_raw = _analogous_cloud_color(bg_stroke, tone, base_a)
                c_tone = _foliage_lobe_color(bg_stroke, tone, base_a, "mid")
                shade = _mix_colors(c_raw, c_tone, 0.65)
            if is_mineral:
                rpath = QPainterPath()
                rpath.moveTo(poly[0][0], poly[0][1])
                for px, py in poly[1:]:
                    rpath.lineTo(px, py)
                rpath.closeSubpath()
                shade.setAlphaF(max(0.04, min(1.0, base_a * l_alpha * 1.18)))
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(shade))
                painter.drawPath(rpath)
            else:
                s_shade = QColor(shade)
                s_shade.setAlphaF(max(0.04 if is_fire else 0.03, min(1.0, base_a * l_alpha * (0.94 if is_fire else 0.72))))
                mid_c = QColor(s_shade)
                mid_c.setAlphaF(s_shade.alphaF() * (0.44 if (not is_fire and not is_mineral) else 0.52))
                rim_c = QColor(s_shade)
                rim_c.setAlphaF(0.0)
                grad = QRadialGradient(QPointF(0.0, 0.0), 1.0)
                grad.setColorAt(0.0, s_shade)
                grad.setColorAt(0.42 if (not is_fire and not is_mineral) else 0.50, mid_c)
                grad.setColorAt(1.0, rim_c)
                brush = QBrush(grad)
                painter.setPen(Qt.NoPen)
                painter.setBrush(brush)
                n_smp = max(1, len(samples))
                for s_i, (cx_s, cy_s, rx_s, ry_s, ang_s) in enumerate(samples):
                    if is_fire and (s_i % 10 == 0 or s_i < max(1, int(n_smp * 0.08))):
                        # Distinct ~10% brownish-orange flame licks so the brown reads clearly
                        b_shade = _mix_colors(c_yl, c_br, 0.82 if s_i < max(1, int(n_smp * 0.08)) else 0.72)
                        b_shade.setAlphaF(max(0.05, min(1.0, base_a * l_alpha * 0.78)))
                        b_mid = QColor(b_shade)
                        b_mid.setAlphaF(b_shade.alphaF() * 0.45)
                        b_rim = QColor(b_shade)
                        b_rim.setAlphaF(0.0)
                        b_grad = QRadialGradient(QPointF(0.0, 0.0), 1.0)
                        b_grad.setColorAt(0.0, b_shade)
                        b_grad.setColorAt(0.50, b_mid)
                        b_grad.setColorAt(1.0, b_rim)
                        painter.setBrush(QBrush(b_grad))
                    elif (not is_fire and not is_mineral) and (_noise(_hash_text(stroke.get("id", "draft")), s_i, 211) > 0.62 or s_i < max(1, int(n_smp * 0.06))):
                        # Distinct deep-green accents mirroring Fire's high contrast
                        b_shade = _mix_colors(c_lt, c_dk, 0.82 if s_i < max(1, int(n_smp * 0.09)) else 0.70)
                        b_shade.setAlphaF(max(0.05, min(1.0, base_a * l_alpha * 0.78)))
                        b_mid = QColor(b_shade)
                        b_mid.setAlphaF(b_shade.alphaF() * 0.45)
                        b_rim = QColor(b_shade)
                        b_rim.setAlphaF(0.0)
                        b_grad = QRadialGradient(QPointF(0.0, 0.0), 1.0)
                        b_grad.setColorAt(0.0, b_shade)
                        b_grad.setColorAt(0.50, b_mid)
                        b_grad.setColorAt(1.0, b_rim)
                        painter.setBrush(QBrush(b_grad))
                    else:
                        painter.setBrush(brush)
                    painter.save()
                    painter.translate(cx_s, cy_s)
                    painter.rotate(math.degrees(ang_s))
                    painter.scale(rx_s, ry_s)
                    painter.drawEllipse(QPointF(0.0, 0.0), 1.0, 1.0)
                    painter.restore()
        if not is_mineral:
            if striations:
                # Ultra-smooth dark-tone wave inside the core (zero sharp polygons or zigzags)
                dark_base = _foliage_lobe_color(stroke, -0.42, base_a, "shadow")
                painter.setPen(Qt.NoPen)
                for sx, sy, rx_st, ry_st, ang_st, alpha_st in striations:
                    c0 = QColor(dark_base)
                    c0.setAlphaF(max(0.03, min(0.45, alpha_st * 1.35)))
                    c1 = QColor(dark_base)
                    c1.setAlphaF(c0.alphaF() * 0.48)
                    c2 = QColor(dark_base)
                    c2.setAlphaF(0.0)
                    st_grad = QRadialGradient(QPointF(0.0, 0.0), 1.0)
                    st_grad.setColorAt(0.0, c0)
                    st_grad.setColorAt(0.50, c1)
                    st_grad.setColorAt(1.0, c2)
                    painter.save()
                    painter.translate(sx, sy)
                    painter.rotate(math.degrees(ang_st))
                    painter.scale(rx_st, ry_st)
                    painter.setBrush(QBrush(st_grad))
                    painter.drawEllipse(QPointF(0.0, 0.0), 1.0, 1.0)
                    painter.restore()
            painter.setBrush(Qt.NoBrush)
            return
        for x, y, rx, ry, angle, alpha, tone, layer, _d, concave, bend in geo["wisps"]:
            c_cloud = _analogous_cloud_color(bg_stroke, tone, alpha)
            c_lobe = _foliage_lobe_color(stroke, tone, alpha, layer)
            # Tightly tone-matched to parent wash so wisps crumble without dark specks
            shade = _mix_colors(c_cloud, c_lobe, 0.28)
            shade.setAlphaF(max(0.03, min(1.0, alpha * 0.92)))
            gradient = QRadialGradient(QPointF(0.0, 0.0), 1.08)
            gradient.setColorAt(0.0, shade)
            mid = QColor(shade)
            mid.setAlphaF(shade.alphaF() * 0.58)
            gradient.setColorAt(0.55, mid)
            rim = QColor(shade)
            rim.setAlphaF(0.0)
            gradient.setColorAt(1.0, rim)
            painter.save()
            painter.translate(x, y)
            painter.rotate(math.degrees(angle))
            painter.scale(max(0.5, rx), max(0.5, ry))
            painter.setBrush(QBrush(gradient))
            painter.drawPath(_compound_shape_path(concave, bend))
            painter.restore()
        painter.setBrush(Qt.NoBrush)
        return
    geo = _tuft_geometry(runs, stroke, width, zoom, mode)
    for x, y, rx, ry, angle, alpha, tone, layer, _island in geo["lobes"]:
        shade = _cloud_lobe_color(stroke, tone, alpha, layer)
        gradient = QRadialGradient(QPointF(0.0, 0.0), 1.0)
        gradient.setColorAt(0.0, shade)
        middle = QColor(shade)
        middle.setAlphaF(shade.alphaF() * 0.78)
        gradient.setColorAt(0.60, middle)
        rim = QColor(shade)
        rim.setAlphaF(0.0)
        gradient.setColorAt(1.0, rim)
        painter.save()
        painter.translate(x, y)
        painter.rotate(math.degrees(angle))
        painter.scale(max(0.5, rx), max(0.5, ry))
        painter.setBrush(QBrush(gradient))
        painter.drawEllipse(QPointF(0.0, 0.0), 1.0, 1.0)
        painter.restore()
    painter.setBrush(Qt.NoBrush)

def _paint_fluid_stroke(painter, pts, stroke, selected=False, holes_pts=None):
    if not pts:
        return
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    runs = _runs(pts)
    if not runs:
        return

    zoom = _zoom_factor(stroke, pts)
    if zoom != 1.0 or stroke.get("kind") == "face_fill":
        stroke = dict(stroke)
        stroke["w"] = float(stroke.get("w", 30)) * zoom
        if (stroke.get("kind") == "face_fill"
                and stroke.get("fluid") in BODY_FLUIDS
                and not _is_fluid_face(stroke)):
            # An older flat face keeps its previous contour
            # behaviour exactly; a fluid-brush face keeps the
            # mode jitter in interior and contour alike.
            stroke["jt"] = 0.0
    width = float(stroke.get("w", 30))
    contour_none = _contour_none(stroke)

    if _is_fluid_face(stroke):
        # Paint selected face: the interior is filled by the
        # active fluid brush, clipped to the face and its holes,
        # with the fill snapshot modulating the deposit. Fill
        # contour then governs the edge separately: None leaves
        # only the fluid interior, Fluid lays the mode brush
        # around the outline as well.
        _paint_face_fluid_interior(painter, runs, stroke, holes_pts,
                                   width, zoom)
        if contour_none:
            _paint_selection_highlight(painter, runs, width, selected)
            return
        if stroke.get("fluid") in ("foliage", "mineral", "fire", "clouds"):
            _paint_foliage_masses(painter, runs, stroke, width, zoom)
        elif stroke.get("fluid") in BACKGROUND_FLUIDS:
            _paint_background_clouds(painter, runs, stroke, width, zoom)
        else:
            _paint_body(painter, pts, stroke, holes_pts, zoom,
                        skip_fill=True)
        _paint_selection_highlight(painter, runs, width, selected)
        return

    if stroke.get("fluid") not in BACKGROUND_FLUIDS:
        # Fill, Gelatinous and Liquid remain as they were: the
        # previous soft-shell body, fill zone included.
        _paint_body(painter, pts, stroke, holes_pts, zoom)
        _paint_selection_highlight(painter, runs, width, selected)
        return

    # The fill zone still paints first: a face fill contour
    # becomes background clouds around the zone in Smoke, Clouds,
    # Dust and Foliage, and contour None leaves only the zone.
    if stroke.get("fill"):
        _paint_fill_zone(painter, runs, stroke, holes_pts, zoom)
        if contour_none:
            _paint_selection_highlight(painter, runs, width, selected)
            return

    # Smoke, Clouds, Dust and Foliage are based on the Dust
    # background game. There is no hard body under their clouds.
    # Foliage builds its own filled island and partial tufts
    # from that game instead of laying a generic wash.
    if stroke.get("fluid") in ("foliage", "mineral", "fire", "clouds"):
        _paint_foliage_masses(painter, runs, stroke, width, zoom)
    else:
        _paint_background_clouds(painter, runs, stroke, width, zoom)

    _paint_selection_highlight(painter, runs, width, selected)


def _paint_selection_highlight(painter, runs, width, selected):
    if not selected:
        return
    highlight = QColor("#3b82f6")
    highlight.setAlphaF(0.7)
    pen = QPen(highlight, max(2.0, width * 0.15 + 1.5))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    for run in runs:
        if len(run) >= 2:
            poly = QPolygonF([QPointF(p[0], p[1]) for p in run])
            painter.drawPolyline(poly)


def _paint_all(painter, viewport, app):
    scene = getattr(viewport, "scene", None)
    selected_ids = _SELECTION.get("ids", set()) if _SELECTION.get("scene") == id(scene) else set()
    strokes = all_strokes(app, viewport.scene)
    for st in strokes:
        pts = _project(viewport, st["p"])
        holes = [_project(viewport, loop) for loop in (st.get("holes") or [])]
        _paint_fluid_stroke(painter, pts, st,
                            selected=(st["id"] in selected_ids),
                            holes_pts=holes)


def _inside_box(x, y, left, top, right, bottom):
    return left <= x <= right and top <= y <= bottom


def _segment_meets_box(x0, y0, x1, y1, left, top, right, bottom):
    dx, dy = x1 - x0, y1 - y0
    low, high = 0.0, 1.0
    for span, slack in ((-dx, x0 - left), (dx, right - x0),
                        (-dy, y0 - top), (dy, bottom - y0)):
        if abs(span) < 1e-12:
            if slack < 0.0:
                return False
            continue
        edge = slack / span
        if span < 0.0:
            if edge > high:
                return False
            if edge > low:
                low = edge
        else:
            if edge < low:
                return False
            if edge < high:
                high = edge
    return low <= high


def _pick(viewport, strokes, sx, sy):
    best, best_d = None, 15.0
    for st in strokes:
        if not st.get("visible", True):
            continue
        pts = _project(viewport, st["p"])
        for (x0, y0, f0), (x1, y1, f1) in zip(pts, pts[1:]):
            if not (f0 and f1):
                continue
            dx, dy = x1 - x0, y1 - y0
            span = dx * dx + dy * dy
            if span <= 1e-9:
                d = math.hypot(sx - x0, sy - y0)
            else:
                t = ((sx - x0) * dx + (sy - y0) * dy) / span
                t = max(0.0, min(1.0, t))
                d = math.hypot(sx - (x0 + t * dx), sy - (y0 + t * dy))
            reach = max(10.0, float(st.get("w", 30)) * 0.5
                        * _zoom_factor(st, pts))
            if d <= reach and d < best_d:
                best, best_d = st["id"], d
        if st.get("fill") and len(pts) >= 3:
            # A filled zone is picked by its interior too, holes
            # excluded, not only by its edge.
            holes = [_project(viewport, loop)
                     for loop in (st.get("holes") or [])]
            if _point_in_fill(sx, sy, pts, holes) and 0.0 < best_d:
                best, best_d = st["id"], 0.0
    return best


def _point_in_polygon(sx, sy, pts):
    inside = False
    front = [(x, y) for x, y, f in pts if f]
    for (x0, y0), (x1, y1) in zip(front, front[1:] + front[:1]):
        if (y0 > sy) != (y1 > sy):
            x = x0 + (sy - y0) * (x1 - x0) / (y1 - y0)
            if sx < x:
                inside = not inside
    return inside


def _point_in_fill(sx, sy, pts, holes_pts=None):
    if not _point_in_polygon(sx, sy, pts):
        return False
    return not any(_point_in_polygon(sx, sy, loop)
                   for loop in (holes_pts or []))


def _view_normal(viewport):
    camera = getattr(viewport, "camera", None)
    if camera is None:
        return QVector3D(0, 0, 1)
    try:
        return QVector3D(camera.forward())
    except Exception:
        pass
    try:
        cp = math.cos(camera.pitch)
        return QVector3D(-cp * math.cos(camera.yaw),
                         -cp * math.sin(camera.yaw),
                         -math.sin(camera.pitch))
    except Exception:
        return QVector3D(0, 0, 1)


def _partial_erase_stroke(stroke, viewport, erase_path, radius=None):
    if radius is None:
        radius = float(_ERASER_MODE.get("radius", 24.0))
    pieces = []
    changed = False
    contour = stroke["p"]
    projected = _project(viewport, contour)

    fragments = []
    current = []
    for i in range(len(contour) - 1):
        p0, p1 = projected[i], projected[i + 1]
        if not (p0[2] and p1[2]):
            if current:
                fragments.append(current)
                current = []
            current.append(contour[i])
            continue

        mid_x = (p0[0] + p1[0]) / 2
        mid_y = (p0[1] + p1[1]) / 2
        in_erase = False
        for ex, ey in erase_path:
            if (math.hypot(mid_x - ex, mid_y - ey) <= radius
                    or math.hypot(p0[0] - ex, p0[1] - ey) <= radius
                    or math.hypot(p1[0] - ex, p1[1] - ey) <= radius):
                in_erase = True
                break

        if in_erase:
            changed = True
            if current:
                fragments.append(current)
                current = []
        else:
            if not current or current[-1] != contour[i]:
                current.append(contour[i])
            current.append(contour[i + 1])

    if current:
        fragments.append(current)

    if not changed:
        return [], False

    for frag in fragments:
        if len(frag) < 2:
            continue
        replacement = dict(stroke)
        replacement["id"] = uuid.uuid4().hex[:12]
        replacement["p"] = list(frag)
        replacement["kind"] = ("fill_fragment"
                               if stroke.get("kind") == "face_fill" else "")
        replacement["holes"] = []
        pieces.append(replacement)

    return pieces, True


FluidBrushTool = None
FluidSelectTool = None
FluidMoveTool = None
FluidEraserTool = None

if Tool is not None:

    class _FluidBrushTool(Tool):
        name = "Fluid Brush"
        description = "Paint fluid-like strokes."
        uses_snap = False
        qt_cursor = Qt.CursorShape.CrossCursor

        def __init__(self):
            self._points = []
            self._plane = None
            self._normal = None
            self._last_px = None
            self._pending = None
            self._stroke_id = None
            self._entering = False

        def on_activate(self, viewport):
            if getattr(viewport, "active_tool", None) is self:
                return
            if getattr(self, "_entering", False):
                return
            self._entering = True
            try:
                viewport.set_active_tool(self)
            finally:
                self._entering = False

        def on_deactivate(self, viewport):
            self._forget()
            viewport.update()

        def on_cancel(self, viewport):
            self._forget()
            viewport.update()

        def drag_plane(self, viewport):
            if self._points and self._plane is not None and self._normal is not None:
                return (self._plane, self._normal)
            return None

        def on_click(self, ctx):
            if not self._points:
                self._stroke_id = uuid.uuid4().hex[:12]
                self._plane = QVector3D(ctx.world)
                self._normal = _view_normal(ctx.viewport)
            self._add(ctx)
            ctx.viewport.update()

        def on_hover(self, ctx):
            if not self._points:
                return
            self._add(ctx)
            ctx.viewport.update()

        def on_release(self, viewport):
            points = list(self._points)
            if self._pending is not None and len(points) < 4000:
                if not points or (points[-1] - self._pending).lengthSquared() >= 1e-8:
                    points.append(self._pending)
            self._points = []
            sid, self._stroke_id = self._stroke_id, None
            normal, self._normal = self._normal, None
            self._plane = None
            self._last_px = None
            self._pending = None

            if len(points) < 2 or _APP is None:
                viewport.update()
                return

            try:
                stroke = _new_stroke(
                    [(float(p.x()), float(p.y()), float(p.z()))
                     for p in points])
                stroke["id"] = sid or stroke["id"]
                stroke["normal"] = (
                    (float(normal.x()), float(normal.y()),
                     float(normal.z()))
                    if normal and normal.length() > 1e-9 else None)
                stroke["ref"] = _reference_scale(viewport, stroke["p"])
                doc = document(_APP, viewport.scene)
                doc["strokes"].append(stroke)
                _store(_APP, doc)
            except Exception as exc:
                dlog(f"release error: {exc}")
                traceback.print_exc()

            viewport.update()

        def draw_preview(self, viewport, painter):
            points = list(self._points)
            if self._pending is not None and len(points) < 4000:
                if not points or (points[-1] - self._pending).lengthSquared() >= 1e-8:
                    points.append(self._pending)
            if len(points) < 2:
                return
            stroke = _new_stroke([(p.x(), p.y(), p.z()) for p in points])
            stroke["id"] = self._stroke_id or "draft"
            stroke["ref"] = _reference_scale(viewport, stroke["p"])
            pts = _project(viewport, stroke["p"])
            _paint_fluid_stroke(painter, pts, stroke)

        def _add(self, ctx):
            sx, sy = ctx.screen.x(), ctx.screen.y()
            point = QVector3D(ctx.world)
            if self._points and (self._points[-1] - point).lengthSquared() < 1e-8:
                self._pending = None
                return
            if self._last_px is not None:
                if abs(sx - self._last_px[0]) + abs(sy - self._last_px[1]) < 2.5:
                    self._pending = point
                    return
            if len(self._points) >= 4000:
                return
            self._last_px = (sx, sy)
            self._pending = None
            self._points.append(point)

        def _forget(self):
            self._points = []
            self._plane = None
            self._normal = None
            self._last_px = None
            self._pending = None
            self._stroke_id = None

    FluidBrushTool = _FluidBrushTool

    class _FluidSelectTool(Tool):
        name = "Fluid Select"
        description = "Select fluid strokes."
        uses_snap = False
        qt_cursor = Qt.CursorShape.ArrowCursor

        def __init__(self):
            self._band_from = None
            self._band_to = None
            self._entering = False

        def on_activate(self, viewport):
            if getattr(viewport, "active_tool", None) is self:
                return
            if getattr(self, "_entering", False):
                return
            self._entering = True
            try:
                viewport.set_active_tool(self)
            finally:
                self._entering = False

        def on_deactivate(self, viewport):
            viewport.update()

        def on_cancel(self, viewport):
            self._band_from = None
            self._band_to = None
            viewport.update()

        def on_click(self, ctx):
            strokes = all_strokes(_APP, ctx.viewport.scene) if _APP else []
            found = _pick(ctx.viewport, strokes, ctx.screen.x(), ctx.screen.y())
            scene = ctx.viewport.scene
            if found is not None:
                _SELECTION["ids"] = {found}
                _SELECTION["scene"] = id(scene)
            else:
                self._band_from = (ctx.screen.x(), ctx.screen.y())
                self._band_to = self._band_from
                _SELECTION["ids"] = set()
                _SELECTION["scene"] = id(scene)
            ctx.viewport.update()

        def on_hover(self, ctx):
            if self._band_from is not None:
                self._band_to = (ctx.screen.x(), ctx.screen.y())
                ctx.viewport.update()

        def on_release(self, viewport):
            if self._band_from is not None:
                self._close_band(viewport)
            viewport.update()

        def draw_preview(self, viewport, painter):
            if self._band_from is not None:
                x0, y0 = self._band_from
                x1, y1 = self._band_to or self._band_from
                left, right = min(x0, x1), max(x0, x1)
                top, bottom = min(y0, y1), max(y0, y1)
                painter.setPen(QPen(QColor("#3b82f6"), 1.0, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.NoBrush)
                painter.drawRect(QRectF(left, top, right - left, bottom - top))

        def _close_band(self, viewport):
            x0, y0 = self._band_from
            x1, y1 = self._band_to or self._band_from
            left, right = min(x0, x1), max(x0, x1)
            top, bottom = min(y0, y1), max(y0, y1)
            self._band_from = None
            self._band_to = None
            if right - left < 2 and bottom - top < 2:
                return
            if _APP is None:
                return
            strokes = all_strokes(_APP, viewport.scene)
            picked = set()
            for st in strokes:
                pts = _project(viewport, st["p"])
                hit = False
                for (px0, py0, f0), (px1, py1, f1) in zip(pts, pts[1:]):
                    if f0 and f1 and _segment_meets_box(px0, py0, px1, py1, left, top, right, bottom):
                        hit = True
                        break
                if hit:
                    picked.add(st["id"])
            _SELECTION["ids"] = picked
            _SELECTION["scene"] = id(viewport.scene)
            viewport.update()

    FluidSelectTool = _FluidSelectTool

    class _FluidMoveTool(Tool):
        name = "Fluid Move"
        description = "Move selected fluid strokes."
        uses_snap = False
        qt_cursor = Qt.CursorShape.SizeAllCursor

        def __init__(self):
            self._ids = set()
            self._start = None
            self._last = None
            self._normal = None
            self._entering = False

        def on_activate(self, viewport):
            if getattr(viewport, "active_tool", None) is self:
                return
            if getattr(self, "_entering", False):
                return
            self._entering = True
            try:
                viewport.set_active_tool(self)
            finally:
                self._entering = False
            scene = viewport.scene
            if _SELECTION.get("scene") == id(scene):
                self._ids = set(_SELECTION["ids"])

        def on_deactivate(self, viewport):
            self._forget()
            viewport.update()

        def on_cancel(self, viewport):
            self._forget()
            viewport.update()

        def drag_plane(self, viewport):
            if self._start is not None and self._normal is not None:
                return (self._start, self._normal)
            return None

        def on_click(self, ctx):
            if _APP is None:
                return
            strokes = all_strokes(_APP, ctx.viewport.scene)
            found = _pick(ctx.viewport, strokes, ctx.screen.x(), ctx.screen.y())
            scene = ctx.viewport.scene
            if found is not None and found in (_SELECTION.get("ids") or set()):
                self._ids = set(_SELECTION["ids"])
            elif found is not None:
                self._ids = {found}
                _SELECTION["ids"] = {found}
                _SELECTION["scene"] = id(scene)
            else:
                self._ids = set()
            if self._ids:
                self._start = QVector3D(ctx.world)
                self._last = QVector3D(ctx.world)
                self._normal = _view_normal(ctx.viewport)
            ctx.viewport.update()

        def on_hover(self, ctx):
            if self._ids and self._start is not None:
                self._last = QVector3D(ctx.world)
                ctx.viewport.update()

        def on_release(self, viewport):
            if not self._ids or self._start is None or self._last is None:
                self._forget()
                viewport.update()
                return
            delta = self._last - self._start
            if delta.lengthSquared() < 1e-12:
                self._forget()
                viewport.update()
                return
            try:
                doc = document(_APP, viewport.scene)
                moved = 0
                for st in doc["strokes"]:
                    if st["id"] in self._ids:
                        _map_stroke_points(st, lambda x, y, z: (
                            x + delta.x(), y + delta.y(), z + delta.z()))
                        moved += 1
                if moved:
                    _store(_APP, doc)
            except Exception as exc:
                dlog(f"move error: {exc}")
            self._forget()
            viewport.update()

        def draw_preview(self, viewport, painter):
            if not self._ids or self._start is None or self._last is None:
                return
            delta = self._last - self._start
            if delta.lengthSquared() < 1e-12:
                return
            doc = document(_APP, viewport.scene) if _APP else None
            if not doc:
                return
            for st in doc["strokes"]:
                if st["id"] not in self._ids:
                    continue
                pts = [(x + delta.x(), y + delta.y(), z + delta.z()) for x, y, z in st["p"]]
                proj = _project(viewport, pts)
                holes = [_project(viewport, [
                    (x + delta.x(), y + delta.y(), z + delta.z())
                    for x, y, z in loop]) for loop in (st.get("holes") or [])]
                _paint_fluid_stroke(painter, proj, st, selected=True,
                                    holes_pts=holes)

        def _forget(self):
            self._ids = set()
            self._start = None
            self._last = None
            self._normal = None

    FluidMoveTool = _FluidMoveTool

    class _FluidEraserTool(Tool):
        name = "Fluid Eraser"
        description = "Erase fluid strokes."
        uses_snap = False
        qt_cursor = Qt.CursorShape.PointingHandCursor

        def __init__(self):
            self._doomed = set()
            self._stroke = False
            self._path = []
            self._entering = False

        def on_activate(self, viewport):
            if getattr(viewport, "active_tool", None) is self:
                return
            if getattr(self, "_entering", False):
                return
            self._entering = True
            try:
                viewport.set_active_tool(self)
            finally:
                self._entering = False

        def on_deactivate(self, viewport):
            self._forget()
            viewport.update()

        def on_cancel(self, viewport):
            self._forget()
            viewport.update()

        def drag_plane(self, viewport):
            try:
                normal = _view_normal(viewport)
                return (QVector3D(viewport.camera.target), normal)
            except Exception:
                return None

        def on_click(self, ctx):
            self._stroke = True
            self._path = [(ctx.screen.x(), ctx.screen.y())]
            self._mark(ctx)
            ctx.viewport.update()

        def on_hover(self, ctx):
            if not self._stroke:
                return
            point = (ctx.screen.x(), ctx.screen.y())
            if not self._path or math.hypot(point[0] - self._path[-1][0],
                                            point[1] - self._path[-1][1]) >= 1.5:
                self._path.append(point)
            self._mark(ctx)
            ctx.viewport.update()

        def on_release(self, viewport):
            doomed, self._doomed = self._doomed, set()
            erase_path, self._path = self._path, []
            partial = _ERASER_MODE["partial"]
            self._stroke = False
            if not doomed or _APP is None:
                viewport.update()
                return
            try:
                doc = document(_APP, viewport.scene)
                if partial:
                    revised = []
                    changed = 0
                    for st in doc["strokes"]:
                        if st["id"] not in doomed:
                            revised.append(st)
                            continue
                        pieces, cut = _partial_erase_stroke(st, viewport, erase_path)
                        if cut:
                            for piece in pieces:
                                revised.append(piece)
                            changed += 1
                        else:
                            revised.append(st)
                    if changed:
                        doc["strokes"] = revised
                        _store(_APP, doc)
                else:
                    before = len(doc["strokes"])
                    doc["strokes"] = [st for st in doc["strokes"]
                                      if st["id"] not in doomed]
                    if len(doc["strokes"]) != before:
                        _store(_APP, doc)
            except Exception as exc:
                dlog(f"erase error: {exc}")
            viewport.update()

        def draw_preview(self, viewport, painter):
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            if self._stroke and _ERASER_MODE["partial"] and self._path:
                painter.save()
                red = QColor("#d1433a")
                red.setAlphaF(0.25)
                er_r = max(4.0, float(_ERASER_MODE.get("radius", 24.0)))
                pen = QPen(red, er_r * 2.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if len(self._path) == 1:
                    painter.drawEllipse(QPointF(*self._path[0]), er_r, er_r)
                else:
                    painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in self._path]))
                painter.restore()
                return
            if not self._doomed or _APP is None:
                return
            for st in document(_APP, viewport.scene)["strokes"]:
                if st["id"] in self._doomed:
                    pts = _project(viewport, st["p"])
                    painter.setPen(QPen(QColor("#d1433a"), 2.0))
                    for run in _runs(pts):
                        if len(run) >= 2:
                            poly = QPolygonF([QPointF(p[0], p[1]) for p in run])
                            painter.drawPolyline(poly)

        def _mark(self, ctx):
            if _APP is None:
                return
            strokes = all_strokes(_APP, ctx.viewport.scene)
            sx, sy = ctx.screen.x(), ctx.screen.y()
            found = _pick(ctx.viewport, strokes, sx, sy)
            if found is not None:
                self._doomed.add(found)
            if _ERASER_MODE.get("partial"):
                er_r = max(4.0, float(_ERASER_MODE.get("radius", 24.0)))
                for st in strokes:
                    if st["id"] in self._doomed:
                        continue
                    pts = _project(ctx.viewport, st["p"])
                    for px, py, front in pts:
                        if front and math.hypot(px - sx, py - sy) <= er_r:
                            self._doomed.add(st["id"])
                            break

        def _forget(self):
            self._doomed = set()
            self._stroke = False
            self._path = []

    FluidEraserTool = _FluidEraserTool


def _overlay(app, viewport, painter):
    if not _SHOW["visible"]:
        return
    _paint_all(painter, viewport, app)
    tool = getattr(viewport, "active_tool", None)
    if FluidBrushTool is not None and isinstance(tool, FluidBrushTool):
        tool.draw_preview(viewport, painter)
    elif FluidSelectTool is not None and isinstance(tool, FluidSelectTool):
        tool.draw_preview(viewport, painter)
    elif FluidMoveTool is not None and isinstance(tool, FluidMoveTool):
        tool.draw_preview(viewport, painter)
    elif FluidEraserTool is not None and isinstance(tool, FluidEraserTool):
        tool.draw_preview(viewport, painter)


# ---------------------------------------------------------------------------
# GLB geometry helpers
# ---------------------------------------------------------------------------
def _glb_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])

def _glb_normalize(v):
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if length < 1e-12:
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)

def _glb_tangents(pts):
    out = []
    last = len(pts) - 1
    for i in range(len(pts)):
        a = pts[max(0, i - 1)]
        b = pts[min(last, i + 1)]
        out.append(_glb_normalize((b[0] - a[0], b[1] - a[1], b[2] - a[2])))
    return out

def _glb_sample_polyline(pts, step, limit=12000):
    if len(pts) < 2:
        return list(pts)
    step = max(1e-4, float(step))
    out = [tuple(pts[0])]
    carry = 0.0
    for a, b in zip(pts, pts[1:]):
        seg = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        length = math.sqrt(seg[0] ** 2 + seg[1] ** 2 + seg[2] ** 2)
        if length < 1e-9:
            continue
        travelled = 0.0
        while carry + (length - travelled) >= step and len(out) < limit:
            travelled += step - carry
            t = travelled / length
            out.append((a[0] + seg[0] * t, a[1] + seg[1] * t, a[2] + seg[2] * t))
            carry = 0.0
        carry += length - travelled
    if len(out) < limit:
        last = tuple(pts[-1])
        if out[-1] != last:
            out.append(last)
    return out

def _glb_sculpt(pts, radius, seed=0, sides=12):
    verts, normals, tris = [], [], []
    if len(pts) < 2:
        return verts, normals, tris
    step = max(0.008, float(radius) * 0.7)
    samples = _glb_sample_polyline(pts, step, limit=5000)
    if len(samples) < 2:
        samples = list(pts)
    tangents = _glb_tangents(samples)
    n = len(samples)
    phase = (int(seed) % 997) * 0.013
    rings = []
    for i, p in enumerate(samples):
        tangent = tangents[i]
        ref = (0.0, 0.0, 1.0) if abs(tangent[2]) < 0.9 else (0.0, 1.0, 0.0)
        u = _glb_normalize(_glb_cross(tangent, ref))
        v = _glb_normalize(_glb_cross(tangent, u))
        wobble = (1.0 + 0.16 * math.sin(i * 0.55 + phase)
                  + 0.10 * math.sin(i * 1.73 + phase * 2.1))
        end = min(i, n - 1 - i)
        taper = 0.45 + 0.55 * min(1.0, end / max(1.0, n * 0.12))
        r = float(radius) * max(0.28, wobble * taper)
        ring = []
        for k in range(sides):
            angle = TAU * k / sides
            rr = r * (1.0 + 0.06 * math.sin(angle * 3.0 + i * 0.35 + phase))
            dx = u[0] * math.cos(angle) + v[0] * math.sin(angle)
            dy = u[1] * math.cos(angle) + v[1] * math.sin(angle)
            dz = u[2] * math.cos(angle) + v[2] * math.sin(angle)
            ring.append(len(verts))
            verts.append((p[0] + dx * rr, p[1] + dy * rr, p[2] + dz * rr))
            normals.append(_glb_normalize((dx, dy, dz)))
        rings.append(ring)
    for r0, r1 in zip(rings, rings[1:]):
        for k in range(sides):
            a = r0[k]; b = r0[(k + 1) % sides]
            c = r1[(k + 1) % sides]; d = r1[k]
            tris.append((a, b, c)); tris.append((a, c, d))
    t0 = tangents[0]
    tip0 = (samples[0][0] - t0[0] * radius * 0.9,
            samples[0][1] - t0[1] * radius * 0.9,
            samples[0][2] - t0[2] * radius * 0.9)
    i0 = len(verts)
    verts.append(tip0)
    normals.append(_glb_normalize((-t0[0], -t0[1], -t0[2])))
    for k in range(sides):
        tris.append((i0, rings[0][(k + 1) % sides], rings[0][k]))
    t1 = tangents[-1]
    tip1 = (samples[-1][0] + t1[0] * radius * 0.9,
            samples[-1][1] + t1[1] * radius * 0.9,
            samples[-1][2] + t1[2] * radius * 0.9)
    i1 = len(verts)
    verts.append(tip1)
    normals.append(_glb_normalize(t1))
    for k in range(sides):
        tris.append((i1, rings[-1][k], rings[-1][(k + 1) % sides]))
    return verts, normals, tris

def _glb_stroke_half_width(st, viewport=None):
    pts = st.get("p", [])
    width_px = float(st.get("w", 30))
    if viewport is not None and len(pts) >= 2:
        try:
            proj = _project(viewport, pts)
            world_len = 0.0
            pixel_len = 0.0
            for a, b in zip(pts, pts[1:]):
                world_len += math.dist(a, b)
            for a, b in zip(proj, proj[1:]):
                pixel_len += math.hypot(b[0] - a[0], b[1] - a[1])
            if pixel_len > 1.0 and world_len > 1e-6:
                metres_per_pixel = world_len / pixel_len
                if st.get("ref"):
                    metres_per_pixel = 1.0 / float(st["ref"])
                return max(0.004, width_px * metres_per_pixel * 0.5)
        except Exception:
            pass
    depth = max(0.0, min(1.0, float(st.get("depth", 0.0))))
    return 0.01 + depth * 0.09

def _write_glb(path, strokes, mode="sculpt", viewport=None, opacity=1.0):
    import struct, json
    positions = []; colors = []; indices = []; normals = []

    def to_gltf(p):
        return (float(p[0]), float(p[2]), -float(p[1]))

    def to_gltf_normal(n):
        return _glb_normalize((n[0], n[2], -n[1]))

    for st in strokes:
        if _contour_none(st):
            # GLB export is the fixed sculpt only: a flat colour zone
            # with no contour has no tube to sculpt.
            continue
        pts = st.get("p", [])
        if not pts:
            continue
        if len(pts) == 1:
            pts = [pts[0], pts[0]]
        hex_color = str(st.get("c", "#b0b0b0"))
        try:
            cr = int(hex_color[1:3], 16) / 255.0
            cg = int(hex_color[3:5], 16) / 255.0
            cb = int(hex_color[5:7], 16) / 255.0
        except (ValueError, IndexError):
            cr = cg = cb = 0.7
        ca = max(0.05, min(1.0, float(st.get("a", 0.5)))) * float(opacity)
        ca = max(0.0, min(1.0, ca))
        depth = max(0.0, min(1.0, float(st.get("depth", 0.0))))
        stroke_normals = []

        half_width = _glb_stroke_half_width(st, viewport)
        radius_s = max(0.004, half_width * (0.85 + depth * 0.55))
        verts, stroke_normals, tris = _glb_sculpt(
            pts, radius_s, _hash_text(st.get("id", "")))

        if not verts:
            continue
        base = len(positions)
        for v in verts:
            positions.append(to_gltf(v))
            colors.append((cr, cg, cb, ca))
        if len(stroke_normals) == len(verts):
            for nv in stroke_normals:
                normals.append(to_gltf_normal(nv))
        else:
            normals.extend([(0.0, 1.0, 0.0)] * len(verts))
        for a, b, c in tris:
            indices.append((base + a, base + b, base + c))

    if not positions:
        return False

    pos_raw = struct.pack("<" + "fff" * len(positions),
                          *[v for p in positions for v in p])
    col_raw = struct.pack("<" + "ffff" * len(colors),
                          *[v for col in colors for v in col])
    normal_raw = struct.pack("<" + "fff" * len(normals),
                             *[v for n in normals for v in n])
    idx_raw = struct.pack("<" + "III" * len(indices),
                          *[v for tri in indices for v in tri])

    buffer_views = []; accessors = []; offset = 0
    buffer_views.append({"buffer": 0, "byteOffset": offset,
                         "byteLength": len(pos_raw), "target": 34962})
    accessors.append({"bufferView": 0, "componentType": 5126,
                      "count": len(positions), "type": "VEC3",
                      "min": [min(p[0] for p in positions), min(p[1] for p in positions), min(p[2] for p in positions)],
                      "max": [max(p[0] for p in positions), max(p[1] for p in positions), max(p[2] for p in positions)]})
    offset += len(pos_raw)

    buffer_views.append({"buffer": 0, "byteOffset": offset,
                         "byteLength": len(col_raw), "target": 34962})
    accessors.append({"bufferView": 1, "componentType": 5126,
                      "count": len(colors), "type": "VEC4"})
    offset += len(col_raw)

    buffer_views.append({"buffer": 0, "byteOffset": offset,
                         "byteLength": len(normal_raw), "target": 34962})
    accessors.append({"bufferView": 2, "componentType": 5126,
                      "count": len(normals), "type": "VEC3"})
    attributes = {"POSITION": 0, "COLOR_0": 1, "NORMAL": 2}
    offset += len(normal_raw)

    buffer_views.append({"buffer": 0, "byteOffset": offset,
                         "byteLength": len(idx_raw), "target": 34963})
    accessors.append({"bufferView": 3, "componentType": 5125,
                      "count": len(indices) * 3, "type": "SCALAR"})
    primitive = {"attributes": attributes, "mode": 4, "material": 0,
                 "indices": len(accessors) - 1}
    offset += len(idx_raw)

    buf = pos_raw + col_raw + normal_raw + idx_raw
    gltf = {
        "asset": {"version": "2.0", "generator": "Fluid Painting"},
        "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}], "meshes": [{"primitives": [primitive]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                      "metallicFactor": 0.0, "roughnessFactor": 0.85},
                      "doubleSided": True, "alphaMode": "BLEND"}],
        "accessors": accessors, "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(buf)}],
    }
    json_bytes = json.dumps(gltf).encode("utf-8")
    json_bytes += b" " * ((-len(json_bytes)) % 4)
    header = struct.pack("<III", 0x46546C67, 2,
                         12 + 8 + len(json_bytes) + 8 + len(buf))
    with open(path, "wb") as f:
        f.write(header)
        f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        f.write(struct.pack("<II", len(buf), 0x004E4942))
        f.write(buf)
    return True


def _to_xyz(pos):
    if pos is None:
        return None
    if isinstance(pos, (tuple, list)):
        if len(pos) >= 3:
            try:
                return (float(pos[0]), float(pos[1]), float(pos[2]))
            except (TypeError, ValueError):
                return None
        return None
    for attr in ("x", "y", "z"):
        if not hasattr(pos, attr):
            return None
    try:
        x = pos.x(); y = pos.y(); z = pos.z()
        if callable(x): x = x()
        if callable(y): y = y()
        if callable(z): z = z()
        return (float(x), float(y), float(z))
    except Exception:
        return None


def _collect_faces(scene, selection):
    faces = []
    items = []
    if selection is None:
        return faces
    if isinstance(selection, (set, list, tuple)):
        items = list(selection)
    elif isinstance(selection, dict):
        for key in ("ids", "items", "faces", "selected", "objects"):
            if key in selection and isinstance(selection[key], (list, tuple, set)):
                items = list(selection[key])
                break
        if not items:
            items = list(selection.values())
    else:
        try:
            items = list(selection)
        except TypeError:
            items = [selection]

    for item in items:
        if hasattr(item, "loop") and hasattr(item, "normal"):
            faces.append((item, None))
            continue
        if hasattr(item, "vertices") and hasattr(item, "normal"):
            faces.append((item, None))
            continue
        mesh = getattr(item, "mesh", None)
        if mesh is None and hasattr(item, "geometry"):
            mesh = getattr(item, "geometry", None)
        if mesh is not None:
            try:
                from core.group import iter_placements
                for pl, mx in iter_placements(item):
                    m = getattr(pl, "mesh", None) or mesh
                    if m is None:
                        continue
                    for f in (getattr(m, "faces", None) or getattr(m, "triangles", None) or ()):
                        faces.append((f, mx))
            except Exception:
                for f in (getattr(mesh, "faces", None) or ()):
                    faces.append((f, None))
            continue
        if hasattr(item, "faces"):
            try:
                for f in item.faces:
                    faces.append((f, None))
            except Exception:
                pass
            continue
        if isinstance(item, str):
            for attr in ("objects", "solids", "faces", "items"):
                coll = getattr(scene, attr, None)
                if isinstance(coll, (list, tuple, dict)):
                    seq = coll.values() if isinstance(coll, dict) else coll
                    for o in seq:
                        if getattr(o, "id", None) == item or getattr(o, "name", None) == item:
                            faces.append((o, None))
            continue
    return faces


def _face_loop(face):
    for attr in ("loop", "vertices", "verts", "points", "polygon", "outline"):
        val = getattr(face, attr, None)
        if val is None:
            continue
        try:
            lst = list(val)
        except TypeError:
            continue
        if not lst:
            continue
        pts = []
        for v in lst:
            pos = getattr(v, "position", None)
            if pos is None:
                pos = getattr(v, "pos", None)
            if pos is None:
                pos = v
            xyz = _to_xyz(pos)
            if xyz is not None:
                pts.append(xyz)
        if len(pts) >= 3:
            return pts
    pts_attr = getattr(face, "points", None)
    if pts_attr is not None:
        try:
            flat = list(pts_attr)
            if len(flat) >= 9 and len(flat) % 3 == 0:
                return [(float(flat[i]), float(flat[i+1]), float(flat[i+2]))
                        for i in range(0, len(flat), 3)]
        except Exception:
            pass
    return None


def _new_stroke(points, kind="", holes=None, fill=None):
    """A stroke born with the panel settings frozen into it,
    background-cloud and fill snapshots included, so later panel
    changes only touch new work."""
    filled = False if fill is None else bool(fill)
    background = _background_clouds_snapshot()
    return {
        "id": uuid.uuid4().hex[:12],
        "kind": kind,
        "holes": holes or [],
        "fluid": _CURRENT.get("fluid", "smoke"),
        "c": _CURRENT.get("color", "#b0b0b0"),
        "c2": _CURRENT.get("color2", "#ffffff"),
        "w": float(_CURRENT.get("size", 40)),
        "p": [(float(x), float(y), float(z)) for x, y, z in points],
        "soft": _CURRENT.get("soft", 0.9),
        "a": _CURRENT.get("alpha", 0.5),
        "jt": _CURRENT.get("jitter", 0.3),
        "pf": _CURRENT.get("profile", "soft"),
        "normal": None,
        "depth": float(_CURRENT.get("depth", 0.0)),
        "background_clouds": background,
        "dust_clouds": background,
        "foliage_masses": _foliage_masses_snapshot(),
        "cloud_masses": _cloud_masses_snapshot(),
        "fill": filled,
        "fill_style": _fill_snapshot() if filled else None,
        "ref": None,
    }


def _transform_points(points, mx):
    if mx is None:
        return list(points)
    out = []
    for (x, y, z) in points:
        try:
            v = mx.map(QVector3D(x, y, z))
            out.append((float(v.x()), float(v.y()), float(v.z())))
        except Exception:
            out.append((x, y, z))
    return out


def _face_holes(face, mx=None):
    """Hole loops of a face, in world coordinates, when it has any."""
    holes = []
    for attr in ("hole_loops", "holes"):
        val = getattr(face, attr, None)
        if not val:
            continue
        try:
            loops = list(val)
        except TypeError:
            continue
        for loop in loops:
            pts = []
            try:
                items = list(loop)
            except TypeError:
                continue
            for v in items:
                pos = getattr(v, "position", None)
                if pos is None:
                    pos = getattr(v, "pos", None)
                if pos is None:
                    pos = v
                xyz = _to_xyz(pos)
                if xyz is not None:
                    pts.append(xyz)
            if len(pts) >= 3:
                holes.append(_transform_points(pts, mx))
        if holes:
            break
    return holes


def _svg_path_d(runs, holes_pts=None):
    parts = []
    for run in runs:
        if len(run) >= 3:
            parts.append("M " + " L ".join(
                f"{p[0]:.2f},{p[1]:.2f}" for p in run) + " Z")
    for loop in (holes_pts or []):
        front = [p for p in loop if p[2]]
        if len(front) >= 3:
            parts.append("M " + " L ".join(
                f"{p[0]:.2f},{p[1]:.2f}" for p in front) + " Z")
    return " ".join(parts)


def _svg_pattern_primitives(style, bbox, tile, seed):
    """Pattern marks in unrotated space, mirroring the viewport painter."""
    pattern = str(style.get("fill_pattern") or "solid")
    shade = str(style.get("fill_color") or "#b0b0b0")
    alpha = max(0.0, min(1.0, _num(style.get("fill_alpha"), 1.0)))
    line_w = max(0.7, tile / 8.0)
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    radius = math.hypot(bbox[2] - bbox[0], bbox[3] - bbox[1]) / 2.0
    left, right = cx - radius, cx + radius
    top, bottom = cy - radius, cy + radius
    x0 = math.floor(left / tile) * tile
    y0 = math.floor(top / tile) * tile
    out = []
    stroke = (f'stroke="{shade}" stroke-opacity="{alpha:.3f}" '
              f'stroke-width="{line_w:.2f}" fill="none"')
    fill = f'fill="{shade}" fill-opacity="{alpha:.3f}" stroke="none"'

    def rows(step=tile):
        y = y0
        while y <= bottom + step:
            yield y
            y += step

    def cols(step=tile):
        x = x0
        while x <= right + step:
            yield x
            x += step

    if pattern in ("lines", "crossed"):
        for y in rows():
            out.append(f'<line x1="{left:.2f}" y1="{y:.2f}" '
                       f'x2="{right:.2f}" y2="{y:.2f}" {stroke}/>')
        if pattern == "crossed":
            for x in cols():
                out.append(f'<line x1="{x:.2f}" y1="{top:.2f}" '
                           f'x2="{x:.2f}" y2="{bottom:.2f}" {stroke}/>')
    elif pattern in ("dots", "stipple", "checker"):
        for j, y in enumerate(rows()):
            for i, x in enumerate(cols()):
                if pattern == "checker":
                    if (i + j) % 2 == 0:
                        out.append(
                            f'<rect x="{x:.2f}" y="{y:.2f}" '
                            f'width="{tile:.2f}" height="{tile:.2f}" {fill}/>')
                elif pattern == "dots":
                    offset = tile * 0.5 if j % 2 else 0.0
                    r = max(0.7, tile * 0.16)
                    out.append(
                        f'<ellipse cx="{x + tile * 0.5 + offset:.2f}" '
                        f'cy="{y + tile * 0.5:.2f}" rx="{r:.2f}" '
                        f'ry="{r:.2f}" {fill}/>')
                else:
                    for k in range(3):
                        if _noise(seed, i * 3 + k, j) < -0.15:
                            continue
                        dx = (_noise(seed, i, j * 3 + k) * 0.5 + 0.5) * tile
                        dy = (_noise(seed, j, i * 3 + k) * 0.5 + 0.5) * tile
                        r = max(0.5, tile * 0.09
                                * (0.6 + 0.4 * abs(_noise(seed, i + k, j))))
                        out.append(
                            f'<ellipse cx="{x + dx:.2f}" cy="{y + dy:.2f}" '
                            f'rx="{r:.2f}" ry="{r:.2f}" {fill}/>')
    elif pattern in ("waves", "zigzag"):
        for y in rows():
            d = f"M {left:.2f},{y + tile * 0.5:.2f}"
            x = left
            up = True
            while x < right:
                nxt = min(right, x + tile)
                if pattern == "waves":
                    d += (f" C {x + tile * 0.33:.2f},"
                          f"{y + (0.05 if up else 0.95) * tile:.2f} "
                          f"{x + tile * 0.67:.2f},"
                          f"{y + (0.05 if up else 0.95) * tile:.2f} "
                          f"{nxt:.2f},{y + tile * 0.5:.2f}")
                else:
                    d += (f" L {x + tile * 0.5:.2f},"
                          f"{y + (0.08 if up else 0.92) * tile:.2f} "
                          f"L {nxt:.2f},{y + tile * 0.5:.2f}")
                x = nxt
                up = not up
            out.append(f'<path d="{d}" {stroke}/>')
    elif pattern == "brick":
        for j, y in enumerate(rows(tile * 0.5)):
            out.append(f'<line x1="{left:.2f}" y1="{y:.2f}" '
                       f'x2="{right:.2f}" y2="{y:.2f}" {stroke}/>')
            offset = tile if j % 2 else 0.0
            x = x0 - tile + offset
            while x <= right + tile:
                out.append(f'<line x1="{x:.2f}" y1="{y:.2f}" '
                           f'x2="{x:.2f}" y2="{y + tile * 0.5:.2f}" {stroke}/>')
                x += tile * 2.0
    elif pattern == "scales":
        for j, y in enumerate(rows(tile * 0.5)):
            offset = tile * 0.5 if j % 2 else 0.0
            x = x0 - tile + offset
            while x <= right + tile:
                out.append(
                    f'<path d="M {x:.2f},{y:.2f} '
                    f'A {tile / 2.0:.2f},{tile / 2.0:.2f} 0 0 1 '
                    f'{x + tile:.2f},{y:.2f}" {stroke}/>')
                x += tile
    return out


def _svg_fill_elements(index, stroke, runs, holes_pts, zoom):
    """(defs, elements) for one filled zone in SVG, viewport parity."""
    style = stroke.get("fill_style")
    if not isinstance(style, dict):
        style = _legacy_fill_style(stroke.get("c"), stroke.get("a", 0.5))
    d = _svg_path_d(runs, holes_pts)
    if not d:
        return [], []
    if _is_fluid_face(stroke):
        # The same fluid-brush deposits as the viewport, clipped
        # to the face with its holes empty, instead of a flat
        # colour path. The blur keeps the soft dab rims.
        width_px = max(0.5, float(stroke.get("w", 30)) * zoom)
        deposits = _face_fluid_deposits(runs, holes_pts, stroke,
                                        width_px, zoom)
        clip_id = f"fluidFaceClip{index}"
        defs = [f'<clipPath id="{clip_id}">'
                f'<path d="{d}" clip-rule="evenodd"/></clipPath>']
        ellipses = "".join(
            f'<ellipse cx="{x:.2f}" cy="{y:.2f}" rx="{rx:.2f}" '
            f'ry="{ry:.2f}" transform="rotate('
            f'{math.degrees(angle):.2f} {x:.2f} {y:.2f})" '
            f'fill="{colour}" fill-opacity="{alpha:.3f}"/>'
            for x, y, rx, ry, angle, alpha, colour in deposits)
        elements = [f'<g clip-path="url(#{clip_id})" '
                    f'filter="url(#fluidBlur)">{ellipses}</g>']
        return defs, elements
    flat = [p for run in runs for p in run]
    xs = [p[0] for p in flat]
    ys = [p[1] for p in flat]
    bbox = (min(xs), min(ys), max(xs), max(ys))
    alpha = max(0.0, min(1.0, _num(style.get("fill_alpha"), 1.0)))
    pattern = str(style.get("fill_pattern") or "solid")
    grad_mode = str(style.get("fill_grad") or "solid")
    defs = []
    elements = []
    if pattern == "solid" or grad_mode in ("linear", "radial"):
        if grad_mode in ("linear", "radial"):
            geo = _gradient_geometry(style, *bbox)
            first = QColor(style.get("fill_color") or "#b0b0b0")
            other = QColor(style.get("fill2") or style.get("fill_color"))
            middle = _mix_colors(first, other, 0.5)
            stops = "".join(
                f'<stop offset="{offset:.3f}" stop-color="{col.name()}" '
                f'stop-opacity="{alpha:.3f}"/>'
                for offset, col in ((0.0, first), (geo["stop"], middle),
                                    (1.0, other)))
            grad_id = f"fluidFillGrad{index}"
            if grad_mode == "radial":
                defs.append(
                    f'<radialGradient id="{grad_id}" '
                    f'gradientUnits="userSpaceOnUse" '
                    f'cx="{geo["centre"][0]:.2f}" cy="{geo["centre"][1]:.2f}" '
                    f'r="{geo["radius"]:.2f}">{stops}</radialGradient>')
            else:
                defs.append(
                    f'<linearGradient id="{grad_id}" '
                    f'gradientUnits="userSpaceOnUse" '
                    f'x1="{geo["start"][0]:.2f}" y1="{geo["start"][1]:.2f}" '
                    f'x2="{geo["end"][0]:.2f}" y2="{geo["end"][1]:.2f}">'
                    f'{stops}</linearGradient>')
            fill_attr = f'fill="url(#{grad_id})"'
        else:
            fill_attr = (f'fill="{style.get("fill_color")}" '
                         f'fill-opacity="{alpha:.3f}"')
        elements.append(
            f'<path d="{d}" {fill_attr} fill-rule="evenodd" stroke="none"/>')
    if pattern != "solid":
        tile = 8.0 * max(0.25, min(3.0, _num(
            style.get("fill_pattern_scale"), 1.0))) * zoom
        tile = max(tile, math.hypot(bbox[2] - bbox[0],
                                    bbox[3] - bbox[1]) / 600.0)
        clip_id = f"fluidFillClip{index}"
        defs.append(f'<clipPath id="{clip_id}">'
                    f'<path d="{d}" clip-rule="evenodd"/></clipPath>')
        angle = _pattern_angle(style.get("fill_pattern_angle"), 45.0)
        cx = (bbox[0] + bbox[2]) / 2.0
        cy = (bbox[1] + bbox[3]) / 2.0
        transform = (f' transform="rotate({angle:.2f} {cx:.2f} {cy:.2f})"'
                     if angle else "")
        primitives = _svg_pattern_primitives(
            style, bbox, tile, _hash_text(stroke.get("id", "draft")))
        elements.append(
            f'<g clip-path="url(#{clip_id})"{transform}>'
            + "".join(primitives) + "</g>")
    return defs, elements


class _TonePad(QWidget):
    """Draggable Gradient tone X/Y midpoint, as in Croquis on Model."""

    def __init__(self, on_change):
        super().__init__()
        self._on_change = on_change
        self.setMinimumHeight(54)
        self.setToolTip(
            "Gradient tone X/Y: drag the midpoint blend inside the "
            "filled area. Left or up, Fill 2 takes over sooner; right "
            "or down, the fill colour holds longer. For Radial the "
            "handle is the gradient centre.")

    def paintEvent(self, _event):
        painter = QPainter(self)
        rect = self.rect().adjusted(1, 1, -1, -1)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0.0, QColor(_CURRENT.get("fill_color")))
        gradient.setColorAt(1.0, QColor(_CURRENT.get("fill2")))
        painter.fillRect(rect, QBrush(gradient))
        painter.setPen(QPen(QColor("#888888"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect)
        x = rect.left() + _num(_CURRENT.get("fill_tone"), 0.5) * rect.width()
        y = rect.top() + _num(_CURRENT.get("fill_tone_y"), 0.5) * rect.height()
        painter.setPen(QPen(QColor("#222222"), 1))
        painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.drawEllipse(QPointF(x, y), 5.0, 5.0)
        painter.end()

    def _drag(self, event):
        rect = self.rect().adjusted(1, 1, -1, -1)
        pos = event.position() if hasattr(event, "position") else event.pos()
        tone_x = (pos.x() - rect.left()) / max(1.0, rect.width())
        tone_y = (pos.y() - rect.top()) / max(1.0, rect.height())
        self._on_change(max(0.05, min(0.95, tone_x)),
                        max(0.05, min(0.95, tone_y)))

    def mousePressEvent(self, event):
        self._drag(event)

    def mouseMoveEvent(self, event):
        self._drag(event)


class FluidBrushPanel(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        group = QGroupBox("Fluid Painting")
        form = QFormLayout(group)

        hint = QLabel(
            "<b>Paint on screen</b> to create fluid effects.<br><br>"
            "\u2022 Smoke, Clouds, Dust and Foliage: background "
            "clouds of analogous tones, no grains<br>"
            "\u2022 Fill, Gelatinous and Liquid: as before<br>"
            "\u2022 Foliage: exploded, spiky island and partial "
            "tufts, spaced lit touches, no drawn leaves<br>"
            "\u2022 Clouds: larger tufts of the same kind, "
            "unexploded<br>"
            "\u2022 Paint selected face fills the interior with "
            "the active fluid brush, modulated by the fill "
            "settings<br><br>"
            "Press, drag and release to create a stroke.")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.RichText)
        form.addRow(hint)

        self.fluid_combo = QComboBox()
        for key, preset in FLUIDS.items():
            self.fluid_combo.addItem(preset["label"], key)
        self.fluid_combo.currentIndexChanged.connect(self._on_fluid_changed)
        form.addRow("Fluid", self.fluid_combo)

        preset_row = QHBoxLayout()
        self.save_preset_btn = QPushButton("Save preset")
        self.save_preset_btn.setToolTip("Save current brush settings for this mode")
        self.save_preset_btn.clicked.connect(self._save_mode_preset)
        preset_row.addWidget(self.save_preset_btn)
        self.export_preset_btn = QPushButton("Export...")
        self.export_preset_btn.setToolTip("Export current mode brush settings to JSON")
        self.export_preset_btn.clicked.connect(self._export_mode_preset)
        preset_row.addWidget(self.export_preset_btn)
        self.import_preset_btn = QPushButton("Import...")
        self.import_preset_btn.setToolTip("Import brush settings JSON for a mode")
        self.import_preset_btn.clicked.connect(self._import_mode_preset)
        preset_row.addWidget(self.import_preset_btn)
        form.addRow("Mode preset", preset_row)

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Color:"))
        self.color_btn = QPushButton("Choose color")
        self.color_btn.clicked.connect(lambda: self._pick_panel_color("color"))
        color_row.addWidget(self.color_btn)
        self.color_preview = QLabel()
        self.color_preview.setFixedWidth(30)
        self.color_preview.setStyleSheet("background-color: #b0b0b0; border: 1px solid #888;")
        color_row.addWidget(self.color_preview)
        color_row.addWidget(QLabel("Color 2:"))
        self.color2_btn = QPushButton("Choose color 2")
        self.color2_btn.setToolTip(
            "Companion colour: gradient end, lit touches and the "
            "second face colour when Fill colours were not chosen "
            "explicitly.")
        self.color2_btn.clicked.connect(
            lambda: self._pick_panel_color("color2"))
        color_row.addWidget(self.color2_btn)
        self.color2_preview = QLabel()
        self.color2_preview.setFixedWidth(30)
        self.color2_preview.setStyleSheet(
            "background-color: #ffffff; border: 1px solid #888;")
        color_row.addWidget(self.color2_preview)
        form.addRow(color_row)

        self.brush_btn = QPushButton("Activate Brush")
        self.brush_btn.setStyleSheet(
            "font-weight: bold; padding: 10px; background-color: #2a6; "
            "color: white; font-size: 13px;")
        self.brush_btn.clicked.connect(self._activate_brush)
        form.addRow(self.brush_btn)

        tools_row = QHBoxLayout()
        self.select_btn = QPushButton("Select")
        self.select_btn.clicked.connect(self._activate_select)
        tools_row.addWidget(self.select_btn)
        self.move_btn = QPushButton("Move")
        self.move_btn.clicked.connect(self._activate_move)
        tools_row.addWidget(self.move_btn)
        self.erase_btn = QPushButton("Eraser")
        self.erase_btn.clicked.connect(self._activate_erase)
        tools_row.addWidget(self.erase_btn)
        self.subtract_btn = QPushButton("Subtract")
        self.subtract_btn.setToolTip("Activate partial eraser to cut/subtract segments")
        self.subtract_btn.clicked.connect(self._activate_subtract)
        tools_row.addWidget(self.subtract_btn)
        form.addRow("Tools", tools_row)

        erase_row = QHBoxLayout()
        self.partial_erase = QCheckBox("Partial eraser")
        self.partial_erase.setToolTip("Cuts only the swept segment")
        self.partial_erase.toggled.connect(lambda on: _ERASER_MODE.update(partial=bool(on)))
        erase_row.addWidget(self.partial_erase)
        self.erase_radius_slider = QSlider(Qt.Orientation.Horizontal)
        self.erase_radius_slider.setRange(6, 80)
        self.erase_radius_slider.setValue(int(_ERASER_MODE.get("radius", 24)))
        self.erase_radius_label = QLabel(f"{int(_ERASER_MODE.get('radius', 24))} px")
        self.erase_radius_slider.valueChanged.connect(self._on_erase_radius)
        erase_row.addWidget(QLabel("Radius:"))
        erase_row.addWidget(self.erase_radius_slider)
        erase_row.addWidget(self.erase_radius_label)
        form.addRow(erase_row)

        transform_row = QHBoxLayout()
        self.rotate_btn = QPushButton("Rotate")
        self.rotate_btn.clicked.connect(self._rotate_selection)
        transform_row.addWidget(self.rotate_btn)
        self.scale_btn = QPushButton("Scale")
        self.scale_btn.clicked.connect(self._scale_selection)
        transform_row.addWidget(self.scale_btn)
        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(self._copy_selection)
        transform_row.addWidget(self.copy_btn)
        self.mirror_btn = QPushButton("Mirror")
        self.mirror_btn.clicked.connect(self._mirror_selection)
        transform_row.addWidget(self.mirror_btn)
        form.addRow("Transform", transform_row)

        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(1, 200)
        self.size_slider.setValue(40)
        self.size_slider.valueChanged.connect(self._on_size)
        form.addRow("Size", self.size_slider)

        self.soft_slider = QSlider(Qt.Orientation.Horizontal)
        self.soft_slider.setRange(0, 100)
        self.soft_slider.setValue(85)
        self.soft_slider.valueChanged.connect(self._on_soft)
        form.addRow("Softness", self.soft_slider)

        self.alpha_slider = QSlider(Qt.Orientation.Horizontal)
        self.alpha_slider.setRange(5, 100)
        self.alpha_slider.setValue(45)
        self.alpha_slider.valueChanged.connect(self._on_alpha)
        form.addRow("Opacity", self.alpha_slider)

        self.jitter_slider = QSlider(Qt.Orientation.Horizontal)
        self.jitter_slider.setRange(0, 100)
        self.jitter_slider.setValue(40)
        self.jitter_slider.valueChanged.connect(self._on_jitter)
        form.addRow("Jitter", self.jitter_slider)

        self.depth_slider = QSlider(Qt.Orientation.Horizontal)
        self.depth_slider.setRange(0, 100)
        self.depth_slider.setValue(0)
        self.depth_slider.valueChanged.connect(self._on_depth)
        form.addRow("Depth (thickness)", self.depth_slider)

        self.profile_combo = QComboBox()
        for key in PROFILES:
            self.profile_combo.addItem(key.capitalize(), key)
        self.profile_combo.currentIndexChanged.connect(self._on_profile)
        form.addRow("Profile", self.profile_combo)

        self.show_cb = QCheckBox("Show strokes")
        self.show_cb.setChecked(True)
        self.show_cb.toggled.connect(
            lambda on: (_SHOW.update(visible=on), self.app.viewport.update()))
        form.addRow(self.show_cb)

        root.addWidget(group)

        # Background-cloud controls: they govern Smoke, Clouds,
        # Dust and Foliage, are remembered per mode, and freeze
        # into each new stroke. They disable for Fill, Gelatinous
        # and Liquid, which remain as they were.
        self.background_density_spin = self._background_spin(
            "density",
            "How crowded and strong the background clouds are: low "
            "is a faint wash, high a near-solid background")
        self.background_cloud_size_spin = self._background_spin(
            "cloud_size", "Size of each background cloud")
        density_row = QHBoxLayout()
        density_row.addWidget(QLabel("Cloud density"))
        density_row.addWidget(self.background_density_spin)
        density_row.addWidget(QLabel("Cloud size"))
        density_row.addWidget(self.background_cloud_size_spin)
        form.addRow("Background clouds", density_row)

        self.background_spread_spin = self._background_spin(
            "spread",
            "How far the background wash reaches past the stroke band")
        self.background_tone_spin = self._background_spin(
            "tone_variation",
            "How far each cloud strays in tone while staying in "
            "the same colour family")
        spread_row = QHBoxLayout()
        spread_row.addWidget(QLabel("Spread"))
        spread_row.addWidget(self.background_spread_spin)
        spread_row.addWidget(QLabel("Tone variation"))
        spread_row.addWidget(self.background_tone_spin)
        form.addRow("Cloud wash", spread_row)

        # Foliage island controls: they only govern Foliage, so
        # they enable only while Foliage is chosen, and the values
        # freeze into each new Foliage stroke. Background clouds
        # above still govern density, island size, spread and tone.
        self.foliage_clusters_spin = self._foliage_spin(
            "foliage_clusters",
            "How concentrated the foliage tufts are: low is fewer, "
            "larger filled islands; high is more, smaller "
            "near-circular islands of varied size, with more "
            "shadow gaps between them")
        self.foliage_partial_spin = self._foliage_spin(
            "foliage_partial",
            "What share of the tufts is born partial, as a filled "
            "sector, segment or crescent of a circle mixed among "
            "whole islands: 0 is whole islands only, high is "
            "mostly incomplete tufts")
        self.foliage_top_light_spin = self._foliage_spin(
            "foliage_top_light",
            "How much spaced lighter-green light touches the upper "
            "side; shadow always keeps showing between touches")
        mass_row = QHBoxLayout()
        mass_row.addWidget(QLabel("Island tufts"))
        mass_row.addWidget(self.foliage_clusters_spin)
        mass_row.addWidget(QLabel("Partial tufts"))
        mass_row.addWidget(self.foliage_partial_spin)
        mass_row.addWidget(QLabel("Top light"))
        mass_row.addWidget(self.foliage_top_light_spin)
        form.addRow("Compounds islands", mass_row)

        self.foliage_exploded_spin = self._foliage_spin(
            "foliage_exploded",
            "How exploded each foliage tuft is: lobes travel "
            "outward from the tuft centre and break into smaller "
            "fragments; 0 keeps the tufts gathered")
        self.foliage_spiky_spin = self._foliage_spin(
            "foliage_spiky",
            "How spiky and ruffled each foliage tuft is: broad "
            "irregular lobes bristle outward from the rim; 0 "
            "keeps the tufts smooth, high throws longer points "
            "in every direction, never thin hairs")
        self.foliage_gaps_spin = self._foliage_spin(
            "foliage_gaps",
            "Negative-space openings (frestas) letting the background "
            "breathe through the continuous foliage mass: 0 is unbroken, "
            "high opens airy misty gaps")
        exploded_row = QHBoxLayout()
        exploded_row.addWidget(QLabel("Exploded tufts"))
        exploded_row.addWidget(self.foliage_exploded_spin)
        exploded_row.addWidget(QLabel("Spiky tufts"))
        exploded_row.addWidget(self.foliage_spiky_spin)
        exploded_row.addWidget(QLabel("Gaps (frestas)"))
        exploded_row.addWidget(self.foliage_gaps_spin)
        form.addRow("Compounds burst", exploded_row)

        self.cloud_clusters_spin = self._foliage_spin(
            "cloud_clusters",
            "Cloud tufts: larger foliage-like filled islands; "
            "low is fewer and bigger, high is more and smaller")
        self.cloud_partial_spin = self._foliage_spin(
            "cloud_partial",
            "What share of cloud tufts is partial, as a filled "
            "sector, segment or crescent; clouds are not exploded")
        self.cloud_top_light_spin = self._foliage_spin(
            "cloud_top_light",
            "Spaced pale light on the upper side of cloud tufts")
        cloud_row = QHBoxLayout()
        cloud_row.addWidget(QLabel("Cloud tufts"))
        cloud_row.addWidget(self.cloud_clusters_spin)
        cloud_row.addWidget(QLabel("Partial tufts"))
        cloud_row.addWidget(self.cloud_partial_spin)
        cloud_row.addWidget(QLabel("Top light"))
        cloud_row.addWidget(self.cloud_top_light_spin)
        form.addRow("Cloud islands", cloud_row)

        self._sync_background_controls()



        # Fill controls, following Croquis on Model Shapes.
        fill_color_row = QHBoxLayout()
        self.fill_color_btn = QPushButton("Fill colour")
        self.fill_color_btn.clicked.connect(
            lambda: self._pick_fill_color("fill_color"))
        fill_color_row.addWidget(self.fill_color_btn)
        self.fill_color_preview = QLabel()
        self.fill_color_preview.setFixedWidth(30)
        fill_color_row.addWidget(self.fill_color_preview)
        self.fill2_btn = QPushButton("Fill 2")
        self.fill2_btn.clicked.connect(
            lambda: self._pick_fill_color("fill2"))
        fill_color_row.addWidget(self.fill2_btn)
        self.fill2_preview = QLabel()
        self.fill2_preview.setFixedWidth(30)
        fill_color_row.addWidget(self.fill2_preview)
        form.addRow("Fill colours", fill_color_row)

        self.fill_opacity_spin = QSpinBox()
        self.fill_opacity_spin.setRange(5, 100)
        self.fill_opacity_spin.setSuffix(" %")
        self.fill_opacity_spin.setValue(100)
        self.fill_opacity_spin.setToolTip(
            "Fill opacity, opening at 100%. Its own control: it does "
            "not ride on the fluid Opacity above.")
        self.fill_opacity_spin.valueChanged.connect(
            lambda value: _CURRENT.update(fill_alpha=value / 100.0))
        self.fill_grad_combo = QComboBox()
        for label, key in FILL_GRADIENTS:
            self.fill_grad_combo.addItem(label, key)
        self.fill_grad_combo.currentIndexChanged.connect(
            lambda _i: _CURRENT.update(
                fill_grad=self.fill_grad_combo.currentData()))
        grad_row = QHBoxLayout()
        grad_row.addWidget(QLabel("Fill opacity"))
        grad_row.addWidget(self.fill_opacity_spin)
        grad_row.addWidget(QLabel("Fill gradient"))
        grad_row.addWidget(self.fill_grad_combo)
        form.addRow(grad_row)

        self.fill_pattern_combo = QComboBox()
        for label, key in FILL_PATTERNS:
            self.fill_pattern_combo.addItem(label, key)
        self.fill_pattern_combo.setToolTip(
            "Fill pattern texture over the gradient; with a solid "
            "gradient the texture alone is the fill.")
        self.fill_pattern_combo.currentIndexChanged.connect(
            lambda _i: _CURRENT.update(
                fill_pattern=self.fill_pattern_combo.currentData()))
        self.pattern_angle_spin = QSpinBox()
        self.pattern_angle_spin.setRange(-180, 180)
        self.pattern_angle_spin.setSuffix(" deg")
        self.pattern_angle_spin.setValue(45)
        self.pattern_angle_spin.setToolTip(
            "Pattern angle: Lines at 0 is horizontal, at 90 vertical, "
            "at 45/-45 diagonal; Crossed lines at 0 is a grid.")
        self.pattern_angle_spin.valueChanged.connect(
            lambda value: _CURRENT.update(fill_pattern_angle=float(value)))
        self.pattern_scale_spin = QSpinBox()
        self.pattern_scale_spin.setRange(25, 300)
        self.pattern_scale_spin.setSuffix(" %")
        self.pattern_scale_spin.setValue(100)
        self.pattern_scale_spin.setToolTip(
            "Pattern scale: 100% is an 8 px tile at the zoom the fill "
            "is made; the tile scales with zoom, as part of the model.")
        self.pattern_scale_spin.valueChanged.connect(
            lambda value: _CURRENT.update(fill_pattern_scale=value / 100.0))
        pattern_row = QHBoxLayout()
        pattern_row.addWidget(self.fill_pattern_combo)
        pattern_row.addWidget(QLabel("Pattern angle"))
        pattern_row.addWidget(self.pattern_angle_spin)
        pattern_row.addWidget(QLabel("Pattern scale"))
        pattern_row.addWidget(self.pattern_scale_spin)
        form.addRow("Fill pattern", pattern_row)

        self.tone_pad = _TonePad(self._on_tone_drag)
        self.tone_x_spin = QSpinBox()
        self.tone_x_spin.setRange(5, 95)
        self.tone_x_spin.setSuffix(" %")
        self.tone_x_spin.setValue(50)
        self.tone_x_spin.valueChanged.connect(
            lambda value: self._on_tone_drag(value / 100.0,
                                             _CURRENT.get("fill_tone_y", 0.5)))
        self.tone_y_spin = QSpinBox()
        self.tone_y_spin.setRange(5, 95)
        self.tone_y_spin.setSuffix(" %")
        self.tone_y_spin.setValue(50)
        self.tone_y_spin.valueChanged.connect(
            lambda value: self._on_tone_drag(_CURRENT.get("fill_tone", 0.5),
                                             value / 100.0))
        tone_row = QHBoxLayout()
        tone_row.addWidget(self.tone_pad, 1)
        tone_side = QVBoxLayout()
        tone_side.addWidget(QLabel("Tone X"))
        tone_side.addWidget(self.tone_x_spin)
        tone_side.addWidget(QLabel("Tone Y"))
        tone_side.addWidget(self.tone_y_spin)
        tone_row.addLayout(tone_side)
        form.addRow("Gradient tone X/Y (drag)", tone_row)

        self.fill_contour_combo = QComboBox()
        for label, key in FILL_CONTOURS:
            self.fill_contour_combo.addItem(label, key)
        self.fill_contour_combo.setToolTip(
            "Fill contour around a painted face: None leaves only "
            "the fluid-brush interior; Fluid also lays the mode "
            "brush around the edge -- background clouds for Smoke, "
            "Clouds and Dust, island and partial tufts for "
            "Foliage, the soft-shell body for Fill, Gelatinous "
            "and Liquid.")
        self.fill_contour_combo.currentIndexChanged.connect(
            lambda _i: _CURRENT.update(
                fill_contour=self.fill_contour_combo.currentData()))
        contour_row = QHBoxLayout()
        contour_row.addWidget(self.fill_contour_combo)
        self.export_fill_btn = QPushButton("Export fill pattern...")
        self.export_fill_btn.clicked.connect(self._export_fill_pattern)
        contour_row.addWidget(self.export_fill_btn)
        self.import_fill_btn = QPushButton("Import fill pattern...")
        self.import_fill_btn.setToolTip(
            "Import a fill pattern JSON, including the fill settings "
            "of a Croquis on Model Shapes or Pen pattern.")
        self.import_fill_btn.clicked.connect(self._import_fill_pattern)
        contour_row.addWidget(self.import_fill_btn)
        form.addRow("Fill contour", contour_row)
        self._update_fill_previews()

        self.paint_selected_btn = QPushButton("Paint selected face")
        self.paint_selected_btn.setToolTip(
            "Paint every selected face with the active fluid "
            "brush: the interior is filled by the mode deposit, "
            "clipped to the face with holes left empty, modulated "
            "by the Fill colour, Fill 2, opacity, gradient, tone "
            "X/Y, pattern, angle and scale above, all frozen into "
            "each face with the fluid settings.")
        self.paint_selected_btn.clicked.connect(self._paint_selected)
        form.addRow(self.paint_selected_btn)

        # Undo / Redo row (below Paint selected face)
        undo_row = QHBoxLayout()
        self.undo_btn = QPushButton("Undo")
        self.undo_btn.clicked.connect(self._undo)
        undo_row.addWidget(self.undo_btn)
        self.redo_btn = QPushButton("Redo")
        self.redo_btn.clicked.connect(self._redo)
        undo_row.addWidget(self.redo_btn)
        form.addRow("History", undo_row)

        self.clear_btn = QPushButton("Clear All")
        self.clear_btn.clicked.connect(self._clear_all)
        root.addWidget(self.clear_btn)

        browser_group = QGroupBox("Stroke Browser")
        browser_layout = QVBoxLayout(browser_group)
        self.stroke_list = QListWidget()
        self.stroke_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.stroke_list.setMaximumHeight(135)
        self.stroke_list.itemSelectionChanged.connect(self._on_browser_selection)
        browser_layout.addWidget(self.stroke_list)
        browser_btns = QHBoxLayout()
        self.browser_refresh_btn = QPushButton("Refresh")
        self.browser_refresh_btn.clicked.connect(self._refresh_stroke_browser)
        browser_btns.addWidget(self.browser_refresh_btn)
        self.browser_all_btn = QPushButton("Select all")
        self.browser_all_btn.clicked.connect(self._browser_select_all)
        browser_btns.addWidget(self.browser_all_btn)
        self.browser_del_btn = QPushButton("Delete selected")
        self.browser_del_btn.clicked.connect(self._delete_selected_from_browser)
        browser_btns.addWidget(self.browser_del_btn)
        browser_layout.addLayout(browser_btns)
        root.addWidget(browser_group)

        # Transparent background (PNG) moved above GLB opacity
        self.transparent_bg_cb = QCheckBox("Transparent background (PNG)")
        self.transparent_bg_cb.setChecked(False)
        form.addRow(self.transparent_bg_cb)

        self.glb_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.glb_opacity_slider.setRange(5, 100)
        self.glb_opacity_slider.setValue(100)
        self.glb_opacity_slider.valueChanged.connect(self._on_glb_opacity)
        form.addRow("GLB opacity", self.glb_opacity_slider)

        export_row = QHBoxLayout()
        self.export_png_btn = QPushButton("Export PNG")
        self.export_png_btn.clicked.connect(self._export_png)
        export_row.addWidget(self.export_png_btn)
        self.export_svg_btn = QPushButton("Export SVG")
        self.export_svg_btn.clicked.connect(self._export_svg)
        export_row.addWidget(self.export_svg_btn)
        self.export_glb_btn = QPushButton("Export GLB")
        self.export_glb_btn.clicked.connect(self._export_glb)
        export_row.addWidget(self.export_glb_btn)
        form.addRow("Export", export_row)

        self.status = QLabel("Ready. Select a fluid and activate the brush.")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        root.addStretch(1)

        self._on_fluid_changed(0)

    def _background_spin(self, key, tip):
        spin = QSpinBox()
        spin.setRange(0, 100)
        spin.setSuffix(" %")
        spin.setValue(int(round(_CURRENT["background_" + key] * 100)))
        spin.setToolTip(
            tip + " (Smoke, Clouds, Dust and Foliage; remembered "
            "per mode).")
        spin.valueChanged.connect(
            lambda value, k=key: self._on_background_value(k, value))
        return spin

    def _on_background_value(self, key, value):
        _CURRENT["background_" + key] = value / 100.0
        fluid = _CURRENT.get("fluid")
        if fluid in _BACKGROUND_BY_FLUID:
            _BACKGROUND_BY_FLUID[fluid][key] = value / 100.0

    def _foliage_spin(self, key, tip):
        spin = QSpinBox()
        spin.setRange(0, 100)
        spin.setSuffix(" %")
        spin.setValue(int(round(_CURRENT[key] * 100)))
        spin.setToolTip(tip + " (Foliage only).")
        spin.valueChanged.connect(
            lambda value, k=key: _CURRENT.update(**{k: value / 100.0}))
        return spin

    def _sync_background_controls(self):
        enabled = _CURRENT.get("fluid") in BACKGROUND_FLUIDS
        for key, widget in (
                ("density", getattr(self, "background_density_spin", None)),
                ("cloud_size",
                 getattr(self, "background_cloud_size_spin", None)),
                ("spread", getattr(self, "background_spread_spin", None)),
                ("tone_variation",
                 getattr(self, "background_tone_spin", None))):
            if widget is None:
                continue
            widget.setEnabled(enabled)
            value = int(round(_CURRENT["background_" + key] * 100))
            if widget.value() != value:
                widget.blockSignals(True)
                widget.setValue(value)
                widget.blockSignals(False)
        foliage = _CURRENT.get("fluid") in ("foliage", "mineral", "fire")
        for widget in (getattr(self, "foliage_clusters_spin", None),
                       getattr(self, "foliage_partial_spin", None),
                       getattr(self, "foliage_top_light_spin", None),
                       getattr(self, "foliage_exploded_spin", None),
                       getattr(self, "foliage_spiky_spin", None),
                       getattr(self, "foliage_gaps_spin", None)):
            if widget is not None:
                widget.setEnabled(foliage)
        clouds = _CURRENT.get("fluid") == "clouds"
        for widget in (getattr(self, "cloud_clusters_spin", None),
                       getattr(self, "cloud_partial_spin", None),
                       getattr(self, "cloud_top_light_spin", None)):
            if widget is not None:
                widget.setEnabled(clouds)

    def _on_fluid_changed(self, index):
        key = self.fluid_combo.currentData()
        preset = FLUIDS.get(key, FLUIDS["smoke"])
        _CURRENT["fluid"] = key
        custom_colors = _CURRENT.setdefault("custom_colors", {})
        custom_colors2 = _CURRENT.setdefault("custom_colors2", {})
        fill_custom_colors = _CURRENT.setdefault("fill_custom_colors", {})
        if key == "dust":
            # A panel still carrying the graphite of the rejected
            # pencil attempt comes back to sand; a colour chosen
            # after choosing Dust is kept.
            if str(custom_colors.get("dust", "")).lower() in GRAPHITE_COLORS:
                custom_colors.pop("dust", None)
            if str(custom_colors2.get("dust", "")).lower() in GRAPHITE_COLORS:
                custom_colors2.pop("dust", None)
            dust_fill = fill_custom_colors.get("dust")
            if isinstance(dust_fill, dict) and str(dust_fill.get("fill_color", "")).lower() in GRAPHITE_COLORS:
                fill_custom_colors.pop("dust", None)
        # Colours are isolated per fluid mode: each mode keeps its
        # own custom Color/Color 2 without contaminating others.
        _CURRENT["color"] = custom_colors.get(key, preset["color"])
        _CURRENT["color2"] = custom_colors2.get(key, preset["color2"])
        _CURRENT["soft"] = preset["soft"]
        _CURRENT["alpha"] = preset["alpha"]
        _CURRENT["jitter"] = preset["jitter"]
        _CURRENT["profile"] = preset["profile"]
        _CURRENT["size"] = preset["size"]
        _CURRENT["depth"] = float(preset.get("depth", 0.0))
        if key in _BACKGROUND_BY_FLUID:
            for bg_key, bg_value in _BACKGROUND_BY_FLUID[key].items():
                _CURRENT["background_" + bg_key] = bg_value
        fill_custom = fill_custom_colors.get(key)
        if isinstance(fill_custom, dict):
            _CURRENT["fill_color"] = fill_custom.get("fill_color", _CURRENT["color"])
            _CURRENT["fill2"] = fill_custom.get("fill2", _CURRENT["color2"])
        else:
            _CURRENT["fill_color"] = _CURRENT["color"]
            _CURRENT["fill2"] = _CURRENT["color2"]
        self._update_fill_previews()

        self.size_slider.setValue(preset["size"])
        self.soft_slider.setValue(int(preset["soft"] * 100))
        self.alpha_slider.setValue(int(preset["alpha"] * 100))
        self.jitter_slider.setValue(int(preset["jitter"] * 100))
        self.depth_slider.setValue(int(_CURRENT["depth"] * 100))

        for i in range(self.profile_combo.count()):
            if self.profile_combo.itemData(i) == preset["profile"]:
                self.profile_combo.setCurrentIndex(i)
                break

        if key in _SAVED_PRESETS:
            _apply_mode_settings(key, _SAVED_PRESETS[key])
            self.size_slider.setValue(int(_CURRENT["size"]))
            self.soft_slider.setValue(int(round(_CURRENT["soft"] * 100)))
            self.alpha_slider.setValue(int(round(_CURRENT["alpha"] * 100)))
            self.jitter_slider.setValue(int(round(_CURRENT["jitter"] * 100)))
            self.depth_slider.setValue(int(round(_CURRENT["depth"] * 100)))
            for i in range(self.profile_combo.count()):
                if self.profile_combo.itemData(i) == _CURRENT["profile"]:
                    self.profile_combo.setCurrentIndex(i)
                    break
            self._sync_fill_controls()
        self._sync_background_controls()
        self._update_color_preview()
        self.status.setText(
            f"Fluid: {preset['label']}"
            + (" (exploded, spiky island and partial tufts, "
               "spaced top light, no drawn leaves)"
               if key == "foliage"
               else " (sculpted convex/concave gray mineral ribbons)"
               if key == "mineral"
               else " (soft tapered amber/brown-orange fire wash)"
               if key == "fire"
               else " (larger filled island and partial tufts, "
                    "unexploded and not spiky, spaced pale top "
                    "light)"
               if key == "clouds"
               else " (background clouds of analogous tones, "
                    "no grains)"
               if key in BACKGROUND_FLUIDS
               else " (as before)"))

    def _pick_panel_color(self, key):
        label = "Color" if key == "color" else "Color 2"
        fluid_key = _CURRENT.get("fluid", "smoke")
        color = QColorDialog.getColor(
            QColor(_CURRENT[key]), self, f"Choose fluid {label.lower()}")
        if color.isValid():
            hex_color = color.name()
            _CURRENT[key] = hex_color
            bucket = "custom_colors" if key == "color" else "custom_colors2"
            _CURRENT.setdefault(bucket, {})[fluid_key] = hex_color
            if fluid_key not in _CURRENT.get("fill_custom_colors", {}):
                _CURRENT["fill_color"] = _CURRENT["color"]
                _CURRENT["fill2"] = _CURRENT["color2"]
                self._update_fill_previews()
            self._update_color_preview()
            self.status.setText(
                f"{label} ({fluid_key}): {hex_color} (new strokes and "
                "painted faces in this mode only)")

    def _pick_color(self):
        self._pick_panel_color("color")

    def _update_color_preview(self):
        self.color_preview.setStyleSheet(
            f"background-color: {_CURRENT['color']}; border: 1px solid #888;")
        if hasattr(self, "color2_preview"):
            self.color2_preview.setStyleSheet(
                f"background-color: {_CURRENT['color2']}; "
                "border: 1px solid #888;")

    def _update_fill_previews(self):
        if not hasattr(self, "fill_color_preview"):
            return
        self.fill_color_preview.setStyleSheet(
            f"background-color: {_CURRENT['fill_color']}; "
            "border: 1px solid #888;")
        self.fill2_preview.setStyleSheet(
            f"background-color: {_CURRENT['fill2']}; "
            "border: 1px solid #888;")
        if hasattr(self, "tone_pad"):
            self.tone_pad.update()

    def _pick_fill_color(self, key):
        color = QColorDialog.getColor(
            QColor(_CURRENT[key]), self,
            "Fill colour" if key == "fill_color" else "Fill 2")
        if color.isValid():
            fluid_key = _CURRENT.get("fluid", "smoke")
            _CURRENT[key] = color.name()
            fill_entry = _CURRENT.setdefault("fill_custom_colors", {}).setdefault(
                fluid_key, {"fill_color": _CURRENT["fill_color"], "fill2": _CURRENT["fill2"]})
            fill_entry[key] = color.name()
            self._update_fill_previews()
            self.status.setText(f"{key} ({fluid_key}): {color.name()}")

    def _on_tone_drag(self, tone_x, tone_y):
        _CURRENT["fill_tone"] = max(0.05, min(0.95, float(tone_x)))
        _CURRENT["fill_tone_y"] = max(0.05, min(0.95, float(tone_y)))
        for spin, value in ((self.tone_x_spin, _CURRENT["fill_tone"]),
                            (self.tone_y_spin, _CURRENT["fill_tone_y"])):
            spin.blockSignals(True)
            spin.setValue(int(round(value * 100)))
            spin.blockSignals(False)
        self.tone_pad.update()

    def _sync_fill_controls(self):
        self.fill_opacity_spin.setValue(
            int(round(_CURRENT.get("fill_alpha", 1.0) * 100)))
        for combo, key in ((self.fill_grad_combo, "fill_grad"),
                           (self.fill_pattern_combo, "fill_pattern"),
                           (self.fill_contour_combo, "fill_contour")):
            for i in range(combo.count()):
                if combo.itemData(i) == _CURRENT.get(key):
                    combo.setCurrentIndex(i)
                    break
        self.pattern_angle_spin.setValue(
            int(round(_CURRENT.get("fill_pattern_angle", 45.0))))
        self.pattern_scale_spin.setValue(
            int(round(_CURRENT.get("fill_pattern_scale", 1.0) * 100)))
        self._on_tone_drag(_CURRENT.get("fill_tone", 0.5),
                           _CURRENT.get("fill_tone_y", 0.5))
        self._update_fill_previews()

    def _export_fill_pattern(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export fill pattern", "fluid_fill_pattern.json",
            "JSON (*.json)")
        if not path:
            return
        settings = _fill_snapshot()
        settings["fill"] = bool(_CURRENT.get("fill", False))
        # Written as a Croquis on Model Shapes pattern, so the same
        # fill recipe imports there and back here.
        settings["kind"] = "rectangle"
        settings["sides"] = 4
        settings["contour"] = ("none" if settings["fill_contour"] == "none"
                               else "pen")
        document = {"format": "croquis-on-model-pattern", "version": 1,
                    "kind": "shape", "settings": settings}
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(document, handle, indent=2)
            self.status.setText(f"Exported fill pattern: {path}")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _import_fill_pattern(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import fill pattern", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                document = json.load(handle)
        except Exception as exc:
            self.status.setText(f"Could not read pattern: {exc}")
            return
        settings = document.get("settings") if isinstance(document, dict) else None
        kind = str(document.get("kind") or "") if isinstance(document, dict) else ""
        fmt = str(document.get("format") or "") if isinstance(document, dict) else ""
        accepted = ((fmt == "fluid-fill-pattern" and kind == "fill")
                    or (fmt == "croquis-on-model-pattern"
                        and kind in ("shape", "pen")))
        if not accepted or not isinstance(settings, dict):
            self.status.setText(
                "Not a fill pattern: expected a Fluid fill pattern or "
                "a Croquis on Model Shapes/Pen pattern. Nothing changed.")
            return
        raw = dict(settings)
        if not raw.get("fill_color"):
            raw["fill_color"] = _CURRENT.get("color")
        if not raw.get("fill2"):
            raw["fill2"] = _CURRENT.get("color2")
        style = _clean_fill_style(raw, _CURRENT.get("color", "#b0b0b0"))
        if style is None:
            self.status.setText("Pattern has no usable fill settings.")
            return
        _CURRENT.update(style)
        _CURRENT.setdefault("fill_custom_colors", {})[_CURRENT.get("fluid", "smoke")] = {"fill_color": style["fill_color"], "fill2": style["fill2"]}
        _CURRENT["fill"] = bool(settings.get("fill", True)) or \
            style["fill_contour"] == "none"
        self._sync_fill_controls()
        self.status.setText(
            "Imported fill pattern: Fill opacity "
            f"{int(round(style['fill_alpha'] * 100))}%, "
            f"{style['fill_grad']} gradient, {style['fill_pattern']} "
            f"pattern at {int(round(style['fill_pattern_angle']))} deg.")

    def _activate_brush(self):
        if FluidBrushTool is None:
            self.status.setText("Error: Tool base not found.")
            return
        try:
            self.app.viewport.set_active_tool(FluidBrushTool())
            self.app.viewport.setFocus()
            self.status.setText("Brush active. Press, drag and release.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _activate_select(self):
        if FluidSelectTool is None:
            return
        try:
            self.app.viewport.set_active_tool(FluidSelectTool())
            self.app.viewport.setFocus()
            self.status.setText("Selection active. Click or drag to select.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _activate_move(self):
        if FluidMoveTool is None:
            return
        try:
            self.app.viewport.set_active_tool(FluidMoveTool())
            self.app.viewport.setFocus()
            self.status.setText("Move active. Drag to move selected.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _activate_erase(self):
        if FluidEraserTool is None:
            return
        try:
            self.app.viewport.set_active_tool(FluidEraserTool())
            self.app.viewport.setFocus()
            mode = "partial" if _ERASER_MODE["partial"] else "total"
            self.status.setText(f"Eraser {mode} active.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _activate_subtract(self):
        _ERASER_MODE["partial"] = True
        if hasattr(self, "partial_erase"):
            self.partial_erase.setChecked(True)
        self._activate_erase()

    def _on_erase_radius(self, value):
        _ERASER_MODE["radius"] = float(value)
        if hasattr(self, "erase_radius_label"):
            self.erase_radius_label.setText(f"{int(value)} px")

    def _sync_panel_from_current(self):
        self.size_slider.setValue(int(_CURRENT.get("size", 40)))
        self.soft_slider.setValue(int(round(_CURRENT.get("soft", 0.85) * 100)))
        self.alpha_slider.setValue(int(round(_CURRENT.get("alpha", 0.5) * 100)))
        self.jitter_slider.setValue(int(round(_CURRENT.get("jitter", 0.4) * 100)))
        self.depth_slider.setValue(int(round(_CURRENT.get("depth", 0.0) * 100)))
        for i in range(self.profile_combo.count()):
            if self.profile_combo.itemData(i) == _CURRENT.get("profile"):
                self.profile_combo.setCurrentIndex(i)
                break
        self._sync_background_controls()
        self._sync_fill_controls()
        self._update_color_preview()

    def _save_mode_preset(self):
        key = _CURRENT.get("fluid", "smoke")
        _SAVED_PRESETS[key] = _mode_settings_snapshot(key)
        _persist_saved_presets()
        label = FLUIDS.get(key, {}).get("label", key)
        self.status.setText(f"Saved preset for {label}.")

    def _export_mode_preset(self):
        key = _CURRENT.get("fluid", "smoke")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export brush preset", f"fluid_preset_{key}.json", "JSON (*.json)")
        if not path:
            return
        payload = {
            "format": "fluid-painting-preset",
            "version": 1,
            "fluid": key,
            "settings": _mode_settings_snapshot(key),
        }
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            self.status.setText(f"Exported preset ({key}): {path}")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _import_mode_preset(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import brush preset", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception as exc:
            self.status.setText(f"Could not read preset: {exc}")
            return
        if not isinstance(data, dict) or data.get("format") != "fluid-painting-preset":
            self.status.setText("Invalid preset file format.")
            return
        key = str(data.get("fluid") or _CURRENT.get("fluid", "smoke")).lower()
        settings = data.get("settings")
        if key not in FLUIDS or not isinstance(settings, dict):
            self.status.setText("Preset has invalid mode or settings.")
            return
        _SAVED_PRESETS[key] = dict(settings)
        _persist_saved_presets()
        self.fluid_combo.blockSignals(True)
        for i in range(self.fluid_combo.count()):
            if self.fluid_combo.itemData(i) == key:
                self.fluid_combo.setCurrentIndex(i)
                break
        self.fluid_combo.blockSignals(False)
        _CURRENT["fluid"] = key
        _apply_mode_settings(key, settings)
        self._sync_panel_from_current()
        label = FLUIDS.get(key, {}).get("label", key)
        self.status.setText(f"Imported preset for {label}.")

    def _refresh_stroke_browser(self):
        lst = getattr(self, "stroke_list", None)
        if lst is None or _APP is None:
            return
        scene = self.app.viewport.scene
        strokes = all_strokes(_APP, scene)
        sel_ids = _SELECTION.get("ids", set()) if _SELECTION.get("scene") == id(scene) else set()
        lst.blockSignals(True)
        lst.clear()
        for i, st in enumerate(strokes, start=1):
            fluid = FLUIDS.get(str(st.get("fluid", "smoke")), {}).get("label", str(st.get("fluid", "smoke")).capitalize())
            tag = " [face]" if st.get("kind") == "face_fill" else ""
            label = f"#{i} {fluid}{tag}  {st.get('c', '')}  w={st.get('w', 0):.0f}  ({len(st.get('p', []))} pts)"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, st["id"])
            lst.addItem(item)
            if st["id"] in sel_ids:
                item.setSelected(True)
        lst.blockSignals(False)

    def _on_browser_selection(self):
        lst = getattr(self, "stroke_list", None)
        if lst is None or _APP is None:
            return
        ids = {item.data(Qt.ItemDataRole.UserRole) for item in lst.selectedItems()}
        _SELECTION["ids"] = ids
        _SELECTION["scene"] = id(self.app.viewport.scene)
        self.app.viewport.update()

    def _browser_select_all(self):
        lst = getattr(self, "stroke_list", None)
        if lst is not None:
            lst.selectAll()

    def _delete_selected_from_browser(self):
        lst = getattr(self, "stroke_list", None)
        if lst is None or _APP is None:
            return
        ids = {item.data(Qt.ItemDataRole.UserRole) for item in lst.selectedItems()}
        if not ids:
            self.status.setText("No strokes selected in browser.")
            return
        doc = document(_APP, self.app.viewport.scene)
        before = len(doc["strokes"])
        doc["strokes"] = [st for st in doc["strokes"] if st["id"] not in ids]
        removed = before - len(doc["strokes"])
        if removed:
            _store(_APP, doc)
            _SELECTION["ids"] = set()
            self._refresh_stroke_browser()
            self.app.viewport.update()
            self.status.setText(f"Deleted {removed} stroke(s).")

    def _undo(self):
        scene = self.app.viewport.scene
        if undo_last(self.app, scene):
            self._refresh_stroke_browser()
            self.app.viewport.update()
            self.status.setText("Undo.")
        else:
            self.status.setText("Nothing to undo.")

    def _redo(self):
        scene = self.app.viewport.scene
        if redo_last(self.app, scene):
            self._refresh_stroke_browser()
            self.app.viewport.update()
            self.status.setText("Redo.")
        else:
            self.status.setText("Nothing to redo.")

    def _selected_strokes(self, scene):
        if _APP is None:
            return [], None
        doc = document(_APP, scene)
        ids = _SELECTION.get("ids", set()) if _SELECTION.get("scene") == id(scene) else set()
        if not ids:
            return [], doc
        sel = [st for st in doc["strokes"] if st["id"] in ids]
        return sel, doc

    def _rotate_selection(self):
        if _APP is None:
            return
        scene = self.app.viewport.scene
        sel, doc = self._selected_strokes(scene)
        if not sel:
            self.status.setText("Select strokes first.")
            return
        angle, ok = QInputDialog.getDouble(
            self, "Rotate", "Angle (degrees):", 45.0, -3600.0, 3600.0, 1)
        if not ok:
            return
        try:
            pts = []
            for st in sel:
                pts.extend(st["p"])
            if not pts:
                return
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            cz = sum(p[2] for p in pts) / len(pts)
            rad = math.radians(angle)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            for st in doc["strokes"]:
                if st["id"] not in _SELECTION["ids"]:
                    continue
                def rotate_pt(x, y, z, cx=cx, cy=cy):
                    dx, dy = x - cx, y - cy
                    return (cx + dx * cos_a - dy * sin_a,
                            cy + dx * sin_a + dy * cos_a, z)
                _map_stroke_points(st, rotate_pt)
            _store(_APP, doc)
            self.app.viewport.update()
            self.status.setText(f"Rotated {angle} deg.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _scale_selection(self):
        if _APP is None:
            return
        scene = self.app.viewport.scene
        sel, doc = self._selected_strokes(scene)
        if not sel:
            self.status.setText("Select strokes first.")
            return
        factor, ok = QInputDialog.getDouble(
            self, "Scale", "Scale factor:", 1.5, 0.01, 100.0, 2)
        if not ok:
            return
        try:
            pts = []
            for st in sel:
                pts.extend(st["p"])
            if not pts:
                return
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            cz = sum(p[2] for p in pts) / len(pts)
            for st in doc["strokes"]:
                if st["id"] not in _SELECTION["ids"]:
                    continue
                _map_stroke_points(st, lambda x, y, z: (
                    cx + (x - cx) * factor, cy + (y - cy) * factor,
                    cz + (z - cz) * factor))
                st["w"] = st["w"] * factor
            _store(_APP, doc)
            self.app.viewport.update()
            self.status.setText(f"Scale applied: {factor}x.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _copy_selection(self):
        if _APP is None:
            return
        scene = self.app.viewport.scene
        sel, doc = self._selected_strokes(scene)
        if not sel:
            self.status.setText("Select strokes first.")
            return
        try:
            offset = 20.0
            val, ok = QInputDialog.getDouble(
                self, "Copy", "Offset (units):", offset, -1000.0, 1000.0, 1)
            if not ok:
                return
            new_ids = set()
            for st in sel:
                import copy as _c
                ns = _c.deepcopy(st)
                ns["id"] = uuid.uuid4().hex[:12]
                _map_stroke_points(ns, lambda x, y, z: (x + val, y + val, z))
                doc["strokes"].append(ns)
                new_ids.add(ns["id"])
            _store(_APP, doc)
            _SELECTION["ids"] = new_ids
            _SELECTION["scene"] = id(scene)
            self.app.viewport.update()
            self.status.setText(f"Copied {len(sel)} stroke(s).")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _mirror_selection(self):
        if _APP is None:
            return
        scene = self.app.viewport.scene
        sel, doc = self._selected_strokes(scene)
        if not sel:
            self.status.setText("Select strokes first.")
            return
        axis, ok = QInputDialog.getItem(
            self, "Mirror", "Axis:", ("X", "Y", "Z"), 0, False)
        if not ok:
            return
        try:
            pts = []
            for st in sel:
                pts.extend(st["p"])
            if not pts:
                return
            if axis == "X":
                cx = sum(p[0] for p in pts) / len(pts)
            elif axis == "Y":
                cy = sum(p[1] for p in pts) / len(pts)
            else:
                cz = sum(p[2] for p in pts) / len(pts)
            for st in doc["strokes"]:
                if st["id"] not in _SELECTION["ids"]:
                    continue
                if axis == "X":
                    _map_stroke_points(st, lambda x, y, z: (2 * cx - x, y, z))
                elif axis == "Y":
                    _map_stroke_points(st, lambda x, y, z: (x, 2 * cy - y, z))
                else:
                    _map_stroke_points(st, lambda x, y, z: (x, y, 2 * cz - z))
            _store(_APP, doc)
            self.app.viewport.update()
            self.status.setText(f"Mirrored on {axis}.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _on_size(self, value):
        _CURRENT["size"] = value

    def _on_soft(self, value):
        _CURRENT["soft"] = value / 100.0

    def _on_alpha(self, value):
        _CURRENT["alpha"] = value / 100.0

    def _on_jitter(self, value):
        _CURRENT["jitter"] = value / 100.0

    def _on_depth(self, value):
        _CURRENT["depth"] = value / 100.0

    def _on_glb_opacity(self, value):
        _CURRENT["glb_opacity"] = value / 100.0

    def _on_profile(self, index):
        _CURRENT["profile"] = self.profile_combo.currentData()

    def _paint_selected(self):
        try:
            scene = self.app.viewport.scene
            selection = None
            for attr in ("selection", "selected", "selection_ids", "selected_ids",
                         "selected_faces", "selected_items", "selected_objects"):
                val = getattr(scene, attr, None)
                if val is not None:
                    selection = val
                    break
            if selection is None:
                for attr in ("selection", "selected_ids", "selected"):
                    val = getattr(self.app, attr, None)
                    if val is not None:
                        selection = val
                        break
            if selection is None and _SELECTION.get("scene") == id(scene):
                selection = _SELECTION.get("ids")

            faces = _collect_faces(scene, selection)
            if not faces:
                self.status.setText(
                    "No face selected. Select a face in the 3D view first.")
                return

            doc = document(self.app, scene)
            n_created = 0
            n_faces = 0
            seen_faces = set()
            for face, mx in faces:
                loop_pts = _face_loop(face)
                if not loop_pts or len(loop_pts) < 3:
                    continue
                loop_pts = _transform_points(loop_pts, mx)
                holes = _face_holes(face, mx)
                # The same world face can arrive twice when a group
                # and one of its faces are both selected; paint it
                # once, as one painted face.
                face_key = (
                    tuple(tuple(round(v, 6) for v in point)
                          for point in loop_pts),
                    tuple(tuple(tuple(round(v, 6) for v in point)
                                for point in loop)
                          for loop in holes))
                if face_key in seen_faces:
                    continue
                seen_faces.add(face_key)
                # One painted face per selected face, holes left
                # empty. The interior is filled by the active
                # fluid brush, modulated by the fill snapshot:
                # colours, gradient, tone X/Y, pattern, angle,
                # scale, opacity and contour, frozen with the
                # fluid mode and its parameters. This is the only
                # face-painting path, for every fluid mode.
                closed = list(loop_pts)
                if closed[0] != closed[-1]:
                    closed.append(closed[0])
                stroke = _new_stroke(closed, kind="face_fill",
                                     holes=holes, fill=True)
                if isinstance(stroke.get("fill_style"), dict):
                    stroke["fill_style"]["fluid_face"] = True
                stroke["ref"] = _reference_scale(
                    self.app.viewport, loop_pts)
                doc["strokes"].append(stroke)
                n_created += 1
                n_faces += 1

            if not n_created:
                self.status.setText(
                    "Could not extract points from selected face.")
                return

            _store(self.app, doc)

            try:
                key = getattr(self.app, "key", "fluid_painting")
                pd = getattr(scene, "plugin_data", None)
                if not isinstance(pd, dict):
                    pd = {}
                pd[key] = {"version": 1, "strokes": [
                    _stroke_data(s) for s in doc["strokes"]]}
                scene.plugin_data = pd
            except Exception as e:
                dlog(f"plugin_data sync failed: {e}")

            _CACHE["key"] = None
            _CACHE["doc"] = None

            verify = document(self.app, scene)
            n = len(verify.get("strokes", [])) if isinstance(verify, dict) else 0
            self.status.setText(
                f"Painted {n_faces} face(s) with the "
                f"{FLUIDS[_CURRENT.get('fluid', 'smoke')]['label']} "
                f"brush, total strokes={n}")
            self.app.viewport.update()
            try:
                from PySide6.QtWidgets import QApplication
                QApplication.processEvents()
            except Exception:
                pass
        except Exception as exc:
            tb = traceback.format_exc()
            dlog("paint_selected error:\n" + tb)
            self.status.setText(f"Error: {exc}")

    def _export_png(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PNG", "fluid.png", "PNG (*.png)")
        if not path:
            return
        try:
            vp = self.app.viewport
            if self.transparent_bg_cb.isChecked():
                from PySide6.QtGui import QImage, QPainter
                w = max(1, vp.width())
                h = max(1, vp.height())
                img = QImage(w, h, QImage.Format.Format_ARGB32)
                img.fill(0)
                painter = QPainter(img)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                scene = vp.scene
                strokes = all_strokes(self.app, scene)
                for st in strokes:
                    if not st.get("visible", True):
                        continue
                    pts = _project(vp, st.get("p", []))
                    holes = [_project(vp, loop)
                             for loop in (st.get("holes") or [])]
                    _paint_fluid_stroke(painter, pts, st,
                                       selected=(st.get("id") in (_SELECTION.get("ids", set()) if _SELECTION.get("scene") == id(scene) else set())),
                                       holes_pts=holes)
                painter.end()
                if img.save(path, "PNG"):
                    self.status.setText(f"Exported PNG: {path}")
                else:
                    self.status.setText("Failed to save PNG.")
            else:
                pix = None
                if hasattr(vp, "grabFramebuffer"):
                    try:
                        pix = vp.grabFramebuffer()
                    except Exception:
                        pix = None
                if pix is None or pix.isNull():
                    pix = vp.grab()
                if pix is not None and not pix.isNull() and pix.save(path, "PNG"):
                    self.status.setText(f"Exported PNG: {path}")
                else:
                    self.status.setText("Failed to save PNG.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _export_svg(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export SVG", "fluid.svg", "SVG (*.svg)")
        if not path:
            return
        try:
            vp = self.app.viewport
            scene = vp.scene
            doc = document(self.app, scene)
            strokes = doc.get("strokes", []) if isinstance(doc, dict) else []
            w = max(1, vp.width())
            h = max(1, vp.height())
            out = ['<?xml version="1.0" encoding="UTF-8"?>',
                   f'<svg xmlns="http://www.w3.org/2000/svg" '
                   f'width="{w}" height="{h}" viewBox="0 0 {w} {h}"> ',
                   '<defs><filter id="fluidBlur" x="-20%" y="-20%" width="140%" height="140%">'
                   '<feGaussianBlur stdDeviation="2"/></filter></defs>']
            for index, st in enumerate(strokes):
                if not st.get("visible", True):
                    continue
                pts3 = st.get("p", [])
                if not pts3:
                    continue
                proj = _project(vp, pts3)
                runs = _runs(proj)
                holes = [_project(vp, loop)
                         for loop in (st.get("holes") or [])]
                zoom = _zoom_factor(st, proj)
                color = st.get("c", "#b0b0b0")
                width_px = max(0.5, float(st.get("w", 30)) * zoom)
                alpha = float(st.get("a", 0.5))
                if st.get("fill"):
                    fill_defs, fill_elements = _svg_fill_elements(
                        index, st, runs, holes, zoom)
                    if fill_defs:
                        out.append("<defs>" + "".join(fill_defs) + "</defs>")
                    out.extend(fill_elements)
                contour_none = _contour_none(st)
                if (st.get("fluid") in BACKGROUND_FLUIDS
                        and not contour_none):
                    # The same background as the viewport, blurred
                    # as a wash. Foliage exports its filled
                    # island tufts; Smoke, Clouds and Dust export
                    # their analogous-tone clouds.
                    out.append('<g filter="url(#fluidBlur)">')
                    if st.get("fluid") in ("foliage", "mineral", "fire"):
                        is_mineral = (st.get("fluid") == "mineral")
                        is_fire = (st.get("fluid") == "fire")
                        bg_st = dict(st)
                        base_a = max(0.05, min(1.0, float(st.get("a", 0.82))))
                        bg_st["a"] = base_a
                        f_geo = _compound_masses_geometry(runs, st, width_px, zoom)
                        svg_st = f_geo.get("striations", ()) if (not is_mineral and not is_fire) else ()
                        for poly, l_alpha, tone, _d, samples in f_geo["ribbons"]:
                            if len(poly) < 3:
                                continue
                            if is_fire:
                                c_br = QColor(st.get("c", FLUIDS["fire"]["color"]))
                                c_yl = QColor(st.get("c2", FLUIDS["fire"]["color2"]))
                                shade = _mix_colors(c_yl, c_br, 0.06)
                            elif not is_mineral:
                                c_dk = QColor(st.get("c", FLUIDS["foliage"]["color"]))
                                c_lt = QColor(st.get("c2", FLUIDS["foliage"]["color2"]))
                                shade = _mix_colors(c_lt, c_dk, 0.14)
                            else:
                                bc_raw = _analogous_cloud_color(bg_st, tone, base_a)
                                bc_tone = _foliage_lobe_color(bg_st, tone, base_a, "mid")
                                shade = _mix_colors(bc_raw, bc_tone, 0.65)
                            if is_mineral:
                                pts_d = "M " + " L ".join(f"{px:.2f},{py:.2f}" for px, py in poly) + " Z"
                                shade.setAlphaF(max(0.04, min(1.0, base_a * l_alpha * 1.18)))
                                out.append(
                                    f'<path d="{pts_d}" fill="{shade.name()}" '
                                    f'fill-opacity="{shade.alphaF():.3f}"/>')
                            else:
                                s_op = max(0.04 if is_fire else 0.03, min(1.0, base_a * l_alpha * (0.62 if is_fire else 0.46)))
                                n_smp = max(1, len(samples))
                                for s_i, (cx_s, cy_s, rx_s, ry_s, ang_s) in enumerate(samples):
                                    if is_fire and (s_i % 10 == 0 or s_i < max(1, int(n_smp * 0.08))):
                                        f_col = _mix_colors(c_yl, c_br, 0.82 if s_i < max(1, int(n_smp * 0.08)) else 0.72)
                                        f_op = max(0.05, min(1.0, base_a * l_alpha * 0.56))
                                    elif (not is_fire and not is_mineral) and (_noise(_hash_text(st.get("id", "draft")), s_i, 211) > 0.62 or s_i < max(1, int(n_smp * 0.06))):
                                        f_col = _mix_colors(c_lt, c_dk, 0.82 if s_i < max(1, int(n_smp * 0.09)) else 0.70)
                                        f_op = max(0.05, min(1.0, base_a * l_alpha * 0.52))
                                    else:
                                        f_col = shade
                                        f_op = s_op
                                    out.append(
                                        f'<ellipse cx="{cx_s:.2f}" cy="{cy_s:.2f}" '
                                        f'rx="{rx_s:.2f}" ry="{ry_s:.2f}" '
                                        f'transform="rotate({math.degrees(ang_s):.2f} {cx_s:.2f} {cy_s:.2f})" '
                                        f'fill="{f_col.name()}" '
                                        f'fill-opacity="{f_op:.3f}"/>')
                        if svg_st:
                            dark_base = _foliage_lobe_color(st, -0.42, base_a, "shadow")
                            for sx, sy, rx_st, ry_st, ang_st, alpha_st in svg_st:
                                out.append(
                                    f'<ellipse cx="{sx:.2f}" cy="{sy:.2f}" '
                                    f'rx="{rx_st:.2f}" ry="{ry_st:.2f}" '
                                    f'transform="rotate({math.degrees(ang_st):.2f} {sx:.2f} {sy:.2f})" '
                                    f'fill="{dark_base.name()}" '
                                    f'fill-opacity="{max(0.02, min(0.42, alpha_st * 1.05)):.3f}"/>')
                        for cx, cy, rx, ry, ang, p_alpha, tone, layer, _sd, concave, bend in (f_geo["wisps"] if is_mineral else ()):
                            c_cloud = _analogous_cloud_color(bg_st, tone, p_alpha)
                            c_lobe = _foliage_lobe_color(st, tone, p_alpha, layer)
                            shade = _mix_colors(c_cloud, c_lobe, 0.28)
                            shade.setAlphaF(max(0.03, min(1.0, p_alpha * 0.92)))
                            d_str = _svg_compound_shape_d(concave, bend)
                            out.append(
                                f'<path d="{d_str}" '
                                f'transform="translate({cx:.2f} {cy:.2f}) '
                                f'rotate({math.degrees(ang):.2f}) '
                                f'scale({max(0.5, rx):.2f} {max(0.5, ry):.2f})" '
                                f'fill="{shade.name()}" '
                                f'fill-opacity="{shade.alphaF():.3f}"/>')
                    elif st.get("fluid") == "clouds":
                        geo = _tuft_geometry(
                            runs, st, width_px, zoom, "clouds")
                        for (cx, cy, rx, ry, angle, lobe_alpha,
                             tone, layer, _island) in geo["lobes"]:
                            shade = _cloud_lobe_color(
                                st, tone, lobe_alpha, layer)
                            out.append(
                                f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" '
                                f'rx="{rx:.2f}" ry="{ry:.2f}" '
                                f'transform="rotate('
                                f'{math.degrees(angle):.2f} '
                                f'{cx:.2f} {cy:.2f})" '
                                f'fill="{shade.name()}" '
                                f'fill-opacity="{shade.alphaF():.3f}"/>')
                    else:
                        geo = _background_cloud_geometry(
                            runs, st, width_px, zoom)
                        for (cx, cy, rx, ry, angle, cloud_alpha,
                             tone) in geo["clouds"]:
                            shade = _analogous_cloud_color(
                                st, tone, cloud_alpha)
                            out.append(
                                f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" '
                                f'rx="{rx:.2f}" ry="{ry:.2f}" '
                                f'transform="rotate('
                                f'{math.degrees(angle):.2f} '
                                f'{cx:.2f} {cy:.2f})" '
                                f'fill="{shade.name()}" '
                                f'fill-opacity="{shade.alphaF():.3f}"/>')
                    out.append("</g>")
                elif not contour_none:
                    # Fill, Gelatinous and Liquid export as before.
                    out.append(f"<g filter=\"url(#fluidBlur)\" opacity=\"{alpha:.3f}\">")
                    for run in runs:
                        if len(run) < 2:
                            continue
                        d = "M " + " L ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in run)
                        out.append(
                            f'<path d="{d}" stroke="{color}" '
                            f'stroke-width="{width_px:.2f}" '
                            f'stroke-opacity="{alpha:.3f}" fill="none" '
                            f'stroke-linecap="round" stroke-linejoin="round"/>')
                    out.append("</g>")

            out.append("</svg>")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(out))
            self.status.setText(f"Exported SVG: {path}")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _export_glb(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export GLB", "fluid.glb", "GLB (*.glb)")
        if not path:
            return
        try:
            doc = document(self.app, self.app.viewport.scene)
            strokes = doc.get("strokes", []) if isinstance(doc, dict) else []
            opacity = float(_CURRENT.get("glb_opacity", 1.0))
            if _write_glb(path, strokes, "sculpt", self.app.viewport, opacity):
                self.status.setText(f"Exported GLB (sculpt): {path}")
            else:
                self.status.setText("No strokes to export.")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")

    def _clear_all(self):
        if _APP is None:
            return
        doc = document(_APP, self.app.viewport.scene)
        doc["strokes"] = []
        _store(_APP, doc)
        _SELECTION["ids"] = set()
        self._refresh_stroke_browser()
        self.app.viewport.update()
        self.status.setText("Cleared all.")

    def refresh(self):
        self._refresh_stroke_browser()


def setup(app):
    global _APP
    _APP = app
    dlog(">>> setup: Fluid Painting")

    if not GEOM_OK:
        try:
            QMessageBox.critical(None, PLUGIN_NAME, f"numpy: {GEOM_ERR}")
        except Exception:
            pass
        return
    if not CORE_OK:
        try:
            QMessageBox.critical(None, PLUGIN_NAME, f"Core: {CORE_ERR}")
        except Exception:
            pass
        return

    if not TOOL_OK:
        dlog(f"WARNING: Tool base not found: {TOOL_ERR}")

    try:
        panel = FluidBrushPanel(app)
        dlog("Panel created OK")

        dock = None
        for attempt in [
            lambda: app.add_panel(PLUGIN_NAME, panel),
            lambda: app.add_panel(PLUGIN_NAME, panel, name="fluid_painting"),
        ]:
            try:
                dock = attempt()
                dlog("add_panel succeeded")
                break
            except Exception as e:
                dlog(f"add_panel attempt failed: {e}")

        if dock is None:
            raise RuntimeError("Could not create panel dock")

        try:
            app.add_menu_action(
                "Fluid Painting...",
                lambda: app.show_panel(dock),
                tip="Paint fluid-like strokes: smoke, fill, clouds, gelatinous, liquid, dust, foliage. Smoke, clouds, dust and foliage use analogous-tone background clouds.",
            )
        except Exception as e:
            dlog(f"add_menu_action failed (non-fatal): {e}")

        try:
            app.add_overlay(lambda vp, painter: _overlay(app, vp, painter))
        except Exception as e:
            dlog(f"add_overlay failed (non-fatal): {e}")

        try:
            app.on_document_changed(lambda *_: panel.refresh())
        except Exception as e:
            dlog(f"on_document_changed failed (non-fatal): {e}")

        panel.refresh()
        dlog(">>> setup SUCCESS")
    except Exception:
        tb = traceback.format_exc()
        dlog("SETUP CRASH:\n" + tb)
        try:
            QMessageBox.critical(None, PLUGIN_NAME,
                                 "Could not load the plugin.\n\n" + tb[:500])
        except Exception:
            pass
