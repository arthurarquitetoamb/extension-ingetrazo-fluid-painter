#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Fluid Painting — IngeTrazo plugin.

Illustrates fluid-like strokes on the viewport: smoke, fill, clouds,
gelatinous, liquid, dust, foliage.

Features:
- SVG export: blur filter + transparency.
- GLB export: fixed sculpt (volumetric) only + opacity/transparency option.
- Drop density: up to 10x concentration.
- Drop size: control from current to smaller.
- Paint selected face: internal strip subdivision by angle.
- Transform: Rotate, Scale, Copy, Mirror.
- Undo / Redo support.
"""

from __future__ import annotations

import math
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
)
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
    QFileDialog, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSlider,
    QSpinBox, QVBoxLayout, QWidget, QInputDialog,
)

PLUGIN_NAME = "Fluid Painting"
EPS = 1e-9
TAU = math.pi * 2.0

FLUIDS = {
    "smoke": {"color": "#b0b0b0", "color2": "#ffffff", "soft": 0.95,
              "alpha": 0.35, "jitter": 0.60, "profile": "soft", "size": 40,
              "depth": 0.0, "label": "Smoke"},
    "fill": {"color": "#f5f0e8", "color2": "#ffffff", "soft": 0.85,
             "alpha": 0.55, "jitter": 0.40, "profile": "soft", "size": 34,
             "depth": 0.0, "label": "Fill"},
    "clouds": {"color": "#e8f0f8", "color2": "#ffffff", "soft": 0.98,
               "alpha": 0.45, "jitter": 0.30, "profile": "soft", "size": 50,
               "depth": 0.0, "label": "Clouds"},
    "gelatinous": {"color": "#7ec8a0", "color2": "#b8e8d0", "soft": 0.70,
                   "alpha": 0.70, "jitter": 0.25, "profile": "tight", "size": 36,
                   "depth": 0.0, "label": "Gelatinous"},
    "liquid": {"color": "#2e86c1", "color2": "#85c1e9", "soft": 0.50,
               "alpha": 0.75, "jitter": 0.10, "profile": "tight", "size": 28,
               "depth": 0.0, "label": "Liquid"},
    "dust": {"color": "#c4a882", "color2": "#e8d8c0", "soft": 0.90,
             "alpha": 0.40, "jitter": 0.75, "profile": "soft", "size": 20,
             "depth": 0.0, "voids": True, "hairs": True, "label": "Dust"},
    "foliage": {"color": "#4caf50", "color2": "#81c784", "soft": 0.65,
                "alpha": 0.80, "jitter": 0.35, "profile": "even", "size": 24,
                "depth": 0.0, "voids": True, "hairs": True, "label": "Foliage"},
}

PROFILES = {
    "tight": {"core_drop": 0.86, "decay": 0.48, "steps": 9},
    "even": {"core_drop": 0.70, "decay": 0.58, "steps": 12},
    "soft": {"core_drop": 0.35, "decay": 0.67, "steps": 16},
}

_CURRENT = {
    "fluid": "smoke", "color": "#b0b0b0", "color2": "#ffffff",
    "soft": 0.95, "alpha": 0.35, "jitter": 0.60,
    "profile": "soft", "size": 40, "depth": 0.0, "voids": False, "hairs": False,
    "fill": False, "drops_mode": "add", "density": 0.5, "custom_color": False,
    "drop_scale": 1.0, "glb_opacity": 1.0,
    "strip_angle": 0, "strip_count": 6,
}

_CACHE = {"key": None, "doc": None}
_APP = None
_SHOW = {"visible": True}
_SELECTION = {"scene": None, "ids": set()}
_ERASER_MODE = {"partial": False}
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
    try:
        density = float(raw.get("density", 0.5))
    except (TypeError, ValueError):
        density = 0.5
    try:
        drop_scale = float(raw.get("drop_scale", 1.0))
    except (TypeError, ValueError):
        drop_scale = 1.0
    return {
        "id": str(raw.get("id") or uuid.uuid4().hex[:12]),
        "fluid": str(raw.get("fluid") or "smoke"),
        "c": str(raw.get("c") or "#b0b0b0"),
        "c2": str(raw.get("c2") or "#ffffff"),
        "w": max(1.0, min(200.0, width)),
        "p": pts,
        "soft": max(0.0, min(1.0, soft)),
        "a": max(0.05, min(1.0, alpha)),
        "jt": max(0.0, min(1.0, jitter)),
        "pf": str(raw.get("pf") or "soft"),
        "depth": max(0.0, min(1.0, depth)),
        "density": max(0.0, min(10.0, density)),
        "drop_scale": max(0.1, min(1.0, drop_scale)),
        "voids": bool(raw.get("voids", False)),
        "hairs": bool(raw.get("hairs", False)),
        "fill": bool(raw.get("fill", False)),
        "drops_mode": str(raw.get("drops_mode") or "add"),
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
            {
                "id": s["id"], "fluid": s["fluid"], "c": s["c"], "c2": s["c2"],
                "w": round(s["w"], 1),
                "p": [[round(x, 4), round(y, 4), round(z, 4)] for x, y, z in s["p"]],
                "soft": round(s["soft"], 3), "a": round(s["a"], 3),
                "jt": round(s["jt"], 3), "pf": s["pf"],
                "depth": round(s.get("depth", 0.0), 3),
                "density": round(s.get("density", 0.5), 3),
                "drop_scale": round(s.get("drop_scale", 1.0), 3),
                "voids": bool(s.get("voids", False)),
                "hairs": bool(s.get("hairs", False)),
                "fill": bool(s.get("fill", False)),
                "drops_mode": str(s.get("drops_mode", "add")),
                "normal": None if s["normal"] is None else [round(v, 6) for v in s["normal"]],
            }
            for s in doc["strokes"]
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


def _dry_drop_shapes(runs, color, width, alpha, seed,
                     density=0.5, scale=1.0, drop_scale=1.0):
    import random
    base = QColor(color)
    rng = random.Random((int(seed) ^ 0x5EED) & 0x7FFFFFFF)
    density = max(0.0, min(10.0, float(density)))
    skip = max(0.0, 0.80 - density * 0.08)
    spacing = max(2.0, width * (0.55 - density * 0.05))
    shapes = []
    for run in runs:
        if len(run) < 2:
            continue
        segments = []
        total = 0.0
        for a, b in zip(run, run[1:]):
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            if length <= 1e-6:
                continue
            segments.append((a, b, length, total))
            total += length
        if total < 2.0 or not segments:
            continue
        count = int(total / spacing) + 1
        for _ in range(count):
            if rng.random() < skip:
                continue
            dist = rng.random() * total
            seg = segments[-1]
            for item in segments:
                if item[3] + item[2] >= dist:
                    seg = item
                    break
            a, b, length, start = seg
            t = (dist - start) / length
            px = a[0] + (b[0] - a[0]) * t
            py = a[1] + (b[1] - a[1]) * t
            nx = -(b[1] - a[1]) / length
            ny = (b[0] - a[0]) / length
            off = rng.gauss(0.0, width * 0.30)
            radius = width * rng.uniform(0.010, 0.045) * scale * drop_scale
            if rng.random() < 0.10:
                radius *= rng.uniform(1.4, 2.0)
            radius = max(0.35, radius)
            if rng.random() < 0.45:
                shade = base.lighter(int(rng.uniform(88, 128)))
            else:
                shade = base.darker(int(rng.uniform(100, 140)))
            shade.setAlphaF(max(0.03, min(1.0, alpha * rng.uniform(0.45, 1.0))))
            cx = px + nx * off
            cy = py + ny * off
            angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            shapes.append((cx, cy, radius * 1.55, radius * 0.85, angle, shade))
            for _k in range(rng.randint(0, 2)):
                srad = radius * rng.uniform(0.18, 0.42)
                sang = rng.uniform(0.0, TAU)
                sdist = radius * rng.uniform(1.4, 3.0)
                speck = QColor(shade)
                speck.setAlphaF(shade.alphaF() * rng.uniform(0.4, 0.85))
                shapes.append((cx + math.cos(sang) * sdist,
                               cy + math.sin(sang) * sdist,
                               srad, srad, 0.0, speck))
    return shapes


def _paint_dry_drops(painter, runs, color, width, alpha, seed, density=0.5, drop_scale=1.0):
    painter.setPen(Qt.NoPen)
    for cx, cy, rx, ry, angle, shade in _dry_drop_shapes(
            runs, color, width, alpha, seed, density, drop_scale=drop_scale):
        painter.setBrush(QBrush(shade))
        painter.save()
        painter.translate(cx, cy)
        if angle:
            painter.rotate(angle)
        painter.drawEllipse(QPointF(0.0, 0.0), rx, ry)
        painter.restore()
    painter.setBrush(Qt.NoBrush)


def _hair_width(width, strand):
    return max(0.4, width * (0.055 - strand * 0.012))


def _hair_strands(runs, width, seed, count=3):
    import random
    out = []
    for strand in range(count):
        rng = random.Random(seed + 977 + strand * 131)
        for run in runs:
            if len(run) < 2:
                continue
            pts = []
            for px, py, _front in run:
                off = rng.gauss(0.0, width * 0.22)
                pts.append((px + off, py + off * 0.4))
            out.append((strand, pts))
    return out


def _paint_hairs(painter, strands, color, width, alpha, only=None):
    for strand, pts in strands:
        if only is not None and strand not in only:
            continue
        hair_color = QColor(color)
        hair_color.setAlphaF(max(0.02, alpha * (0.34 - strand * 0.08)))
        pen = QPen(hair_color, _hair_width(width, strand))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(QPolygonF([QPointF(p[0], p[1]) for p in pts]))


def _paint_body(painter, pts, stroke):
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

    if stroke.get("fill"):
        fill_color = QColor(color)
        fill_color.setAlphaF(max(0.0, min(1.0, alpha * 0.6)))
        painter.setBrush(QBrush(fill_color))
        painter.setPen(Qt.NoPen)
        for run in runs:
            if len(run) >= 3:
                poly = QPolygonF([QPointF(p[0], p[1]) for p in run])
                painter.drawPolygon(poly)
        painter.setBrush(Qt.NoBrush)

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


def _stroke_body_path(runs, width):
    from PySide6.QtGui import QPainterPath, QPainterPathStroker
    path = QPainterPath()
    for run in runs:
        if len(run) >= 2:
            poly = QPolygonF([QPointF(p[0], p[1]) for p in run])
            stroker = QPainterPathStroker()
            stroker.setWidth(max(1.0, width))
            stroker.setCapStyle(Qt.RoundCap)
            stroker.setJoinStyle(Qt.RoundJoin)
            path.addPath(stroker.createStroke(QPainterPath(poly)))
        elif len(run) == 1:
            path.addEllipse(QPointF(run[0][0], run[0][1]), width / 2.0, width / 2.0)
    return path


def _paint_body_clipped(painter, pts, stroke, runs, shapes, strands, mode):
    from PySide6.QtGui import QPainterPath, QPainterPathStroker
    width = float(stroke.get("w", 30))
    body = _stroke_body_path(runs, width)
    holes = QPainterPath()
    for cx, cy, rx, ry, _angle, _shade in shapes:
        holes.addEllipse(QPointF(cx, cy), rx, ry)
    for strand, hpts in strands:
        if mode == "both" and strand == 0:
            continue
        poly = QPolygonF([QPointF(p[0], p[1]) for p in hpts])
        stroker = QPainterPathStroker()
        stroker.setWidth(_hair_width(width, strand))
        stroker.setCapStyle(Qt.RoundCap)
        holes.addPath(stroker.createStroke(QPainterPath(poly)))
    clip = body.subtracted(holes)
    painter.save()
    painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
    _paint_body(painter, pts, stroke)
    painter.restore()


def _paint_body_cut(painter, pts, stroke, runs, voids, hairs, mode, density, drop_scale=1.0):
    width = float(stroke.get("w", 30))
    alpha = float(stroke.get("a", 0.5))
    color = str(stroke.get("c", "#b0b0b0"))
    seed = _hash_text(stroke.get("id", "draft"))
    shapes = []
    if voids and mode in ("subtract", "both"):
        shapes = _dry_drop_shapes(runs, color, width, alpha, seed, density, drop_scale=drop_scale)
    strands = _hair_strands(runs, width, seed) if hairs else []

    xs = [p[0] for run in runs for p in run]
    ys = [p[1] for run in runs for p in run]
    pad = max(width * 2.0, 24.0)
    left = min(xs) - pad
    top = min(ys) - pad
    right = max(xs) + pad
    bottom = max(ys) + pad
    pw = max(1, int(math.ceil(right - left)))
    ph = max(1, int(math.ceil(bottom - top)))

    if pw * ph > 16000000:
        _paint_body_clipped(painter, pts, stroke, runs, shapes, strands, mode)
        return

    layer = QImage(pw, ph, QImage.Format.Format_ARGB32_Premultiplied)
    layer.fill(0)
    lp = QPainter(layer)
    lp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    lp.translate(-left, -top)
    _paint_body(lp, pts, stroke)

    lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
    lp.setPen(Qt.NoPen)
    lp.setBrush(QColor(0, 0, 0, 255))
    for cx, cy, rx, ry, angle, _shade in shapes:
        lp.save()
        lp.translate(cx, cy)
        if angle:
            lp.rotate(angle)
        lp.drawEllipse(QPointF(0.0, 0.0), rx, ry)
        lp.restore()

    for strand, hpts in strands:
        if mode == "both" and strand == 0:
            continue
        pen = QPen(QColor(0, 0, 0, 255), _hair_width(width, strand))
        pen.setCapStyle(Qt.RoundCap)
        lp.setPen(pen)
        lp.setBrush(Qt.NoBrush)
        lp.drawPolyline(QPolygonF([QPointF(p[0], p[1]) for p in hpts]))
    lp.end()
    painter.drawImage(QPointF(left, top), layer)


def _paint_fluid_stroke(painter, pts, stroke, selected=False):
    if not pts:
        return
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    runs = _runs(pts)
    if not runs:
        return

    width = float(stroke.get("w", 30))
    alpha = float(stroke.get("a", 0.5))
    color = str(stroke.get("c", "#b0b0b0"))
    seed = _hash_text(stroke.get("id", "draft"))
    voids = bool(stroke.get("voids"))
    hairs = bool(stroke.get("hairs"))
    mode = str(stroke.get("drops_mode", "add"))
    density = float(stroke.get("density", 0.5))
    drop_scale = float(stroke.get("drop_scale", 1.0))
    subtract = mode in ("subtract", "both") and (voids or hairs)

    if subtract:
        _paint_body_cut(painter, pts, stroke, runs,
                        voids, hairs, mode, density, drop_scale)
    else:
        _paint_body(painter, pts, stroke)

    if voids and mode in ("add", "both"):
        _paint_dry_drops(painter, runs, color, width, alpha,
                         seed + (777 if subtract else 0), density, drop_scale)

    if hairs and mode in ("add", "both"):
        strands = _hair_strands(runs, width, seed)
        _paint_hairs(painter, strands, color, width, alpha,
                     only={0} if mode == "both" else None)

    if selected:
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
        _paint_fluid_stroke(painter, pts, st, selected=(st["id"] in selected_ids))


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
            reach = max(10.0, float(st.get("w", 30)) * 0.5)
            if d <= reach and d < best_d:
                best, best_d = st["id"], d
    return best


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


def _partial_erase_stroke(stroke, viewport, erase_path):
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
            if math.hypot(mid_x - ex, mid_y - ey) < 15.0:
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
        pieces.append(replacement)

    return pieces, True


# ---------------------------------------------------------------------------
# Face plane -> 2D helpers for internal strip generation
# ---------------------------------------------------------------------------
def _face_plane_basis(pts3):
    if len(pts3) < 3:
        return None
    nx = ny = nz = 0.0
    n = len(pts3)
    for i in range(n):
        a = pts3[i]
        b = pts3[(i + 1) % n]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    if ln < 1e-12:
        e1 = (pts3[1][0] - pts3[0][0], pts3[1][1] - pts3[0][1], pts3[1][2] - pts3[0][2])
        e2 = (pts3[2][0] - pts3[0][0], pts3[2][1] - pts3[0][1], pts3[2][2] - pts3[0][2])
        cx = e1[1] * e2[2] - e1[2] * e2[1]
        cy = e1[2] * e2[0] - e1[0] * e2[2]
        cz = e1[0] * e2[1] - e1[1] * e2[0]
        ln = math.sqrt(cx * cx + cy * cy + cz * cz)
        if ln < 1e-12:
            return None
        nx, ny, nz = cx / ln, cy / ln, cz / ln
    else:
        nx, ny, nz = nx / ln, ny / ln, nz / ln
    normal = (nx, ny, nz)
    cx = sum(p[0] for p in pts3) / len(pts3)
    cy = sum(p[1] for p in pts3) / len(pts3)
    cz = sum(p[2] for p in pts3) / len(pts3)
    origin = (cx, cy, cz)
    e0 = (pts3[1][0] - pts3[0][0], pts3[1][1] - pts3[0][1], pts3[1][2] - pts3[0][2])
    dot = e0[0] * nx + e0[1] * ny + e0[2] * nz
    ux, uy, uz = e0[0] - dot * nx, e0[1] - dot * ny, e0[2] - dot * nz
    lu = math.sqrt(ux * ux + uy * uy + uz * uz)
    if lu < 1e-12:
        if abs(nx) < 0.9:
            ux, uy, uz = 1.0, 0.0, 0.0
        else:
            ux, uy, uz = 0.0, 1.0, 0.0
        dot = ux * nx + uy * ny + uz * nz
        ux, uy, uz = ux - dot * nx, uy - dot * ny, uz - dot * nz
        lu = math.sqrt(ux * ux + uy * uy + uz * uz)
    ux, uy, uz = ux / lu, uy / lu, uz / lu
    u = (ux, uy, uz)
    vx = ny * uz - nz * uy
    vy = nz * ux - nx * uz
    vz = nx * uy - ny * ux
    v = (vx, vy, vz)
    return origin, u, v, normal


def _to_2d(pts3, basis):
    origin, u, v, _n = basis
    out = []
    for p in pts3:
        dx = p[0] - origin[0]
        dy = p[1] - origin[1]
        dz = p[2] - origin[2]
        x = dx * u[0] + dy * u[1] + dz * u[2]
        y = dx * v[0] + dy * v[1] + dz * v[2]
        out.append((x, y))
    return out


def _to_3d(pts2, basis):
    origin, u, v, _n = basis
    out = []
    for (x, y) in pts2:
        px = origin[0] + x * u[0] + y * v[0]
        py = origin[1] + x * u[1] + y * v[1]
        pz = origin[2] + x * u[2] + y * v[2]
        out.append((px, py, pz))
    return out


def _rotate_2d(points, angle_deg):
    rad = math.radians(angle_deg)
    c = math.cos(rad)
    s = math.sin(rad)
    out = []
    for (x, y) in points:
        out.append((x * c - y * s, x * s + y * c))
    return out


def _polygon_strips_2d(poly2d, angle_deg, count):
    """Generate strips at given angle. Returns list of ((x1,y1),(x2,y2))."""
    if len(poly2d) < 3:
        return []
    rot_poly = _rotate_2d(poly2d, -angle_deg)
    xs = [p[0] for p in rot_poly]
    ys = [p[1] for p in rot_poly]
    min_y, max_y = min(ys), max(ys)
    segs_rot = []
    n = len(rot_poly)
    for i in range(1, count + 1):
        y = min_y + (max_y - min_y) * i / (count + 1)
        xs_int = []
        for j in range(n):
            a = rot_poly[j]
            b = rot_poly[(j + 1) % n]
            if (a[1] <= y < b[1]) or (b[1] <= y < a[1]):
                if abs(b[1] - a[1]) < 1e-12:
                    continue
                t = (y - a[1]) / (b[1] - a[1])
                x = a[0] + t * (b[0] - a[0])
                xs_int.append(x)
        xs_int.sort()
        for k in range(0, len(xs_int) - 1, 2):
            segs_rot.append(((xs_int[k], y), (xs_int[k + 1], y)))
    segs = []
    for (a, b) in segs_rot:
        ra = _rotate_2d([a], angle_deg)[0]
        rb = _rotate_2d([b], angle_deg)[0]
        segs.append((ra, rb))
    return segs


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
                fluid = _CURRENT["fluid"]
                stroke = {
                    "id": sid or uuid.uuid4().hex[:12],
                    "fluid": fluid,
                    "c": _CURRENT["color"],
                    "c2": _CURRENT["color2"],
                    "w": float(_CURRENT["size"]),
                    "p": [(float(p.x()), float(p.y()), float(p.z())) for p in points],
                    "soft": _CURRENT["soft"],
                    "a": _CURRENT["alpha"],
                    "jt": _CURRENT["jitter"],
                    "pf": _CURRENT["profile"],
                    "normal": (float(normal.x()), float(normal.y()),
                               float(normal.z())) if normal and normal.length() > 1e-9 else None,
                    "depth": float(_CURRENT.get("depth", 0.0)),
                    "voids": bool(_CURRENT.get("voids", False)),
                    "hairs": bool(_CURRENT.get("hairs", False)),
                    "fill": bool(_CURRENT.get("fill", False)),
                    "drops_mode": str(_CURRENT.get("drops_mode", "add")),
                    "density": float(_CURRENT.get("density", 0.5)),
                    "drop_scale": float(_CURRENT.get("drop_scale", 1.0)),
                }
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
            stroke = {
                "id": self._stroke_id or "draft",
                "fluid": _CURRENT["fluid"],
                "c": _CURRENT["color"],
                "c2": _CURRENT["color2"],
                "w": float(_CURRENT["size"]),
                "p": [(p.x(), p.y(), p.z()) for p in points],
                "soft": _CURRENT["soft"],
                "a": _CURRENT["alpha"],
                "jt": _CURRENT["jitter"],
                "pf": _CURRENT["profile"],
                "depth": float(_CURRENT.get("depth", 0.0)),
                "voids": bool(_CURRENT.get("voids", False)),
                "hairs": bool(_CURRENT.get("hairs", False)),
                "fill": bool(_CURRENT.get("fill", False)),
                "drops_mode": str(_CURRENT.get("drops_mode", "add")),
                "density": float(_CURRENT.get("density", 0.5)),
                "drop_scale": float(_CURRENT.get("drop_scale", 1.0)),
            }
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
                        st["p"] = [(x + delta.x(), y + delta.y(), z + delta.z())
                                   for x, y, z in st["p"]]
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
                _paint_fluid_stroke(painter, proj, st, selected=True)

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
                pen = QPen(red, 30.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if len(self._path) == 1:
                    painter.drawEllipse(QPointF(*self._path[0]), 15.0, 15.0)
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
            found = _pick(ctx.viewport, strokes, ctx.screen.x(), ctx.screen.y())
            if found is not None:
                self._doomed.add(found)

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
            "\u2022 Smoke, Fill, Clouds<br>"
            "\u2022 Gelatinous, Liquid, Dust, Foliage<br><br>"
            "Press, drag and release to create a stroke.")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.RichText)
        form.addRow(hint)

        self.fluid_combo = QComboBox()
        for key, preset in FLUIDS.items():
            self.fluid_combo.addItem(preset["label"], key)
        self.fluid_combo.currentIndexChanged.connect(self._on_fluid_changed)
        form.addRow("Fluid", self.fluid_combo)

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Color:"))
        self.color_btn = QPushButton("Choose color")
        self.color_btn.clicked.connect(self._pick_color)
        color_row.addWidget(self.color_btn)
        self.color_preview = QLabel()
        self.color_preview.setFixedWidth(30)
        self.color_preview.setStyleSheet("background-color: #b0b0b0; border: 1px solid #888;")
        color_row.addWidget(self.color_preview)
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
        form.addRow("Tools", tools_row)

        self.partial_erase = QCheckBox("Partial eraser")
        self.partial_erase.setToolTip("Cuts only the swept segment")
        self.partial_erase.toggled.connect(lambda on: _ERASER_MODE.update(partial=bool(on)))
        form.addRow(self.partial_erase)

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

        voids_row = QHBoxLayout()
        self.voids_cb = QCheckBox("Dry drops")
        self.voids_cb.setToolTip("Sparse, nearly-dry spatter spread across the brush body.")
        self.voids_cb.toggled.connect(lambda on: _CURRENT.update(voids=bool(on)))
        voids_row.addWidget(self.voids_cb)
        self.hairs_cb = QCheckBox("Hairs")
        self.hairs_cb.setToolTip("Add hairs/fur.")
        self.hairs_cb.toggled.connect(lambda on: _CURRENT.update(hairs=bool(on)))
        voids_row.addWidget(self.hairs_cb)
        form.addRow("Dry drops / Hairs", voids_row)

        self.drops_mode_combo = QComboBox()
        for label, key in (("Add (specks)", "add"),
                           ("Subtract (holes)", "subtract"),
                           ("Both", "both")):
            self.drops_mode_combo.addItem(label, key)
        self.drops_mode_combo.currentIndexChanged.connect(self._on_drops_mode)
        self.voids_cb.toggled.connect(self.drops_mode_combo.setEnabled)
        self.drops_mode_combo.setEnabled(self.voids_cb.isChecked())
        form.addRow("Drops / Hairs mode", self.drops_mode_combo)

        self.density_slider = QSlider(Qt.Orientation.Horizontal)
        self.density_slider.setRange(0, 1000)
        self.density_slider.setValue(150)
        self.density_slider.setToolTip("Dry-drop concentration: 0=sparse, 1000=10x dense.")
        self.density_slider.valueChanged.connect(self._on_density)
        self.voids_cb.toggled.connect(self.density_slider.setEnabled)
        self.density_slider.setEnabled(self.voids_cb.isChecked())
        form.addRow("Drop density", self.density_slider)

        self.drop_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.drop_size_slider.setRange(10, 100)
        self.drop_size_slider.setValue(100)
        self.drop_size_slider.setToolTip("Drop size: 100=current, 10=smaller.")
        self.drop_size_slider.valueChanged.connect(self._on_drop_size)
        self.voids_cb.toggled.connect(self.drop_size_slider.setEnabled)
        self.drop_size_slider.setEnabled(self.voids_cb.isChecked())
        form.addRow("Drop size", self.drop_size_slider)

        self.fill_cb = QCheckBox("Fill interior")
        self.fill_cb.setToolTip("Fill the interior of painted faces.")
        self.fill_cb.toggled.connect(lambda on: _CURRENT.update(fill=bool(on)))
        form.addRow(self.fill_cb)

        # ---- Paint selected face controls ----
        strip_row = QHBoxLayout()
        strip_row.addWidget(QLabel("Strip angle:"))
        self.strip_angle_slider = QSlider(Qt.Orientation.Horizontal)
        self.strip_angle_slider.setRange(0, 180)
        self.strip_angle_slider.setValue(0)
        self.strip_angle_slider.setToolTip("Angle of the strips in degrees.")
        self.strip_angle_slider.valueChanged.connect(self._on_strip_angle)
        strip_row.addWidget(self.strip_angle_slider)
        self.strip_angle_label = QLabel("0°")
        self.strip_angle_label.setFixedWidth(36)
        strip_row.addWidget(self.strip_angle_label)
        strip_row.addWidget(QLabel("Count:"))
        self.strip_count_slider = QSlider(Qt.Orientation.Horizontal)
        self.strip_count_slider.setRange(2, 40)
        self.strip_count_slider.setValue(6)
        self.strip_count_slider.valueChanged.connect(self._on_strip_count)
        strip_row.addWidget(self.strip_count_slider)
        form.addRow("Paint face strips", strip_row)

        self.paint_selected_btn = QPushButton("Paint selected face")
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

    def _on_fluid_changed(self, index):
        key = self.fluid_combo.currentData()
        preset = FLUIDS.get(key, FLUIDS["smoke"])
        _CURRENT["fluid"] = key
        if not _CURRENT.get("custom_color", False):
            _CURRENT["color"] = preset["color"]
        _CURRENT["color2"] = preset["color2"]
        _CURRENT["soft"] = preset["soft"]
        _CURRENT["alpha"] = preset["alpha"]
        _CURRENT["jitter"] = preset["jitter"]
        _CURRENT["profile"] = preset["profile"]
        _CURRENT["size"] = preset["size"]
        _CURRENT["depth"] = float(preset.get("depth", 0.0))
        _CURRENT["voids"] = bool(preset.get("voids", False))
        _CURRENT["hairs"] = bool(preset.get("hairs", False))

        self.size_slider.setValue(preset["size"])
        self.soft_slider.setValue(int(preset["soft"] * 100))
        self.alpha_slider.setValue(int(preset["alpha"] * 100))
        self.jitter_slider.setValue(int(preset["jitter"] * 100))
        self.depth_slider.setValue(int(_CURRENT["depth"] * 100))
        self.voids_cb.setChecked(_CURRENT["voids"])
        self.hairs_cb.setChecked(_CURRENT["hairs"])

        for i in range(self.profile_combo.count()):
            if self.profile_combo.itemData(i) == preset["profile"]:
                self.profile_combo.setCurrentIndex(i)
                break

        self._update_color_preview()
        self.status.setText(f"Fluid: {preset['label']}")

    def _pick_color(self):
        current = QColor(_CURRENT["color"])
        color = QColorDialog.getColor(current, self, "Choose fluid color")
        if color.isValid():
            _CURRENT["color"] = color.name()
            _CURRENT["custom_color"] = True
            self._update_color_preview()
            self.status.setText(f"Custom color: {color.name()}")

    def _update_color_preview(self):
        self.color_preview.setStyleSheet(
            f"background-color: {_CURRENT['color']}; border: 1px solid #888;")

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

    def _undo(self):
        scene = self.app.viewport.scene
        if undo_last(self.app, scene):
            self.app.viewport.update()
            self.status.setText("Undo.")
        else:
            self.status.setText("Nothing to undo.")

    def _redo(self):
        scene = self.app.viewport.scene
        if redo_last(self.app, scene):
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
                new_pts = []
                for x, y, z in st["p"]:
                    dx, dy = x - cx, y - cy
                    nx = cx + dx * cos_a - dy * sin_a
                    ny = cy + dx * sin_a + dy * cos_a
                    new_pts.append((nx, ny, z))
                st["p"] = new_pts
            _store(_APP, doc)
            self.app.viewport.update()
            self.status.setText(f"Rotated {angle}°.")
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
                new_pts = []
                for x, y, z in st["p"]:
                    nx = cx + (x - cx) * factor
                    ny = cy + (y - cy) * factor
                    nz = cz + (z - cz) * factor
                    new_pts.append((nx, ny, nz))
                st["p"] = new_pts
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
                ns["p"] = [(x + val, y + val, z) for x, y, z in st["p"]]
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
                new_pts = []
                for x, y, z in st["p"]:
                    if axis == "X":
                        new_pts.append((2 * cx - x, y, z))
                    elif axis == "Y":
                        new_pts.append((x, 2 * cy - y, z))
                    else:
                        new_pts.append((x, y, 2 * cz - z))
                st["p"] = new_pts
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

    def _on_drops_mode(self, index):
        _CURRENT["drops_mode"] = self.drops_mode_combo.currentData()

    def _on_density(self, value):
        _CURRENT["density"] = value / 100.0

    def _on_drop_size(self, value):
        _CURRENT["drop_scale"] = value / 100.0

    def _on_glb_opacity(self, value):
        _CURRENT["glb_opacity"] = value / 100.0

    def _on_profile(self, index):
        _CURRENT["profile"] = self.profile_combo.currentData()

    def _on_strip_angle(self, value):
        _CURRENT["strip_angle"] = value
        self.strip_angle_label.setText(f"{value}°")

    def _on_strip_count(self, value):
        _CURRENT["strip_count"] = value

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

            face, mx = faces[0]
            loop_pts = _face_loop(face)
            if not loop_pts:
                self.status.setText("Could not extract points from selected face.")
                return

            if mx is not None:
                transformed = []
                for (x, y, z) in loop_pts:
                    try:
                        from PySide6.QtGui import QVector3D
                        v = mx.map(QVector3D(x, y, z))
                        transformed.append((float(v.x()), float(v.y()), float(v.z())))
                    except Exception:
                        transformed.append((x, y, z))
                loop_pts = transformed

            if len(loop_pts) < 3:
                self.status.setText("Face has fewer than 3 vertices.")
                return

            basis = _face_plane_basis(loop_pts)
            if basis is None:
                self.status.setText("Could not compute face plane.")
                return

            poly2d = _to_2d(loop_pts, basis)

            angle = int(_CURRENT.get("strip_angle", 0))
            count = int(_CURRENT.get("strip_count", 6))
            segs2d = _polygon_strips_2d(poly2d, angle, count)

            if not segs2d:
                self.status.setText("No strips generated.")
                return

            _CURRENT.setdefault("custom_color", False)
            doc = document(self.app, scene)
            n_created = 0
            for (a2, b2) in segs2d:
                pts3 = _to_3d([a2, b2], basis)
                sid = uuid.uuid4().hex[:12]
                stroke = {
                    "id": sid,
                    "fluid": _CURRENT.get("fluid", "smoke"),
                    "c": _CURRENT.get("color", "#b0b0b0"),
                    "c2": _CURRENT.get("color2", "#ffffff"),
                    "w": float(_CURRENT.get("size", 40)),
                    "p": [(float(p[0]), float(p[1]), float(p[2])) for p in pts3],
                    "soft": _CURRENT.get("soft", 0.9),
                    "a": _CURRENT.get("alpha", 0.5),
                    "jt": _CURRENT.get("jitter", 0.3),
                    "pf": _CURRENT.get("profile", "soft"),
                    "depth": float(_CURRENT.get("depth", 0.0)),
                    "voids": bool(_CURRENT.get("voids", False)),
                    "hairs": bool(_CURRENT.get("hairs", False)),
                    "fill": bool(_CURRENT.get("fill", False)),
                    "drops_mode": str(_CURRENT.get("drops_mode", "add")),
                    "density": float(_CURRENT.get("density", 0.5)),
                    "drop_scale": float(_CURRENT.get("drop_scale", 1.0)),
                }
                doc["strokes"].append(stroke)
                n_created += 1

            _store(self.app, doc)

            try:
                key = getattr(self.app, "key", "fluid_painting")
                pd = getattr(scene, "plugin_data", None)
                if not isinstance(pd, dict):
                    pd = {}
                pd[key] = {"version": 1, "strokes": [
                    {
                        "id": s["id"], "fluid": s["fluid"], "c": s["c"], "c2": s["c2"],
                        "w": round(s["w"], 1),
                        "p": [[round(x, 4), round(y, 4), round(z, 4)] for x, y, z in s["p"]],
                        "soft": round(s["soft"], 3), "a": round(s["a"], 3),
                        "jt": round(s["jt"], 3), "pf": s["pf"],
                        "depth": round(s.get("depth", 0.0), 3),
                        "density": round(s.get("density", 0.5), 3),
                        "drop_scale": round(s.get("drop_scale", 1.0), 3),
                        "voids": bool(s.get("voids", False)),
                        "hairs": bool(s.get("hairs", False)),
                        "fill": bool(s.get("fill", False)),
                        "drops_mode": str(s.get("drops_mode", "add")),
                        "normal": None,
                    }
                    for s in doc["strokes"]
                ]}
                scene.plugin_data = pd
            except Exception as e:
                dlog(f"plugin_data sync failed: {e}")

            _CACHE["key"] = None
            _CACHE["doc"] = None

            verify = document(self.app, scene)
            n = len(verify.get("strokes", [])) if isinstance(verify, dict) else 0
            self.status.setText(
                f"Painted selected face: {n_created} strips (angle {angle}°), total strokes={n}")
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
                    _paint_fluid_stroke(painter, pts, st,
                                       selected=(st.get("id") in (_SELECTION.get("ids", set()) if _SELECTION.get("scene") == id(scene) else set())))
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
                color = st.get("c", "#b0b0b0")
                width_px = max(0.5, float(st.get("w", 30)))
                alpha = float(st.get("a", 0.5))
                voids = bool(st.get("voids"))
                mode = str(st.get("drops_mode", "add"))
                subtract = voids and mode in ("subtract", "both")
                seed = _hash_text(st.get("id", "draft"))
                drop_scale = float(st.get("drop_scale", 1.0))

                mask_shapes = []
                speck_shapes = []
                if voids and subtract:
                    mask_shapes = _dry_drop_shapes(
                        runs, color, width_px, alpha, seed, drop_scale=drop_scale)
                if voids and mode in ("add", "both"):
                    speck_shapes = _dry_drop_shapes(
                        runs, color, width_px, alpha,
                        seed + (777 if subtract else 0), drop_scale=drop_scale)

                mask_attr = ""
                if mask_shapes:
                    mask_id = f"fdmask{index}"
                    out.append(
                        f'<mask id="{mask_id}" maskUnits="userSpaceOnUse" '
                        f'x="0" y="0" width="{w}" height="{h}">')
                    out.append(
                        f'<rect x="0" y="0" width="{w}" height="{h}" fill="white"/>')
                    for cx, cy, rx, ry, angle, _shade in mask_shapes:
                        tr = (f' transform="rotate({angle:.2f} {cx:.2f} {cy:.2f})"'
                              if angle else "")
                        out.append(
                            f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" '
                            f'rx="{rx:.2f}" ry="{ry:.2f}"{tr} fill="black"/>')
                    out.append("</mask>")
                    mask_attr = f' mask="url(#{mask_id})"'

                out.append(f"<g{mask_attr} filter=\"url(#fluidBlur)\" opacity=\"{alpha:.3f}\">")
                for run in runs:
                    if len(run) < 2:
                        continue
                    d = "M " + " L ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in run)
                    if st.get("fill"):
                        out.append(
                            f'<path d="{d} Z" fill="{color}" '
                            f'fill-opacity="{alpha * 0.6:.3f}" stroke="none"/>')
                    out.append(
                        f'<path d="{d}" stroke="{color}" '
                        f'stroke-width="{width_px:.2f}" '
                        f'stroke-opacity="{alpha:.3f}" fill="none" '
                        f'stroke-linecap="round" stroke-linejoin="round"/>')
                out.append("</g>")

                for cx, cy, rx, ry, angle, shade in speck_shapes:
                    tr = (f' transform="rotate({angle:.2f} {cx:.2f} {cy:.2f})"'
                          if angle else "")
                    out.append(
                        f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" '
                        f'rx="{rx:.2f}" ry="{ry:.2f}"{tr} '
                        f'fill="{shade.name()}" '
                        f'fill-opacity="{shade.alphaF():.3f}"/>')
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
        self.app.viewport.update()
        self.status.setText("Cleared all.")

    def refresh(self):
        pass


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
                tip="Paint fluid-like strokes: smoke, fill, clouds, gelatinous, liquid, dust, foliage.",
            )
        except Exception as e:
            dlog(f"add_menu_action failed (non-fatal): {e}")

        try:
            app.add_overlay(lambda vp, painter: _overlay(app, vp, painter))
        except Exception as e:
            dlog(f"add_overlay failed (non-fatal): {e}")

        try:
            app.on_document_changed(lambda *_: None)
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