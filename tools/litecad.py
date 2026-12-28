# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT
"""LiteCAD v0.3 JSON 批量命令行工具。"""
from __future__ import annotations

import argparse, contextlib, io, json, math, sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path: sys.path.insert(0, str(_HERE))

import edit_v02  # noqa: E402
import plate_v03  # noqa: E402
import recover_v02  # noqa: E402

VERSION = "0.3"
MODEL_OPS = ("recover", "edit", "plate")
OPS = {
    "recover": ({"id", "op", "input"}, {"id", "op", "input"}),
    "inspect": ({"id", "op", "model"}, {"id", "op", "model"}),
    "edit": ({"id", "op", "model", "set", "keep_through"}, {"id", "op", "model"}),
    "plate": ({"id", "op", "width", "height", "thickness", "fillet", "holes"},
              {"id", "op", "width", "height", "thickness"}),
}
RESERVED = ({"CON", "PRN", "AUX", "NUL", "CLOCK$", "CONIN$", "CONOUT$"}
            | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)})

class RequestError(ValueError):
    pass

def _pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise RequestError(f"重复的 JSON 键: {k}")
        out[k] = v
    return out

def _const(name):
    raise RequestError(f"不允许非有限数值: {name}")

def _finite(node):
    if isinstance(node, float) and not math.isfinite(node):
        raise RequestError("请求含非有限数值")
    items = node.values() if isinstance(node, dict) else node if isinstance(node, list) else ()
    for v in items:
        _finite(v)

def _no_surrogates(node):
    if isinstance(node, str):
        if any(0xD800 <= ord(c) <= 0xDFFF for c in node):
            raise RequestError("请求含孤立代理码字符")
    elif isinstance(node, dict):
        for k, v in node.items():
            _no_surrogates(k)
            _no_surrogates(v)
    elif isinstance(node, list):
        for v in node:
            _no_surrogates(v)

def _check_id(sid, seen):
    if not isinstance(sid, str) or not sid or len(sid) > 100:
        raise RequestError(f"非法 id: {sid!r}")
    if sid != sid.strip() or sid.startswith(".") or sid.endswith("."):
        raise RequestError(f"非法 id（首尾空白或点号）: {sid}")
    if any(c in sid for c in '/\\:*?"<>|') or any(ord(c) < 32 for c in sid):
        raise RequestError(f"非法 id（路径穿越或特殊字符）: {sid}")
    if sid.casefold() == "result.json" or sid.split(".")[0].upper() in RESERVED:
        raise RequestError(f"非法 id（保留文件名或 Windows 设备名）: {sid}")
    if sid.casefold() in seen:
        raise RequestError(f"id 重复或忽略大小写冲突: {sid}")
    seen.add(sid.casefold())

def parse_request(text: str) -> dict:
    try:
        return _parse_request(text)
    except RequestError:
        raise
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise RequestError(f"请求解析失败: {type(exc).__name__}: {exc}") from exc

def _parse_request(text: str) -> dict:
    req = json.loads(text, object_pairs_hook=_pairs, parse_constant=_const)
    _finite(req)
    _no_surrogates(req)
    if not isinstance(req, dict) or set(req) != {"version", "steps"}:
        raise RequestError("请求根对象只能且必须包含 version、steps")
    ver = req["version"]
    if not isinstance(ver, str) or ver != VERSION:
        raise RequestError('version 必须为字符串 "0.3"')
    if not isinstance(req["steps"], list) or not req["steps"]:
        raise RequestError("steps 必须为非空数组")
    seen, prior = set(), {}
    for i, st in enumerate(req["steps"]):
        if not isinstance(st, dict) or not isinstance(st.get("op"), str) or st["op"] not in OPS:
            raise RequestError(f"第 {i} 步不是对象或 op 非法")
        op, sid = st["op"], st.get("id")
        allowed, required = OPS[op]
        extra, missing = set(st) - allowed, required - set(st)
        if extra or missing:
            raise RequestError(f"步骤 {i} 未知键 {sorted(extra)} 或缺少键 {sorted(missing)}")
        _check_id(sid, seen)
        if op == "recover":
            src = st["input"]
            if not isinstance(src, str) or not src.strip() or "\x00" in src:
                raise RequestError(f"步骤 {i} input 非法")
        elif op in ("inspect", "edit"):
            model = st["model"]
            if not isinstance(model, str) or not model.strip() or "\x00" in model:
                raise RequestError(f"步骤 {i} model 非法")
            if model.startswith("@"):
                ref = model[1:]
                if ref not in prior:
                    raise RequestError(f"步骤 {i} 引用未知或前向步骤: {model}")
                if prior[ref] not in MODEL_OPS:
                    raise RequestError(f"步骤 {i} 引用的不是模型产物: {model}")
        if op == "edit":
            s = st.get("set")
            if not isinstance(s, dict) or not s:
                raise RequestError(f"步骤 {i} set 必须为非空对象")
            for k, v in s.items():
                if (not isinstance(k, str) or not edit_v02.IDENT_RE.fullmatch(k)
                        or isinstance(v, bool) or not isinstance(v, (int, float))
                        or not math.isfinite(v)):
                    raise RequestError(f"步骤 {i} set 含非法参数名或非有限/布尔值: {k!r}")
            if "keep_through" in st and type(st["keep_through"]) is not bool:
                raise RequestError(f"步骤 {i} keep_through 必须为布尔值")
        elif op == "plate":
            try:
                plate_v03.validate_plate(st)
            except ValueError as exc:
                raise RequestError(f"步骤 {i} plate 参数无效: {exc}") from exc
        prior[sid] = op
    return req

