# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT

import json
import math
import subprocess
from pathlib import Path

try:
    from edit_geometry_v02 import check_saved
except ImportError:
    from tools.edit_geometry_v02 import check_saved

_REGION = "r{c1[c4,c2],c2[c1,c3],c3[c2,c4],c4[c3,c1]}"
_FILLET_EDGES = [
    "E{F2:side(c1[c4,c2])|F2:side(c2[c1,c3])}",
    "E{F2:side(c1[c4,c2])|F2:side(c4[c3,c1])}",
    "E{F2:side(c2[c1,c3])|F2:side(c3[c2,c4])}",
    "E{F2:side(c3[c2,c4])|F2:side(c4[c3,c1])}",
]
_ALLOWED_KEYS = {"id", "op", "width", "height", "thickness", "fillet", "holes"}
_REQUIRED_KEYS = {"id", "op", "width", "height", "thickness"}


def _is_num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def validate_plate(step):
    if not isinstance(step, dict):
        raise ValueError("step must be a dict")
    keys = set(step)
    if not _REQUIRED_KEYS <= keys or not keys <= _ALLOWED_KEYS:
        raise ValueError("missing required fields or unknown fields in step")
    if step["op"] != "plate" or not isinstance(step["id"], str) or not step["id"]:
        raise ValueError("step requires a non-empty id and op 'plate'")

    width, height, thickness = step["width"], step["height"], step["thickness"]
    if not (_is_num(width) and _is_num(height) and _is_num(thickness)):
        raise ValueError("width, height and thickness must be finite numbers")
    if width <= 0 or height <= 0 or thickness <= 0:
        raise ValueError("width, height and thickness must be positive")

    fillet = step.get("fillet", 0)
    if not _is_num(fillet) or fillet < 0 or fillet >= min(width, height) / 2:
        raise ValueError("fillet must be >= 0 and < min(width, height) / 2")

    if "holes" not in step:
        return

    holes = step["holes"]
    if not isinstance(holes, dict) or set(holes) != {"diameter", "centers"}:
        raise ValueError("holes must be a dict with only diameter and centers")
    diameter = holes["diameter"]
    if not _is_num(diameter) or diameter <= 0:
        raise ValueError("hole diameter must be a positive finite number")
    centers = holes["centers"]
    if not isinstance(centers, list) or not centers:
        raise ValueError("hole centers must be a non-empty list")

    radius = diameter / 2
    checked = []
    for center in centers:
        if not isinstance(center, list) or len(center) != 2:
            raise ValueError("each hole center must be [x, y]")
        cx, cy = center
        if not (_is_num(cx) and _is_num(cy)):
            raise ValueError("hole center coordinates must be finite numbers")
        if not (radius < cx < width - radius and radius < cy < height - radius):
            raise ValueError("hole touches or exceeds plate edge")
        for fx, fy, sx, sy in ((fillet, fillet, -1, -1), (width - fillet, fillet, 1, -1),
                               (fillet, height - fillet, -1, 1), (width - fillet, height - fillet, 1, 1)):
            if sx * (cx - fx) > 0 and sy * (cy - fy) > 0:
                if math.hypot(cx - fx, cy - fy) + radius >= fillet:
                    raise ValueError("hole touches or overlaps fillet")
        for px, py in checked:
            if math.hypot(cx - px, cy - py) <= diameter:
                raise ValueError("holes touch or overlap each other")
        checked.append((cx, cy))


def _expected_volume(step):
    fillet = step.get("fillet", 0)
    area = step["width"] * step["height"] - (4.0 - math.pi) * fillet ** 2
    if "holes" in step:
        diameter = step["holes"]["diameter"]
        area -= len(step["holes"]["centers"]) * math.pi * diameter ** 2 / 4.0
    return area * step["thickness"]


