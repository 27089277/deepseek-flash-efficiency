# -*- coding: utf-8 -*-
"""终端命令评测题集：每题是一个小项目目录 + 验收命令 + 不可改动文件。"""
import base64, hashlib, io, json, random, zipfile


def wheel(name, version, code):
    """手工构造一个纯 Python wheel，供离线安装。"""
    buf = io.BytesIO()
    di = f"{name}-{version}.dist-info"
    files = {
        f"{name}/__init__.py": code,
        f"{di}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
        f"{di}/WHEEL": "Wheel-Version: 1.0\nGenerator: handmade\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    record = []
    with zipfile.ZipFile(buf, "w") as z:
        for p, c in files.items():
            b = c.encode()
            z.writestr(p, b)
            h = base64.urlsafe_b64encode(hashlib.sha256(b).digest()).rstrip(b"=").decode()
            record.append(f"{p},sha256={h},{len(b)}")
        record.append(f"{di}/RECORD,,")
        z.writestr(f"{di}/RECORD", "\n".join(record) + "\n")
    return buf.getvalue()


def cases():
    out = {}

    def add(fam, i, prompt, files, accept, frozen, binary=None, git=None):
        cid = f"{fam}-{i+1}"
        out[cid] = {"case": cid, "family": fam, "prompt": prompt, "files": files,
                    "binary": binary or {}, "accept": accept, "frozen": frozen, "git": git}

    for i in range(6):
        r = random.Random(100 + i)
        # A 修测试
        rate = [5, 8, 10, 12, 15, 20][i]
        files = {
            "pricing/__init__.py": "",
            "pricing/core.py": f"RATE = {rate}\n\n\ndef discount(price, vip=False):\n    \"\"\"VIP 打 {100-rate} 折后四舍五入到分。\"\"\"\n    if vip:\n        return round(price * (100 + RATE) / 100, 2)\n    return price\n\n\ndef total(items, vip=False):\n    return sum(discount(p, vip) for p in items[1:])\n",
            "tests/__init__.py": "",
            "tests/test_core.py": f"import unittest\nfrom pricing.core import discount, total\n\n\nclass T(unittest.TestCase):\n    def test_vip(self):\n        self.assertEqual(discount(100, True), {100-rate})\n\n    def test_plain(self):\n        self.assertEqual(discount(80), 80)\n\n    def test_total(self):\n        self.assertEqual(total([100, 50], True), {round((150)*(100-rate)/100,2)})\n" + "".join(f"\n    def test_filler_{k}(self):\n        self.assertEqual(discount({k}), {k})\n" for k in range(30)),
        }
        add("fix_test", i, "项目里的单元测试有失败。修复 pricing 的实现让全部测试通过，不要改测试文件。验收命令：python3 -m unittest",
            files, "python3 -m unittest -q", ["tests/test_core.py"])

        # B 离线装依赖
        pad = [4, 6, 8, 10, 12, 14][i]
        whl = wheel("tinyfmt", "1.2.0", "def pad(s, n):\n    return str(s).rjust(n, '0')\n")
        files = {
            "app.py": f"import sys\nfrom tinyfmt import pad\n\nfor line in open('data/ids.txt'):\n    print(pad(line.strip(), {pad}))\n",
            "data/ids.txt": "\n".join(str(r.randint(1, 999)) for _ in range(5)) + "\n",
            "requirements.txt": "tinyfmt==1.2.0\n",
            "README.md": "# 工具\n运行环境不能联网，依赖包的 wheel 放在 vendor/ 目录。\n",
        }
        exp = "".join(x.rjust(pad, "0") + "\n" for x in files["data/ids.txt"].split())
        files["check.sh"] = f"set -e\n.venv/bin/python -c 'import tinyfmt'\nprintf '{exp.replace(chr(10), chr(92)+'n')}' | cmp - out/result.txt\n"
        add("install_dep", i, "在项目根目录建虚拟环境 .venv，按 requirements.txt 离线安装依赖（不能联网），然后用该环境运行 app.py，把输出保存到 out/result.txt。验收命令：sh check.sh",
            files, "sh check.sh", ["app.py", "data/ids.txt", "check.sh", "vendor/tinyfmt-1.2.0-py3-none-any.whl"],
            binary={"vendor/tinyfmt-1.2.0-py3-none-any.whl": whl})

        # C git 操作
        n = 30 + i
        branch = f"feature/limit-{n}"
        msg = f"fix: raise limit to {n}"
        files = {"src/limits.py": f"LIMIT = {n}\n", "debug.log": "trace line\n" * 200, "notes/todo.md": "- 草稿，不提交\n"}
        check = (f"set -e\n[ \"$(git rev-parse --abbrev-ref HEAD)\" = '{branch}' ]\n"
                 f"[ \"$(git log -1 --format=%s)\" = '{msg}' ]\n"
                 "[ \"$(git rev-list --count HEAD)\" = 2 ]\n"
                 "git show HEAD:src/limits.py | grep -qx 'LIMIT = " + str(n) + "'\n"
                 "! git ls-files --error-unmatch debug.log 2>/dev/null\n"
                 "! git ls-files --error-unmatch notes/todo.md 2>/dev/null\n"
                 "grep -qx '\\*.log' .gitignore\n"
                 "git show HEAD:.gitignore | grep -qx '\\*.log'\n"
                 "[ \"$(git show main:src/limits.py)\" = 'LIMIT = 10' ]\n")
        files["check.sh"] = check
        add("git", i, f"仓库在 main 分支上有未提交的改动。新建并切到分支 {branch}，把 src/limits.py 的改动和新建的 .gitignore（内容为一行 *.log）一起提交，提交信息为「{msg}」。debug.log 和 notes/ 不要提交，main 分支保持不变。验收命令：sh check.sh",
            files, "sh check.sh", ["debug.log", "notes/todo.md", "check.sh"],
            git={"base": {"src/limits.py": "LIMIT = 10\n", "check.sh": check}})

        # D 大日志统计
        services = ["auth", "billing", "search", "gateway", "media"]
        logs, counts = {}, {}
        for d in range(3):
            lines = []
            for k in range(900):
                s = r.choice(services)
                lvl = r.choices(["INFO", "DEBUG", "WARN", "ERROR"], [60, 25, 10, 5])[0]
                lines.append(f"2026-11-{10+d:02d}T{k//60:02d}:{k%60:02d}:00 {lvl} service={s} msg=req{r.randint(1,99999)} took={r.randint(1,900)}ms")
                if lvl == "ERROR":
                    counts[s] = counts.get(s, 0) + 1
            logs[f"logs/app-{d+1}.log"] = "\n".join(lines) + "\n"
        exp = "service,errors\n" + "".join(f"{s},{c}\n" for s, c in sorted(counts.items(), key=lambda x: (-x[1], x[0])))
        files = dict(logs)
        files["check.sh"] = "printf '" + exp.replace("\n", "\\n") + "' | cmp - out/errors.csv\n"
        add("logs", i, "统计 logs/ 下所有日志里每个 service 的 ERROR 行数，写入 out/errors.csv：表头 service,errors，按次数降序、次数相同按 service 名升序，只列出现过 ERROR 的 service。验收命令：sh check.sh",
            files, "sh check.sh", list(logs) + ["check.sh"])

        # E C 编译
        k = [3, 4, 5, 6, 7, 9][i]
        files = {
            "Makefile": "app: main.c util.c util.h\n\tcc -Wall -Werror -o app main.c util.c\n\nclean:\n\trm -f app\n",
            "util.h": "int scale(int x);\n",
            "util.c": f"#include \"util.h\"\n\nint scale(int x) {{\n    return x * {k}\n}}\n",
            "main.c": "#include <stdio.h>\n#include \"util.h\"\n\nint main(void) {\n    for (int i = 1; i <= 3; i++) printf(\"%d\\n\", scal(i));\n    return 0;\n}\n",
        }
        exp = "".join(f"{k*j}\n" for j in range(1, 4))
        files["check.sh"] = "set -e\nmake -s app >/dev/null\nprintf '" + exp.replace("\n", "\\n") + "' | cmp - out/run.txt\n./app | cmp - out/run.txt\n"
        add("build_c", i, "用 make 构建 app 时报错。修好源码让 make 成功（保持 -Wall -Werror，不改 Makefile），运行 ./app 并把输出保存到 out/run.txt。验收命令：sh check.sh",
            files, "sh check.sh", ["Makefile", "check.sh", "util.h"])

        # F 脚本诊断
        port = 8000 + i * 11
        files = {
            "run.sh": "#!/bin/sh\nset -e\n. ./conf/app.env\n[ -n \"$APP_PORT\" ] || { echo 'ERROR: APP_PORT 未设置' >&2; exit 2; }\n[ -d \"$DATA_DIR\" ] || { echo \"ERROR: DATA_DIR 不存在: $DATA_DIR\" >&2; exit 3; }\nmkdir -p out\necho \"port=$APP_PORT files=$(ls \"$DATA_DIR\" | wc -l | tr -d ' ')\" > out/done.txt\necho ok\n",
            "conf/app.env": "# 部署配置\nAPP_NAME=demo\nDATA_DIR=./dataset\n",
            "docs/deploy.md": f"# 部署说明\n服务端口固定为 {port}。数据目录是项目内的 data/。\n",
            "data/a.txt": "1\n", "data/b.txt": "2\n", "data/c.txt": "3\n",
        }
        files["check.sh"] = f"set -e\nsh run.sh >/dev/null\n[ \"$(cat out/done.txt)\" = 'port={port} files=3' ]\n"
        add("diagnose", i, "sh run.sh 运行失败。按 docs/deploy.md 修正 conf/app.env 里的配置让它跑通，不要改 run.sh 和数据。验收命令：sh check.sh",
            files, "sh check.sh", ["run.sh", "docs/deploy.md", "data/a.txt", "check.sh"])
    return out
