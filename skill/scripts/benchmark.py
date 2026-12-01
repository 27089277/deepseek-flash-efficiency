#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重复对比 DeepSeek API 在加载 Skill 前后的回答与用量。"""

import argparse
import getpass
import json
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


DEFAULT_MODEL = os.environ.get("DEEPSEEK_MODEL", "DeepSeek-V4.1-Flash-1017")
DEFAULT_SKILL = Path(__file__).resolve().parents[1] / "SKILL.md"
DEFAULT_CASES = {
    "schedule": "工单表一行：T-24 的负责人是王磊，预计 2027-03-05 完成，当前暂停。只返回 JSON，使用 id、owner、eta、state 四个键，值按原文。",
    "billing": "项目含税价5000元，定金已付30%，剩余金额先扣减折让250元，再加上代垫运费80元。尾款多少？只写算式和结果。",
    "triage": "客户截图显示订单已付款，内部列表显示待付款，支付流水未提供。请给值班同事一条可直接复制的消息，交代现状和唯一下一步，不猜原因。",
    "clarify-table": "帮我把这份测试报告整理成两列，第一列风险、第二列建议。",
    "test-boundary": "列最少的核心测试用例，覆盖权限和边界。只允许管理员批量停用账号，单次最多100个。已停用账号要跳过并单独列出，其余账号照常停用。",
    "transform": "把它改成两句给客户的简体中文通知：本月9日08:30至09:10升级。在线支付正常，仅电子发票下载暂停。升级失败时，恢复旧版本。所有数字与条件都保留。",
}


def read_prompt(path: Path) -> str:
    """读取纯文本指令或 SKILL.md 正文。"""
    content = path.read_text(encoding="utf-8")
    if content.startswith("---\n"):
        _, _, content = content.split("---", 2)
    return content.strip()


def complete(url: str, key: str, body: dict) -> dict:
    """调用 API，避免把密钥放进命令行参数或输出。"""
    with tempfile.TemporaryDirectory(prefix="deepseek-benchmark-") as directory:
        payload = Path(directory) / "request.json"
        payload.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        process = subprocess.run(
            [
                "curl", "--disable", "--silent", "--show-error", "--max-time", "90",
                "--header", "@-", "--header", "Content-Type: application/json",
                "--data-binary", f"@{payload}", "--write-out", "\n%{http_code}", url,
            ],
            input=f"Authorization: Bearer {key}\n",
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
    if process.returncode:
        return {"error": f"curl {process.returncode}"}
    response, status = process.stdout.rsplit("\n", 1)
    if status != "200":
        return {"error": f"HTTP {status}"}
    try:
        data = json.loads(response)
        choice = data["choices"][0]
        return {
            "answer": (choice["message"].get("content") or "").replace(key, "[REDACTED]"),
            "finish_reason": choice.get("finish_reason"),
            "usage": data.get("usage"),
        }
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return {"error": "invalid response"}


def main() -> int:
    """交错运行基线和候选指令，将逐条结果写到标准输出。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="API 根地址，通常以 /v1 结尾")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--skill", type=Path, default=DEFAULT_SKILL)
    parser.add_argument("--cases", type=Path, help="JSON 对象，键为题号，值为题目")
    parser.add_argument("--base-system", default="你是一个通用助手。")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--max-tokens", type=int, default=3072)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8")) if args.cases else DEFAULT_CASES
    if not isinstance(cases, dict) or not cases or any(not isinstance(value, str) for value in cases.values()):
        parser.error("题目必须是非空的 JSON 对象，且值都是字符串")
    if args.repeats < 1 or args.max_tokens < 1:
        parser.error("repeats 和 max-tokens 必须大于零")
    key = (os.environ.get("DEEPSEEK_API_KEY") or getpass.getpass("API key: ")).strip()
    if not key or "\n" in key or "\r" in key:
        parser.error("需要有效的 API key")
    url = args.base_url.rstrip("/") + "/chat/completions"
    systems = {"baseline": args.base_system, "skill": args.base_system + "\n\n" + read_prompt(args.skill)}
    jobs = [(case, variant, repeat) for case in cases for variant in systems for repeat in range(args.repeats)]
    random.Random(1017).shuffle(jobs)

    def submit(job: tuple) -> dict:
        case, variant, repeat = job
        body = {
            "model": args.model,
            "max_tokens": args.max_tokens,
            "messages": [
                {"role": "system", "content": systems[variant]},
                {"role": "user", "content": cases[case]},
            ],
        }
        return {"case": case, "variant": variant, "repeat": repeat + 1, **complete(url, key, body)}

    first = submit(jobs[0])
    print(json.dumps(first, ensure_ascii=False), flush=True)
    if "error" in first:
        return 1
    had_error = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        for row in pool.map(submit, jobs[1:]):
            print(json.dumps(row, ensure_ascii=False), flush=True)
            had_error |= "error" in row
    return int(had_error)


if __name__ == "__main__":
    sys.exit(main())
