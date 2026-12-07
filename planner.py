"""Path planning: browser canvas pixels -> paper millimetres.

Pure functions operating on plain dicts/lists so they serialise straight to
JSON for the web UI. Mirrors the pipeline we designed for the Swift app:
bounding box -> scale (or fit) -> aspect + centre -> mirror -> rotate -> offset
-> simplify, all in paper space (origin bottom-left, y up). The paper->robot
transform happens later in the executor via calibration.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

Point = Tuple[float, float]


def _polyline(stroke: Dict) -> List[Point]:
    pts = [(float(x), float(y)) for x, y in stroke.get("points", [])]
    if stroke.get("closed") and pts:
        pts = pts + [pts[0]]
    return pts


def _simplify(points: List[Point], min_dist: float) -> List[Point]:
    if len(points) <= 2:
        return points
    out = [points[0]]
    for p in points[1:-1]:
        lx, ly = out[-1]
        if math.hypot(p[0] - lx, p[1] - ly) >= min_dist:
            out.append(p)
    out.append(points[-1])
    return out


def plan(strokes: List[Dict], dims: Dict, min_segment_mm: float = 0.5) -> Dict:
    """Return a planned path dict ready for preview and execution."""
    paper_w = float(dims.get("paper_width_mm", 210))
    paper_h = float(dims.get("paper_height_mm", 297))

    result = {
        "strokes": [],            # list of polylines in paper mm (y up)
        "paper_width_mm": paper_w,
        "paper_height_mm": paper_h,
        "bbox": None,             # [minx, miny, maxx, maxy]
        "pen_down_mm": 0.0,
        "pen_up_mm": 0.0,
        "out_of_bounds": False,
        "start": None,
    }

    # Gather all input points (raw, before closing) for the bounding box.
    raw: List[Tuple[List[Point], bool]] = []
    all_in: List[Point] = []
    for s in strokes:
        pts = [(float(x), float(y)) for x, y in s.get("points", [])]
        if not pts:
            continue
        raw.append((pts, bool(s.get("closed"))))
        all_in.extend(pts)
    if not all_in:
        return result

    minx = min(p[0] for p in all_in)
    miny = min(p[1] for p in all_in)
    maxx = max(p[0] for p in all_in)
    maxy = max(p[1] for p in all_in)
    bw = max(maxx - minx, 1e-6)
    bh = max(maxy - miny, 1e-6)

    # Target box size (mm).
    if dims.get("fit_to_paper"):
        tw = max(paper_w - 2 * float(dims.get("offset_left_mm", 0)), 1e-6)
        th = max(paper_h - 2 * float(dims.get("offset_bottom_mm", 0)), 1e-6)
    else:
        tw = max(float(dims.get("width_mm", 50)), 1e-6)
        th = max(float(dims.get("height_mm", 50)), 1e-6)

    sx = tw / bw
    sy = th / bh
    if dims.get("maintain_aspect", True):
        sx = sy = min(sx, sy)

    draw_w = bw * sx
    draw_h = bh * sy
    pad_x = (tw - draw_w) / 2.0
    pad_y = (th - draw_h) / 2.0
    base_x = float(dims.get("offset_left_mm", 0)) + pad_x
    base_y = float(dims.get("offset_bottom_mm", 0)) + pad_y

    theta = math.radians(float(dims.get("rotation_deg", 0)))
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    cx, cy = draw_w / 2.0, draw_h / 2.0
    mirror_x = bool(dims.get("mirror_x"))
    mirror_y = bool(dims.get("mirror_y"))

    def transform(px: float, py: float) -> Point:
        nx = (px - minx) * sx
        ny = (maxy - py) * sy          # flip screen-down to paper-up
        if mirror_x:
            nx = draw_w - nx
        if mirror_y:
            ny = draw_h - ny
        dx, dy = nx - cx, ny - cy
        rx = dx * cos_t - dy * sin_t
        ry = dx * sin_t + dy * cos_t
        return (base_x + cx + rx, base_y + cy + ry)

    planned: List[List[Point]] = []
    for pts, closed in raw:
        mm = [transform(x, y) for x, y in pts]
        mm = _simplify(mm, min_segment_mm)
        if closed and mm:
            mm = mm + [mm[0]]
        if len(mm) < 2:
            mm = [mm[0], mm[0]] if mm else []
        if mm:
            planned.append(mm)

    # Bounding box + travel estimates.
    flat = [p for poly in planned for p in poly]
    if flat:
        result["bbox"] = [
            min(p[0] for p in flat),
            min(p[1] for p in flat),
            max(p[0] for p in flat),
            max(p[1] for p in flat),
        ]
        result["start"] = list(planned[0][0])

    pen_down = 0.0
    pen_up = 0.0
    prev_end = None
    for poly in planned:
        for (x0, y0), (x1, y1) in zip(poly, poly[1:]):
            pen_down += math.hypot(x1 - x0, y1 - y0)
        if prev_end is not None:
            pen_up += math.hypot(poly[0][0] - prev_end[0], poly[0][1] - prev_end[1])
        prev_end = poly[-1]

    result["strokes"] = [[list(p) for p in poly] for poly in planned]
    result["pen_down_mm"] = pen_down
    result["pen_up_mm"] = pen_up

    if result["bbox"]:
        eps = 1e-6
        b = result["bbox"]
        result["out_of_bounds"] = (
            b[0] < -eps or b[1] < -eps
            or b[2] > paper_w + eps or b[3] > paper_h + eps
        )
    return result
