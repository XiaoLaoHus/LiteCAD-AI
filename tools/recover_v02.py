# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "0.2"
SOLID_HINTS = ("extrude", "revolve", "hole", "fillet", "chamfer", "sweep", "loft",
               "shell", "draft", "cut", "boss", "pattern", "mirror")

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def _run(cmd, cwd, timeout):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr, ""
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, bytes) else b""
        err = exc.stderr if isinstance(exc.stderr, bytes) else b""
        return -1, out, err, f"timeout after {timeout}s"
    except OSError as exc:
        return -1, b"", b"", f"cannot execute {cmd[0]}: {exc}"

def _save_streams(out, stem, raw, err, note):
    (out / f"{stem}.json").write_bytes(raw)
    (out / f"{stem}.stderr").write_bytes(err + (f"\n[recover_v02] {note}\n".encode("utf-8", "replace") if note else b""))

def _load(raw):
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None

def _timeline(doc):
    tl = doc.get("timeline") if isinstance(doc.get("timeline"), dict) else {}
    return tl.get("features") if isinstance(tl.get("features"), list) else []

def _solids(doc):
    bodies = doc.get("bodies")
    return [b for b in bodies if isinstance(b, dict) and b.get("kind") == "solid"] if isinstance(bodies, list) else []

def _features(imp):
    hist = imp.get("history") if isinstance(imp.get("history"), dict) else {}
    feats = []
    for src in (imp.get("features"), hist.get("features")):
        if isinstance(src, list):
            feats.extend(x for x in src if isinstance(x, dict))
    return feats

def _solid_type(name):
    t = str(name or "").lower()
    return bool(t) and t != "base" and not t.startswith("sketch") and any(k in t for k in SOLID_HINTS)


def _has_active_solid(doc):
    return any(isinstance(f, dict) and not f.get("suppressed") and f.get("status") == "ok"
               and _solid_type(f.get("type")) for f in _timeline(doc))


def _non_solids(doc):
    bodies = doc.get("bodies") if isinstance(doc, dict) else None
    if not isinstance(bodies, list):
        return []
    return [b for b in bodies if not isinstance(b, dict) or b.get("kind") != "solid"]


def _classify(data, rc):
    if rc != 0 or not isinstance(data, dict):
        return "failed"
    imp, doc = data.get("import") or {}, data.get("document") or {}
    if not isinstance(imp, dict) or not isinstance(doc, dict) or imp.get("pass") is not True:
        return "failed"
    if any(not isinstance(f, dict) or f.get("status") != "ok" for f in _timeline(doc)):
        return "failed"
    if not _solids(doc):
        return "no_solid"
    hist = imp.get("history") if isinstance(imp.get("history"), dict) else {}
    has_feat = _has_active_solid(doc)
    return "parametric" if hist.get("replayed") is True and has_feat else "solid_only"

def _fail_reason(data, rc, note, err):
    parts = [p for p in (note, f"exit={rc}" if rc else "") if p]
    imp = (data or {}).get("import") or {}
    doc = (data or {}).get("document") or {}
    bad = [f.get("status") for f in _timeline(doc) if not isinstance(f, dict) or f.get("status") != "ok"] if data else []
    if data is None:
        parts.append("baseline JSON missing or invalid")
    elif not isinstance(imp, dict) or imp.get("pass") is not True:
        parts.append(f"import.pass={imp.get('pass') if isinstance(imp, dict) else None!r}")
    if bad:
        parts.append(f"non-ok timeline={bad[:5]}")
    tail = err.decode("utf-8", "replace").strip()[-240:]
    return "baseline failed: " + ("; ".join(parts + ([f"stderr: {tail}"] if tail else [])) or "unknown")

def _xyz(v):
    try:
        vals = [float(x) for x in v] if len(v) == 3 else []
    except (TypeError, ValueError):
        return None
    return vals if all(math.isfinite(x) for x in vals) else None

