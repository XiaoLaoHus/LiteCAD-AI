# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT

import json
import subprocess
from pathlib import Path


def check_saved(cli, model, out_dir):
    def invoke(args):
        proc = subprocess.run(args, capture_output=True, timeout=120)
        if proc.returncode != 0:
            raise RuntimeError(f"CLI exited with {proc.returncode}")
        try:
            return json.loads(proc.stdout)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("invalid CLI JSON") from exc

    def scene_uid(data):
        bodies = data.get("bodies") if isinstance(data, dict) else None
        timeline = data.get("timeline") if isinstance(data, dict) else None
        features = timeline.get("features") if isinstance(timeline, dict) else None
        if (not isinstance(bodies, list) or len(bodies) != 1
                or not isinstance(bodies[0], dict) or bodies[0].get("kind") != "solid"
                or not isinstance(bodies[0].get("uid"), str) or not bodies[0]["uid"]):
            raise RuntimeError("expected exactly one solid body")
        if (not isinstance(features, list) or not features
                or any(not isinstance(f, dict) or f.get("status") != "ok" for f in features)):
            raise RuntimeError("expected non-empty ok feature timeline")
        return bodies[0]["uid"]

    try:
        model = Path(model).resolve()
        out_dir = Path(out_dir).resolve()
        query_path = out_dir / "geometry-query.json"
        answers_path = out_dir / "geometry-answer.json"
        out_dir.mkdir(parents=True, exist_ok=True)
        uid = scene_uid(invoke([str(cli), "info", str(model), "--json"]))
        query = [{"query": {"query": "check_geometry", "bodies": [uid]}}]
        query_path.write_text(json.dumps(query), encoding="utf-8")
        run_uid = scene_uid(invoke([
            str(cli), "run", str(query_path), "--open", str(model),
            "--answers", str(answers_path), "--json",
        ]))
        if run_uid != uid:
            raise RuntimeError("body uid changed")
        answers = json.loads(answers_path.read_text(encoding="utf-8"))
        if not isinstance(answers, list) or len(answers) != 1 or not isinstance(answers[0], dict):
            raise RuntimeError("invalid geometry answers")
        counts = answers[0].get("counts")
        bodies = answers[0].get("bodies")
        if (not isinstance(counts, dict) or not ({"invalid", "opening", "warning"} <= counts.keys())
                or counts["invalid"] != 0 or counts["opening"] != 0):
            raise RuntimeError("invalid geometry counts")
        if (not isinstance(bodies, list) or len(bodies) != 1
                or not isinstance(bodies[0], dict) or bodies[0].get("body") != uid
                or bodies[0].get("valid") is not True):
            raise RuntimeError("invalid geometry body result")
        return counts
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"saved geometry check failed: {exc}") from exc