def _build_commands(step):
    thickness = step["thickness"]
    commands = [
        {"cmd": "sketch.create"},
        {"cmd": "sketch.add_rectangle", "sketch": "F1", "corner": [0, 0],
         "width": step["width"], "height": step["height"]},
        {"cmd": "add_feature", "def": {
            "type": "extrude",
            "profiles": [{"sketch": "F1", "region": _REGION}],
            "extent": {"type": "distance", "distance": thickness},
            "operation": "new_body",
        }},
    ]
    if "holes" in step:
        holes = step["holes"]
        commands.append({"cmd": "add_feature", "def": {
            "type": "hole",
            "placement": {
                "type": "face",
                "body": "F2.b0",
                "face": f"F2:end({_REGION})",
                "points": [[x, y, thickness] for x, y in holes["centers"]],
            },
            "diameter": holes["diameter"],
            "extent": {"type": "through_all"},
        }})
    fillet = step.get("fillet", 0)
    if fillet > 0:
        commands.append({"cmd": "add_feature", "def": {
            "type": "fillet",
            "body": "F2.b0",
            "edges": list(_FILLET_EDGES),
            "radius": fillet,
        }})
    return commands


def _run_cli(args):
    try:
        proc = subprocess.run(args, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"CLI invocation failed: {exc}") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"CLI exited with {proc.returncode}")
    try:
        return json.loads(proc.stdout)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("invalid CLI JSON") from exc


def _check_scene(data, width, height, thickness, expected_volume):
    if not isinstance(data, dict):
        raise RuntimeError("CLI output must be a JSON object")
    bodies = data.get("bodies")
    if (not isinstance(bodies, list) or len(bodies) != 1
            or not isinstance(bodies[0], dict) or bodies[0].get("kind") != "solid"):
        raise RuntimeError("expected exactly one solid body")
    timeline = data.get("timeline")
    features = timeline.get("features") if isinstance(timeline, dict) else None
    if (not isinstance(features, list) or not features
            or any(not isinstance(f, dict) or f.get("status") != "ok" for f in features)):
        raise RuntimeError("expected non-empty ok feature timeline")
    bbox = bodies[0].get("bbox")
    bmin = bbox.get("min") if isinstance(bbox, dict) else None
    bmax = bbox.get("max") if isinstance(bbox, dict) else None
    if (not isinstance(bmin, list) or len(bmin) != 3
            or not isinstance(bmax, list) or len(bmax) != 3):
        raise RuntimeError("invalid bbox")
    expected = (0.0, 0.0, 0.0, float(width), float(height), float(thickness))
    for actual, target in zip(bmin + bmax, expected):
        if not _is_num(actual) or abs(float(actual) - target) > 0.01:
            raise RuntimeError("bbox mismatch")
    volume = bodies[0].get("volume")
    if not _is_num(volume):
        raise RuntimeError("volume must be a finite number")
    volume = float(volume)
    if abs(volume - expected_volume) > 1e-4 * expected_volume:
        raise RuntimeError("volume mismatch")
    return volume


def create_plate(cli, step, out_dir) -> dict:
    validate_plate(step)
    out_dir = Path(out_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise ValueError(f"out_dir already exists: {out_dir}") from exc
    except OSError as exc:
        raise RuntimeError(f"cannot create out_dir: {exc}") from exc

    expected_volume = _expected_volume(step)
    script = out_dir / "plate.json"
    model = out_dir / "model.mitcad"
    try:
        script.write_text(json.dumps(_build_commands(step), indent=2), encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"cannot write script: {exc}") from exc

    run_data = _run_cli([str(cli), "run", str(script), "--save", str(model), "--json"])
    _check_scene(run_data, step["width"], step["height"], step["thickness"], expected_volume)
    info_data = _run_cli([str(cli), "info", str(model), "--json"])
    volume = _check_scene(
        info_data, step["width"], step["height"], step["thickness"], expected_volume)

    counts = check_saved(cli, model, out_dir)
    summary = {
        "success": True,
        "volume": volume,
        "expected_volume": expected_volume,
        "geometry_counts": counts,
    }
    try:
        (out_dir / "summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"cannot write summary.json: {exc}") from exc
    return summary