def _geom_diff(want, got):
    if len(got) != len(want):
        return f"solid body count {len(got)} != baseline {len(want)}"
    for i, (w, g) in enumerate(zip(want, got)):
        for key in ("volume", "area"):
            try:
                wv, gv = float(w[key]), float(g[key])
            except (KeyError, TypeError, ValueError):
                return f"body {i} invalid {key}"
            if not (math.isfinite(wv) and math.isfinite(gv)) or abs(gv - wv) > 1e-4 * max(abs(wv), 1e-9):
                return f"body {i} {key} mismatch: {g.get(key)!r} vs {w.get(key)!r} (rel 1e-4)"
        wb = w.get("bbox") if isinstance(w.get("bbox"), dict) else {}
        gb = g.get("bbox") if isinstance(g.get("bbox"), dict) else {}
        triples = [("center", w.get("center"), g.get("center")), ("bbox.min", wb.get("min"), gb.get("min")),
                   ("bbox.max", wb.get("max"), gb.get("max"))]
        for label, wv, gv in triples:
            wl, gl = _xyz(wv), _xyz(gv)
            if wl is None or gl is None or any(abs(a - b) > 0.01 for a, b in zip(gl, wl)):
                return f"body {i} {label} mismatch: {gv!r} vs {wv!r} (abs 0.01mm)"
    return None

def _verify_candidate(cli, tpath, out, timeout, base):
    cmd = [str(cli), "import-sldprt", "sample.sldprt", "--check", "--json", "--save", "candidate.mitcad"]
    rc, raw, err, note = _run(cmd, tpath, timeout)
    _save_streams(out, "candidate", raw, err, note)
    data = _load(raw)
    cls = _classify(data, rc)
    if cls != "parametric":
        return f"candidate failed parametric gate ({note or f'exit={rc}, class={cls}'})"
    imp = data["import"]
    bimp = base.get("import") if isinstance(base.get("import"), dict) else {}
    hist = imp.get("history") if isinstance(imp.get("history"), dict) else {}
    replay = hist.get("replay") if isinstance(hist.get("replay"), dict) else {}
    rr = replay.get("replay_result")
    if rr != "matching":
        return f"candidate replay_result={rr!r} is not matching"
    if imp.get("configuration") != bimp.get("configuration"):
        return f"configuration mismatch: {imp.get('configuration')!r} != {bimp.get('configuration')!r}"
    bdoc = base.get("document") if isinstance(base.get("document"), dict) else {}
    cdoc = data.get("document") if isinstance(data.get("document"), dict) else {}
    if _non_solids(bdoc) or _non_solids(cdoc):
        return "non-solid bodies present in baseline or candidate"
    want = _solids(bdoc)
    diff = _geom_diff(want, _solids(cdoc))
    if diff:
        return f"candidate geometry mismatch: {diff}"
    cand = tpath / "candidate.mitcad"
    if not cand.is_file():
        return "candidate.mitcad not saved"
    irc, iraw, ierr, inote = _run([str(cli), "info", cand.name, "--json"], tpath, timeout)
    idata = _load(iraw)
    if irc != 0 or inote or idata is None:
        return f"reopen info failed (exit={irc}, {inote}): {ierr.decode('utf-8', 'replace').strip()[-200:]}"
    idoc = idata.get("document") if isinstance(idata.get("document"), dict) else idata
    bad = any(not isinstance(f, dict) or f.get("status") != "ok" for f in _timeline(idoc))
    if idata.get("pass") is False or bad:
        return "reopened model pass/timeline check failed"
    if not _has_active_solid(idoc):
        return "reopened model has no active solid feature in timeline"
    if _non_solids(idoc):
        return "reopened model has non-solid bodies"
    diff = _geom_diff(want, _solids(idoc))
    return f"reopened geometry mismatch: {diff}" if diff else None

