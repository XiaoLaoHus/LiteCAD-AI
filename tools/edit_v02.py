# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT

import argparse, json, math, os, re, subprocess, sys

TIMEOUT = 120
NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
EXPR_RE = re.compile(rf"^\s*([A-Za-z_]\w*)\s*=\s*({NUM})\s*mm\s*$")
VAL_RE = re.compile(rf"^{NUM}$")
IDENT_RE = re.compile(r"^[A-Za-z_]\w*$")
UNIT_NAMES = {"mm", "cm", "m", "in", "ft", "um", "deg", "rad"}
PARAM_CMDS = {"set_parameter", "parameter", "param", "add_parameter", "define_parameter"}
PLATE_IGNORE_CMDS = PARAM_CMDS | {"expect", "rename_body"}
GOOD_ST = {"ok", "success", "succeeded", "valid", "rebuilt", "up_to_date", "clean"}


def parse_expr(s):
    m = EXPR_RE.match(s) if isinstance(s, str) else None
    if not m or m.group(1).lower() in UNIT_NAMES:
        return None, None
    v = float(m.group(2))
    return (m.group(1), v) if math.isfinite(v) else (None, None)


def mm_val(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    if not isinstance(v, str):
        return None
    s = v.strip()
    if "=" in s:
        return parse_expr(s)[1]
    if s.endswith("mm"):
        s = s[:-2].strip()
    if not VAL_RE.fullmatch(s):
        return None
    f = float(s)
    return f if math.isfinite(f) else None


def norm(n):
    return int(n) if float(n).is_integer() else float(n)


def sub(d, k):
    v = d.get(k) if isinstance(d, dict) else None
    return v if isinstance(v, dict) else {}


def cli_run(cli, args):
    p = subprocess.run([cli] + args, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=TIMEOUT)
    def bad_const(c):
        raise ValueError(f"non-finite JSON constant: {c}")
    try:
        data = json.loads(p.stdout, parse_constant=bad_const) if p.stdout.strip() else None
    except ValueError:
        data = None
    return p.returncode, data, ((p.stderr or "") + "\n" + (p.stdout or ""))[-2000:]


def export_script(cli, model):
    rc, data, msg = cli_run(cli, ["export-script", model, "--json"])
    if rc != 0 or not isinstance(data, list):
        raise RuntimeError(f"export-script 未返回原生数组 (rc={rc}): {msg}")
    return data


def slot_strings(node, skip=("comment", "expect")):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            if k not in skip:
                yield from slot_strings(v, skip)
    elif isinstance(node, list):
        for v in node:
            yield from slot_strings(v, skip)


def scan_params(script):
    states, mm_names = {}, set()

    def apply(name, val, expr, raw, kind, err=None):
        if not isinstance(name, str) or not IDENT_RE.fullmatch(name) or name.lower() in UNIT_NAMES:
            err = err or f"非法参数名: {name!r}"
        if isinstance(val, bool) or (val is not None and (not isinstance(val, (int, float)) or not math.isfinite(val))):
            val, err = None, err or "参数值为非有限数值"
        if val is None and err is None:
            err = "无法解析为数值 mm 参数（可能为表达式、非 mm 单位或字段缺失）"
        key = name if isinstance(name, str) else repr(name)
        new = {"name": key, "value_mm": val if err is None else None, "expr": expr,
               "raw": raw, "editable": err is None}
        if err is not None:
            new["error"] = err
        prev = states.get(key)
        if prev is None:
            states[key] = dict(new, _kind=kind, _conflict=False)
            if val is not None and err is None:
                mm_names.add(key)
            return
        if prev["_conflict"]:
            return
        conflict = None
        if kind == "add" and prev["_kind"] in ("add", "slot"):
            conflict = f"重复参数声明: {key}"
        elif kind == "slot" and prev["value_mm"] is not None and new["value_mm"] is not None \
                and not math.isclose(prev["value_mm"], new["value_mm"], rel_tol=1e-9, abs_tol=1e-9):
            conflict = f"参数重复定义数值冲突: {prev['value_mm']} != {new['value_mm']}"
        if conflict:
            prev.update({"value_mm": None, "expr": expr, "raw": raw, "editable": False,
                         "error": conflict, "_conflict": True})
        elif kind == "set":
            states[key] = dict(new, _kind="set", _conflict=False)
            if new["editable"]:
                mm_names.add(key)
        elif not new["editable"] and prev["editable"] and prev["_kind"] == "set":
            states[key] = dict(new, _kind=kind, _conflict=False)

    for it in script if isinstance(script, list) else []:
        if not isinstance(it, dict):
            continue
        cmd = it.get("cmd")
        if cmd is None and ("comment" in it or "expect" in it):
            continue
        if cmd == "rename_body":
            continue
        if cmd in PARAM_CMDS:
            has_val = it.get("value") is not None
            has_expr = it.get("expression") is not None
            if cmd == "set_parameter" and not (has_val or has_expr):
                continue
            name = it.get("name")
            unit = it.get("unit")
            us = unit.strip() if isinstance(unit, str) else None
            known_mm = isinstance(name, str) and name in mm_names
            val, expr, err = None, None, None
            if has_val and has_expr:
                err = "同时指定 value 和 expression"
            else:
                rv = it.get("value") if has_val else it.get("expression")
                expr = rv if isinstance(rv, str) else None
                if us is not None and us != "" and us != "mm":
                    err = f"非 mm 单位参数: {us}"
                elif has_val and isinstance(rv, (int, float)) and not isinstance(rv, bool):
                    if us == "mm" or (us in (None, "") and (cmd != "set_parameter" or known_mm)):
                        val = float(rv) if math.isfinite(rv) else None
                        if val is None:
                            err = "参数值为非有限数值"
                    else:
                        err = "set_parameter 数值未确认 mm 单位"
                elif isinstance(rv, str):
                    s = rv.strip()
                    if "=" in s:
                        pn, pv = parse_expr(s)
                        if pn and (pn == name) and us in (None, "", "mm"):
                            val = pv
                    elif s.endswith("mm"):
                        val = mm_val(s)
                    elif VAL_RE.fullmatch(s) and (us == "mm" or (us in (None, "") and known_mm)):
                        val = mm_val(s)
            raw_rec = {"cmd": cmd, "name": name if isinstance(name, str) else None,
                       "value": it.get("value") if isinstance(it.get("value"), (int, float))
                       and not isinstance(it.get("value"), bool) and math.isfinite(it.get("value")) else None,
                       "expression": it.get("expression") if isinstance(it.get("expression"), str) else None,
                       "unit": us}
            apply(name, val, expr, raw_rec, "add" if cmd != "set_parameter" else "set", err)
            continue
        if isinstance(it.get("def"), dict):
            for s in slot_strings(it["def"]):
                name, val = parse_expr(s)
                if name is not None:
                    apply(name, val, s, s, "slot")

    decls, params, bad = [], {}, []
    for st in states.values():
        d = {k: v for k, v in st.items() if not k.startswith("_")}
        decls.append(d)
        if d["editable"]:
            params[d["name"]] = {"value_mm": d["value_mm"], "expr": d["expr"]}
        else:
            bad.append(d)
    return params, decls, bad


def face_ok(face, base):
    if isinstance(face, dict):
        ref = face.get("ref") if isinstance(face.get("ref"), str) else face.get("face")
        return face_ok(ref, base)
    b_uid = base if isinstance(base, str) else (base.get("uid") if isinstance(base, dict) else None)
    if not isinstance(face, str) or not isinstance(b_uid, str) or not b_uid:
        return False
    return face.startswith(f"{b_uid}:start(") or face.startswith(f"{b_uid}:end(")


def analyze_plate(script):
    reasons, items = [], []
    for it in script if isinstance(script, list) else []:
        if not isinstance(it, dict):
            reasons.append("含非对象脚本条目")
            continue
        cmd = it.get("cmd")
        if cmd is None and ("comment" in it or "expect" in it):
            continue
        if cmd in PLATE_IGNORE_CMDS:
            continue
        if cmd == "set_units" and it.get("length") == "mm":
            continue
        if cmd != "add_feature":
            reasons.append(f"含其它命令 {cmd!r}，未确认为简单平板结构")
            continue
        items.append(it)
    if not isinstance(script, list):
        return None, reasons + ["脚本非数组"]

    i, sketch_uids = 0, set()
    while i < len(items) and sub(items[i], "def").get("type") == "sketch":
        u = items[i].get("uid")
        if isinstance(u, str) and u:
            sketch_uids.add(u)
        else:
            reasons.append("前置 sketch 缺少有效 uid")
        i += 1
    if not sketch_uids:
        reasons.append("extrude 前无已确认 uid 的前置 sketch")
    if i >= len(items):
        return None, reasons + ["无 new_body extrude"]

    b = items[i]
    bd = sub(b, "def")
    b_uid = b.get("uid") if isinstance(b.get("uid"), str) and b.get("uid") else None
    if not b_uid:
        reasons.append("extrude 缺少有效 uid")
    if bd.get("type") != "extrude" or bd.get("operation") != "new_body":
        reasons.append("首建模特征非 new_body extrude")
    if not b_uid or bd.get("type") != "extrude":
        return None, reasons
    body_uid = f"{b_uid}.b0"

    profs = bd.get("profiles")
    if not isinstance(profs, list) or not profs or not all(
        isinstance(p, dict) and p.get("sketch") in sketch_uids and not p.get("link") for p in profs
    ):
        reasons.append("extrude profiles 未严格引用前置 sketch uid（或含跨组件 link）")
    for k in ("thin", "surface", "direction", "wrap", "profile_face", "profile_curves", "profile_edges"):
        if bd.get(k):
            reasons.append(f"extrude 含非简单平板字段 {k}")
    st = bd.get("start")
    if st is not None and (not isinstance(st, dict) or st.get("type", "profile_plane") != "profile_plane" or st.get("offset")):
        reasons.append("extrude start 非默认草图平面")
    be = sub(bd, "extent")
    tp, tv = parse_expr(be.get("distance"))
    if be.get("type") != "distance" or not tp or tv is None or tv <= 0 or be.get("taper"):
        reasons.append("拉伸 extent 非正数值 'name = NUM mm' 的 distance 或含 taper")

    holes = []
    for f in items[i + 1:]:
        fd = sub(f, "def")
        if fd.get("type") != "hole":
            reasons.append(f"含非 hole 后续特征 {fd.get('type')!r}")
            continue
        kind = fd.get("kind")
        if kind is not None and (not isinstance(kind, dict) or kind.get("type", "simple") != "simple"):
            reasons.append(f"孔 {f.get('uid')} 非 simple 直孔 kind")
        for k in ("thread", "press_fit", "taper", "flip", "direction"):
            if fd.get(k):
                reasons.append(f"孔 {f.get('uid')} 含非简单直孔字段 {k}")
        pl = sub(fd, "placement")
        if pl.get("type") != "face" or pl.get("body") != body_uid or not face_ok(pl.get("face"), b_uid):
            reasons.append(f"孔 {f.get('uid')} placement 未严格指向 body {body_uid} 的 start/end 面")
        if b.get("component") is not None and f.get("component") != b.get("component"):
            reasons.append(f"孔 {f.get('uid')} component 与基体不一致")
        fe = sub(fd, "extent")
        hp, hv = parse_expr(fe.get("depth"))
        if fe.get("type") != "distance" or not hp or hv is None or hv <= 0 or fe.get("taper") or fe.get("follow"):
            reasons.append(f"孔 {f.get('uid')} depth 非正数值 'name = NUM mm' 的 distance")
        else:
            holes.append({"param": hp, "depth": hv, "uid": f.get("uid")})

    if not holes:
        reasons.append("extrude 后无已确认平面直孔")
    plate = {"thick_param": tp, "thick": tv, "body": body_uid, "uid": b_uid, "holes": holes} if tp and tv else None
    return (plate if plate is not None and not reasons else None), reasons


def check_status(f):
    if not isinstance(f, dict) or f.get("error") or f.get("errors"):
        return False
    if f.get("suppressed") is True or f.get("level") == "error":
        return False
    if "status" in f and not isinstance(f.get("status"), str):
        return False
    sts = [f[k].strip().lower() for k in ("status", "state", "rebuild_status") if isinstance(f.get(k), str)]
    if sts:
        return all(s in GOOD_ST for s in sts)
    bs = [f[k] for k in ("ok", "success", "valid", "rebuilt") if isinstance(f.get(k), bool)]
    return bool(bs) and all(bs)


def check_info(d):
    if not isinstance(d, dict):
        return None, None, None
    if isinstance(d.get("report"), dict):
        d = d["report"]
    bl = d.get("bodies")
    if isinstance(bl, list):
        if all(isinstance(b, dict) for b in bl):
            single = sum(1 for b in bl if b.get("kind", "solid") == "solid") == 1
        else:
            single = None
    else:
        sc = d.get("solid_count", d.get("num_solids"))
        single = (sc == 1) if isinstance(sc, int) and not isinstance(sc, bool) else None
    tl = d.get("timeline") if isinstance(d.get("timeline"), dict) else {}
    fl = tl["features"] if "features" in tl else d.get("features")
    if isinstance(fl, (list, dict)) and fl:
        vals = fl.values() if isinstance(fl, dict) else fl
        fok, fc = all(check_status(v) for v in vals), len(fl)
    elif isinstance(fl, (list, dict)):
        fok, fc = False, len(fl)
    else:
        fok = d.get("rebuild_ok") if isinstance(d.get("rebuild_ok"), bool) else None
        fc = None
    return single, fok, fc


def volume_of(d):
    if not isinstance(d, dict):
        return None
    if isinstance(d.get("report"), dict):
        d = d["report"]
    bl = d.get("bodies")
    if isinstance(bl, list):
        vols = [b.get("volume") for b in bl if isinstance(b, dict) and b.get("kind", "solid") == "solid"]
        if vols and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in vols):
            return float(sum(vols))
        return None
    v = d.get("volume")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def failed(rc, data):
    return rc != 0 or data is None or (isinstance(data, dict) and (
        data.get("ok") is False or data.get("success") is False
        or bool(data.get("errors")) or bool(data.get("error"))))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cli", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--set", dest="sets", action="append", default=[])
    ap.add_argument("--keep-through", action="store_true")
    a = ap.parse_args(argv)
    out, model = os.path.abspath(a.out), os.path.abspath(a.model)
    if os.path.exists(out):
        print(json.dumps({"success": False, "errors": [f"--out 已存在，拒绝写入: {out}"]}, ensure_ascii=False))
        return 2
    try:
        os.makedirs(out, exist_ok=False)
    except OSError as e:
        print(json.dumps({"success": False, "errors": [f"无法创建新目录 --out: {e}"]}, ensure_ascii=False))
        return 2

    s = {"success": False, "edited": False, "mode": "edit" if a.sets else "list", "model": model,
         "linkage": {"keep_through": a.keep_through, "requested": {}, "linked": [], "applied": {}},
         "conflicts": [], "suggestions": [], "limitations": [], "errors": [], "checks": {},
         "design_intent": {"plate_matched": False, "reasons": [], "evaluated": False, "passed": None}}
    edited = os.path.join(out, "edited.mitcad")
    try:
        script = export_script(a.cli, model)
        params, decls, bad = scan_params(script)
        plate, reasons = analyze_plate(script)
        s["parameters"], s["unparsed_parameters"] = decls, bad
        s["known_numeric_mm_parameters"] = {k: v["value_mm"] for k, v in params.items()}
        s["design_intent"].update({"plate_matched": bool(plate), "reasons": reasons})
        if bad:
            s["limitations"].append("部分参数无法解析为数值 mm 或存在重复/冲突声明，已列入 unparsed_parameters 且禁止修改")

        if not a.sets:
            s["success"] = True
            s["limitations"].append("仅列出参数，未执行改参")
        else:
            s["limitations"].append("通孔意图检查仅限已确认简单平板直孔的参数核对，非完整几何校验")
            explicit, seen_vals = {}, {}
            for raw in a.sets:
                k, sep, vs = raw.partition("=")
                k, vs = k.strip(), vs.strip()
                if not sep or not IDENT_RE.fullmatch(k):
                    s["errors"].append(f"非法 --set: {raw!r}")
                    continue
                if not VAL_RE.fullmatch(vs) or not math.isfinite(float(vs)):
                    s["errors"].append(f"非有限数值或非纯数值 mm（拒绝表达式注入）: {raw!r}")
                    continue
                fv = float(vs)
                if k in seen_vals:
                    if fv != seen_vals[k]:
                        s["conflicts"].append({"parameter": k, "values": [seen_vals[k], fv], "reason": "重复 --set 且数值冲突"})
                    s["errors"].append(f"重复 --set 参数: {k}")
                    continue
                seen_vals[k] = fv
                if k not in params:
                    s["errors"].append(f"未知或非数值 mm 参数: {k}")
                else:
                    explicit[k] = norm(fv)
            s["linkage"]["requested"] = dict(explicit)
            applied = dict(explicit)

            if not s["errors"]:
                if not plate:
                    if a.keep_through:
                        s["errors"].append("--keep-through 不支持复杂或非匹配结构: " + "; ".join(reasons))
                    s["limitations"].append("结构非已确认简单平板直孔：允许普通改参，但未校验也不声称通孔等设计意图通过")
                else:
                    tp, t0 = plate["thick_param"], plate["thick"]
                    tnew = float(applied.get(tp, t0))
                    s["linkage"].update({"thickness_param": tp, "old_thickness_mm": t0, "new_thickness_mm": tnew})
                    if a.keep_through and tp in explicit:
                        linked_names = set()
                        for h in plate["holes"]:
                            hp = h["param"]
                            eq = math.isclose(h["depth"], t0, rel_tol=1e-9, abs_tol=1e-9)
                            if eq and hp != tp and hp not in explicit and hp not in linked_names:
                                linked_names.add(hp)
                                if hp not in params:
                                    s["errors"].append(f"联动孔深参数非已知数值 mm 参数: {hp}")
                                else:
                                    applied[hp] = norm(tnew)
                                    s["linkage"]["linked"].append({"name": hp, "value": norm(tnew), "from": h["depth"]})

                    touched = tp in explicit or any(h["param"] in explicit for h in plate["holes"])
                    if touched and tnew <= 0:
                        s["conflicts"].append({"parameter": tp, "new_thickness_mm": tnew, "reason": "板厚必须为正数"})
                    conflict_params = set()
                    for h in plate["holes"]:
                        hp = h["param"]
                        if (tp not in explicit and hp not in explicit) or hp in conflict_params:
                            continue
                        hd = float(applied.get(hp, h["depth"]))
                        if hd < tnew - 1e-9:
                            eq = math.isclose(h["depth"], t0, rel_tol=1e-9, abs_tol=1e-9)
                            conflict_params.add(hp)
                            s["conflicts"].append({"parameter": hp, "hole": h.get("uid"), "hole_depth_mm": hd,
                                                   "new_thickness_mm": tnew, "explicit": hp in explicit,
                                                   "reason": "孔深短于板厚，孔不贯通"})
                            s["suggestions"].append(
                                f"加 --keep-through 联动 {hp}，或 --set {hp}={norm(tnew)}（或更大）"
                                if eq and hp not in explicit else f"将 {hp} 调至 >= {norm(tnew)} mm，或检查盲孔意图")
                    if touched:
                        s["design_intent"].update({"evaluated": True, "passed": not s["conflicts"] and not s["errors"]})
                    else:
                        s["limitations"].append("本次未调整板厚或孔深参数，未声称孔贯通设计意图通过")
                    if s["conflicts"]:
                        s["errors"].append("存在孔深短于板厚的设计意图冲突，已拒绝执行")

            s["linkage"]["applied"] = applied
            if not s["errors"] and applied:
                rc0, i0, _ = cli_run(a.cli, ["info", model, "--json"])
                v0 = volume_of(i0 if rc0 == 0 else None)
                ep = os.path.join(out, "edit.json")
                batch = []
                for k, v in applied.items():
                    batch.append({"cmd": "set_parameter", "name": k, "value": v})
                    batch.append({"expect": {"parameter": k, "value": v, "tolerance": 1e-9}})
                with open(ep, "w", encoding="utf-8") as f:
                    json.dump(batch, f, ensure_ascii=False, indent=2, allow_nan=False)

                rcr, rj, mrun = cli_run(a.cli, ["run", ep, "--open", model, "--save", edited, "--json"])
                rok = (not failed(rcr, rj)) and os.path.isfile(edited) and os.path.getsize(edited) > 0
                if rok and isinstance(rj, dict) and ("bodies" in rj or "timeline" in rj or "report" in rj):
                    rsingle, rfok, _ = check_info(rj)
                    rok = rsingle is True and rfok is True
                if not rok:
                    s["errors"].append(f"run 批处理失败或结果非单实体/特征异常 (rc={rcr}): {mrun}")

                rc1, i1, _ = cli_run(a.cli, ["info", edited, "--json"]) if rok else (1, None, "")
                single, fok, fc = check_info(i1 if rc1 == 0 else None)
                v1 = volume_of(i1 if rc1 == 0 else None)
                vr = volume_of(rj) if rok else None
                vchg = None if v0 is None or v1 is None else abs(v1 - v0) > max(1e-6, abs(v0) * 1e-8)
                reopen = None
                if rok and rc1 == 0:
                    try:
                        rp, _, _ = scan_params(export_script(a.cli, edited))
                        pok = all(k in rp and rp[k]["value_mm"] is not None
                                  and math.isclose(float(rp[k]["value_mm"]), float(v), rel_tol=1e-9, abs_tol=1e-9)
                                  for k, v in applied.items())
                        gok = v1 is not None and (vr is None or math.isclose(v1, vr, rel_tol=1e-6, abs_tol=1e-3))
                        reopen = bool(pok and gok)
                    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as e:
                        s["errors"].append(f"重开导出参数失败: {e}")

                s["checks"].update({"run_ok": rok, "single_solid": single, "features_ok": fok, "feature_count": fc,
                                    "volume_before": v0, "volume_after": v1, "volume_changed": vchg,
                                    "reopen_consistent": reopen})
                s["edited"] = bool(rok)
                for k, label in (("run_ok", "批处理"), ("single_solid", "单实体(solid)"), ("features_ok", "特征重建状态"),
                                 ("volume_changed", "体积实际改变"), ("reopen_consistent", "重开一致")):
                    if s["checks"][k] is not True:
                        s["errors"].append(f"{label}检查未通过或无法验证")
                s["success"] = not s["errors"] and all(
                    s["checks"][k] is True
                    for k in ("run_ok", "single_solid", "features_ok", "volume_changed", "reopen_consistent"))
                if s["success"]:
                    try:
                        if __package__:
                            from .edit_geometry_v02 import check_saved
                        else:
                            from edit_geometry_v02 import check_saved
                        s["checks"]["geometry_counts"] = check_saved(a.cli, edited, out)
                    except Exception as e:
                        s["success"] = False
                        s["edited"] = False
                        s["errors"].append(f"保存后几何检查未通过: {type(e).__name__}: {e}")
    except (subprocess.TimeoutExpired, OSError, RuntimeError, ValueError) as e:
        s["errors"].append(f"{type(e).__name__}: {e}")

    with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps(s, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if s["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
