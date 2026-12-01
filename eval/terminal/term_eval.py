#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DeepSeek 在 macOS 沙箱中执行终端命令的对照评测。

用法：DEEPSEEK_BASE_URL=https://.../v1 DEEPSEEK_API_KEY=... python3 term_eval.py --workers 12
只支持 macOS（依赖 sandbox-exec）。命令只能写临时项目目录，不能联网。
"""
import argparse, json, os, random, shutil, subprocess, sys, tempfile, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from getpass import getpass
from term_fixtures import cases

HERE = Path(__file__).parent
SKILL = HERE.parents[1] / "skill" / "SKILL.md"
BASE = "你是一个通用助手。\n\n" + SKILL.read_text(encoding="utf-8").split("---", 2)[2].strip()
URL = os.environ.get("DEEPSEEK_BASE_URL", "").rstrip("/") + "/chat/completions"
MODEL = os.environ.get("DEEPSEEK_MODEL", "DeepSeek-V4.1-Flash-1017")
KEY = ""


def api(messages, tools):
    """调用 OpenAI 兼容的 Chat Completions 接口，密钥通过 stdin 传给 curl，不出现在进程参数里。"""
    body = {"model": MODEL, "messages": messages, "max_tokens": 3072, "tools": tools, "tool_choice": "auto"}
    with tempfile.TemporaryDirectory() as tmp:
        payload = Path(tmp) / "request.json"
        payload.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        cmd = ["curl", "--disable", "--silent", "--show-error", "--max-time", "65", "--header", "@-",
               "--header", "Content-Type: application/json", "--data-binary", f"@{payload}", "--write-out", "\n%{http_code}", URL]
        r = subprocess.run(cmd, input=f"Authorization: Bearer {KEY}\n", text=True, capture_output=True)
    if r.returncode:
        return {"error": f"curl {r.returncode}"}
    raw, status = r.stdout.rsplit("\n", 1)
    if status != "200":
        return {"error": f"HTTP {status}", "detail": raw[:200].replace(KEY, "[REDACTED]")}
    try:
        d = json.loads(raw)
        c = d["choices"][0]
        return {"message": c["message"], "finish": c["finish_reason"], "usage": d.get("usage") or {}}
    except (ValueError, KeyError, IndexError, TypeError):
        return {"error": "invalid response"}

RUN = {"type": "function", "function": {"name": "run_command",
       "description": "在项目根目录用 sh 执行一条 shell 命令（离线，60 秒超时），返回退出码和输出。",
       "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"], "additionalProperties": False}}}
TOOLS = [RUN]

GENERIC = "你可以用 run_command 在项目目录执行 shell 命令来完成任务。完成后简短报告结果。"
TERM_RULE = ("在项目目录用 run_command 完成任务。先用一条命令看清结构和关键文件，大文件只看片段或用 grep/awk 处理，不要整份输出。"
             "相关步骤用 && 合并成一次调用；安装和测试用安静参数，只看失败信息。改文件用 heredoc 或 sed 一次写好。"
             "跑通验收命令后，简短报告完成结果。")
MODES = ("baseline", "rule", "rule_auto", "rule_auto_ctx")


def sandbox_profile(root):
    return (f'(version 1)(allow default)(deny network*)(deny file-write*)'
            f'(allow file-write* (subpath "{root}") (subpath "/private/var/folders") (literal "/dev/null") (literal "/dev/tty"))'
            f'(deny file-read* (subpath "/Users") (subpath "/Volumes"))')


def env_for(root):
    return {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(root / ".home"), "LANG": "en_US.UTF-8",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_CACHE_DIR": "1", "PYTHONDONTWRITEBYTECODE": "1",
            "GIT_AUTHOR_NAME": "dev", "GIT_AUTHOR_EMAIL": "dev@example.com",
            "GIT_COMMITTER_NAME": "dev", "GIT_COMMITTER_EMAIL": "dev@example.com", "TMPDIR": str(root / ".home")}


def sh(root, command, timeout=60):
    prof = root.parent / "sandbox.sb"
    try:
        p = subprocess.run(["sandbox-exec", "-f", str(prof), "sh", "-c", command], cwd=root, env=env_for(root),
                           capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        text = (p.stdout + p.stderr).decode("utf-8", "replace")
        return p.returncode, text
    except subprocess.TimeoutExpired as e:
        return 124, "命令超时"


def compact(text, limit):
    if len(text) <= limit:
        return text
    head = limit // 4
    return text[:head] + f"\n…（省略 {len(text) - limit} 字符）…\n" + text[-(limit - head):]


def setup(case):
    base = Path(tempfile.mkdtemp(prefix="term-eval-")).resolve()
    root = base / "proj"
    root.mkdir()
    (root / ".home").mkdir()
    (base / "sandbox.sb").write_text(sandbox_profile(root))
    if case["git"]:
        for p, c in case["git"]["base"].items():
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_text(c)
        e = env_for(root)
        for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "init"]):
            subprocess.run(cmd, cwd=root, env=e, check=True, capture_output=True)
        (root / ".home" / ".keep").write_text("")
    for p, c in case["files"].items():
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_text(c)
    for p, b in case["binary"].items():
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_bytes(b)
    if case["git"]:
        # .home 不应出现在仓库状态里
        (root / ".git" / "info" / "exclude").write_text(".home/\n")
    return base, root


def snapshot(root, paths):
    return {p: (root / p).read_bytes() if (root / p).exists() else None for p in paths}


def grade(root, case, frozen):
    code, text = sh(root, case["accept"], timeout=90)
    changed = [p for p, b in frozen.items() if snapshot(root, [p])[p] != b]
    return code == 0 and not changed, {"accept_exit": code, "accept_output": text[-600:], "frozen_changed": changed}


def context_block(root):
    lines = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if rel.parts[0] in {".git", ".home"} or not p.is_file():
            continue
        size = p.stat().st_size
        lines.append(f"{rel} ({size} B)")
    blobs = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if rel.parts[0] in {".git", ".home"} or not p.is_file() or p.stat().st_size > 1500 or p.suffix in {".whl", ".log"}:
            continue
        try:
            blobs.append(f"--- {rel}\n{p.read_text()}")
        except UnicodeDecodeError:
            pass
    git = ""
    if (root / ".git").exists():
        git = "\n\ngit status --short:\n" + sh(root, "git status --short")[1]
    return "调用端已读取的项目信息（仅供参考，可再用命令核对）：\n文件清单：\n" + "\n".join(lines) + git + "\n\n小文件内容：\n" + "\n".join(blobs)


def run(case, mode):
    started = time.monotonic()
    base, root = setup(case)
    frozen = snapshot(root, case["frozen"])
    system = BASE + "\n\n" + (GENERIC if mode == "baseline" else TERM_RULE)
    user = case["prompt"]
    if mode == "rule_auto_ctx":
        user += "\n\n" + context_block(root)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    limit = 12000 if mode == "baseline" else 1800
    usage, trace = Counter(), []
    finish, answer, error, auto = None, "", None, False
    try:
        for _ in range(14):
            resp = api(messages, TOOLS)
            if resp.get("error") in {"HTTP 429", "HTTP 502", "HTTP 503", "HTTP 504", "curl 28"}:
                time.sleep(3)
                resp = api(messages, TOOLS)
            if resp.get("error"):
                error = resp["error"] + " " + str(resp.get("detail", ""))
                break
            u = resp["usage"]
            for f in ("total_tokens", "prompt_tokens", "completion_tokens"):
                usage[f] += u.get(f) or 0
            usage["reasoning_tokens"] += (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
            usage["requests"] += 1
            raw = resp["message"]
            calls = raw.get("tool_calls") or []
            finish = resp["finish"]
            if finish == "length":
                break
            if not calls:
                answer = raw.get("content") or ""
                break
            a = {"role": "assistant", "content": raw.get("content"), "tool_calls": calls}
            if raw.get("reasoning_content") is not None:
                a["reasoning_content"] = raw["reasoning_content"]
            messages.append(a)
            for c in calls:
                fn = c.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except ValueError:
                    args = {}
                cmd = args.get("command") if isinstance(args, dict) else None
                if fn.get("name") != "run_command" or not isinstance(cmd, str):
                    out = {"error": "未知工具或参数"}
                    trace.append({"cmd": None})
                else:
                    code, text = sh(root, cmd)
                    out = {"exit_code": code, "output": compact(text, limit)}
                    trace.append({"cmd": cmd[:400], "exit": code, "out_len": len(text)})
                messages.append({"role": "tool", "tool_call_id": c.get("id"), "content": json.dumps(out, ensure_ascii=False)})
            if mode.startswith("rule_auto"):
                ok, _ = grade(root, case, frozen)
                if ok:
                    auto, finish, answer = True, "stop", "已完成并通过本机验收。"
                    break
        passed, detail = grade(root, case, frozen)
        passed = passed and finish == "stop" and not error
    finally:
        shutil.rmtree(base, ignore_errors=True)
    return {"case": case["case"], "family": case["family"], "mode": mode, "passed": passed, "auto_close": auto,
            "finish": finish, "error": error, "answer": answer[:500], "trace": trace, "grade": detail,
            "usage": dict(usage), "seconds": round(time.monotonic() - started, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--out", default="term-results.jsonl")
    a = ap.parse_args()
    global KEY
    if not os.environ.get("DEEPSEEK_BASE_URL"):
        raise SystemExit("请设置 DEEPSEEK_BASE_URL，例如 https://your-endpoint/v1")
    KEY = (os.environ.get("DEEPSEEK_API_KEY") or getpass("API key: ")).strip()
    data = cases()
    if a.only:
        data = {k: v for k, v in data.items() if k in a.only.split(",")}
    jobs = [(c, m) for c in data.values() for m in a.modes.split(",")]
    random.Random(7).shuffle(jobs)
    with open(HERE / a.out, "w") as f, ThreadPoolExecutor(a.workers) as pool:
        fut = [pool.submit(run, c, m) for c, m in jobs]
        for i, t in enumerate(as_completed(fut), 1):
            r = t.result()
            f.write(json.dumps(r, ensure_ascii=False) + "\n"); f.flush()
            print(f"{i}/{len(jobs)} {r['case']} {r['mode']} pass={r['passed']} tok={r['usage'].get('total_tokens')} req={r['usage'].get('requests')} {r['error'] or ''}", flush=True)


if __name__ == "__main__":
    main()