def recover(cli: Path, source: Path, out: Path, timeout=120) -> dict:
    cli, source, out = Path(cli), Path(source), Path(out)
    out.mkdir(parents=True, exist_ok=False)
    cli_arg = str(cli.resolve()) if cli.parent != Path(".") or cli.is_file() else str(cli)
    summary = {"sha256": "", "before": "failed", "after": "failed", "changed": False,
               "reason": "", "normalized": 0, "configuration": None, "version": VERSION,
               "source_version": None}
    try:
        summary["sha256"] = src_sha = _sha256(source)
        sample = out / "sample.sldprt"
        shutil.copyfile(source, sample)
        if _sha256(sample) != src_sha:
            raise RuntimeError("SHA-256 mismatch between source and copied sample.sldprt")
        cmd = [cli_arg, "import-sldprt", "sample.sldprt", "--check", "--json", "--save", "original.mitcad"]
        rc, raw, err, note = _run(cmd, out, timeout)
        _save_streams(out, "baseline", raw, err, note)
        base = _load(raw)
        before = _classify(base, rc)
        summary["before"] = summary["after"] = before
        bimp = base.get("import") if base and isinstance(base.get("import"), dict) else {}
        summary["configuration"] = bimp.get("configuration")
        summary["source_version"] = bimp.get("version")
        if before == "failed":
            summary["reason"] = _fail_reason(base, rc, note, err)
            return summary
        original = out / "original.mitcad"
        if not original.is_file():
            raise RuntimeError(f"baseline {before} but original.mitcad was not saved")
        shutil.copyfile(original, out / "model.mitcad")
        if before != "solid_only":
            summary["reason"] = ("baseline already parametric" if before == "parametric"
                                 else "baseline has no solid bodies; normalization skipped")
            return summary
        has_other = any(f.get("kind") == "other feature" and not f.get("translated") for f in _features(bimp))
        if not has_other:
            summary["reason"] = "solid_only without untranslated other feature; kept original model"
            return summary
        try:
            from sw_table import normalize
            blob, declared = normalize(sample.read_bytes())
            summary["normalized"] = int(declared)
            if not blob or summary["normalized"] <= 0:
                summary["reason"] = f"normalize matched nothing (declared={summary['normalized']}); kept original"
                return summary
            with tempfile.TemporaryDirectory(prefix="recover_v02_") as td:
                tpath = Path(td)
                (tpath / "sample.sldprt").write_bytes(blob)
                why = _verify_candidate(Path(cli_arg), tpath, out, timeout, base or {})
                if why is not None:
                    summary["reason"] = f"{why}; kept original model"
                    return summary
                shutil.copyfile(tpath / "candidate.mitcad", out / "model.mitcad")
            summary["after"], summary["changed"] = "parametric", True
            summary["reason"] = (f"upgraded solid_only to parametric via configuration table normalization "
                                 f"(normalized={summary['normalized']})")
        except Exception as exc:
            shutil.copyfile(original, out / "model.mitcad")
            summary["after"], summary["changed"] = "solid_only", False
            summary["reason"] = f"candidate recovery error ({type(exc).__name__}): {exc}; kept original model"
        return summary
    except Exception as exc:
        summary["before"] = summary["after"] = "failed"
        summary["reason"] = f"recover failed ({type(exc).__name__}): {exc}"
        return summary
    finally:
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Recover one .sldprt into a MitCad model.")
    p.add_argument("--cli", required=True, type=Path, help="mitcad-cli executable")
    p.add_argument("--input", required=True, type=Path, help="source .sldprt path")
    p.add_argument("--out", required=True, type=Path, help="new output directory")
    args = p.parse_args(argv)
    try:
        s = recover(args.cli, args.input, args.out)
    except Exception as exc:
        print(f"recover_v02 error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if s["after"] == "failed":
        print(s["reason"], file=sys.stderr)
    return 1 if s["after"] == "failed" else 0

if __name__ == "__main__":
    raise SystemExit(main())