def _nonempty_file(p: Path) -> bool:
    try:
        return p.is_file() and p.stat().st_size > 0
    except OSError:
        return False

def _run_step(st, cli: Path, out_dir: Path, produced: dict):
    sid, op = st["id"], st["op"]
    step_dir = out_dir / sid
    summary, model, err = {}, None, None
    if op == "recover":
        with contextlib.redirect_stdout(io.StringIO()):
            ret = recover_v02.recover(Path(cli), Path(st["input"]), step_dir, timeout=120)
        summary = ret if isinstance(ret, dict) else {}
        ok = isinstance(ret, dict) and ret.get("after") in ("parametric", "solid_only")
        if not ok:
            err = f"recover 未产出可用模型 (after={summary.get('after')!r})"
    elif op == "plate":
        with contextlib.redirect_stdout(io.StringIO()):
            ret = plate_v03.create_plate(cli, st, step_dir)
        summary = ret if isinstance(ret, dict) else {}
        ok = isinstance(ret, dict) and ret.get("success") is True
        if not ok:
            err = f"plate 失败 (success={summary.get('success')!r})"
    else:
        model_in = produced[st["model"][1:]] if st["model"].startswith("@") else st["model"]
        argv = ["--cli", str(cli), "--model", str(model_in), "--out", str(step_dir)]
        for k, v in st.get("set", {}).items():
            argv += ["--set", f"{k}={v}"]
        if st.get("keep_through", False):
            argv.append("--keep-through")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = edit_v02.main(argv)
        except SystemExit as exc:
            rc = 0 if exc.code is None else exc.code
        sum_err = None
        try:
            data = json.loads((step_dir / "summary.json").read_text(encoding="utf-8-sig"))
            summary, sum_err = (data, None) if isinstance(data, dict) else ({}, "summary.json 不是对象")
        except (OSError, ValueError) as exc:
            sum_err = f"summary.json 读取失败: {exc}"
        ok = rc == 0 and sum_err is None and summary.get("success") is True
        if not ok:
            err = f"{op} 失败 (exit={rc!r}, {sum_err or 'summary.success 不为 true'})"
    if ok and op in MODEL_OPS:
        mp = step_dir / ("edited.mitcad" if op == "edit" else "model.mitcad")
        if _nonempty_file(mp):
            model = str(mp)
        else:
            ok, err = False, f"{op} 未生成非空模型文件: {mp.name}"
    item = {"id": sid, "op": op, "ok": bool(ok), "model": model, "summary": summary}
    if err is not None:
        item["error"] = err
    return item

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="LiteCAD v0.3 批量 JSON 工具：按序执行 recover（恢复）、plate（拉伸板）、inspect（检查）、edit（改参）。",
        epilog='示例: {"version":"0.3","steps":[{"id":"part","op":"recover","input":"x.sldprt"},'
               '{"id":"rev","op":"edit","model":"@part","set":{"d1":22},"keep_through":true}]}\n'
               'plate 示例: {"id":"p","op":"plate","width":50,"height":30,"thickness":5}\n'
               "退出码: 0 全部成功；1 某步执行失败或结果写入失败（遇错停止，保留已完成步）；2 预校验失败或 --out 已存在。",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cli", required=True, help="底层 CAD CLI 程序路径")
    p.add_argument("--out", required=True, help="输出新目录（必须不存在，绝不覆盖）")
    p.add_argument("--request", help="请求 JSON 文件路径；缺省时从 stdin 读取 UTF-8 文本")
    return p

def _emit(obj, out_dir=None):
    if out_dir is not None:
        (out_dir / "result.json").write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")

def _utf8_stdout():
    reconf = getattr(sys.stdout, "reconfigure", None)
    if callable(reconf):
        try:
            reconf(encoding="utf-8", errors="backslashreplace")
        except (OSError, ValueError):
            pass

def main(argv=None) -> int:
    _utf8_stdout()
    args = build_parser().parse_args(argv)
    try:
        if args.request:
            text = Path(args.request).read_text(encoding="utf-8-sig")
        else:
            buf = getattr(sys.stdin, "buffer", None)
            text = buf.read().decode("utf-8-sig") if buf is not None else sys.stdin.read()
        req = parse_request(text)
    except (ValueError, TypeError, OSError, OverflowError, RecursionError) as exc:
        _emit({"version": VERSION, "ok": False, "steps": [], "error": f"请求无效: {exc}"})
        return 2
    out_dir = Path(args.out)
    try:
        out_dir.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        _emit({"version": VERSION, "ok": False, "steps": [], "error": f"输出目录须为新目录（绝不覆盖）: {exc}"})
        return 2
    cli, results, produced = Path(args.cli).expanduser(), [], {}
    ok_all, top_err = True, None
    for st in req["steps"]:
        try:
            item = _run_step(st, cli, out_dir, produced)
        except Exception as exc:
            item = {"id": st["id"], "op": st["op"], "ok": False, "model": None, "summary": {}, "error": f"{type(exc).__name__}: {exc}"}
        results.append(item)
        if not item["ok"]:
            ok_all, top_err = False, item["error"]
            break
        if st["op"] in MODEL_OPS:
            produced[st["id"]] = item["model"]
    result = {"version": VERSION, "ok": ok_all, "steps": results, "error": top_err}
    try:
        (out_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        result = {"version": VERSION, "ok": False, "steps": results,
                  "error": f"result.json 写入失败: {type(exc).__name__}: {exc}"}
        _emit(result)
        return 1
    _emit(result)
    return 0 if ok_all else 1

if __name__ == "__main__":
    raise SystemExit(main())
