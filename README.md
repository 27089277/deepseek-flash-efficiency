# deepseek-flash-efficiency

给 **DeepSeek-V4.1-Flash-1017** 用的提效 Skill：**装上就能用**，少用 token，正确率不降。

## 装上就用

**放进支持 Skill 的工具**（Codex、Claude Code 等）：

```bash
git clone git@github.com:27089277/deepseek-flash-efficiency.git
cp -R deepseek-flash-efficiency/skill ~/.codex/skills/deepseek-flash-efficiency
```

Claude Code 放在 `~/.claude/skills/deepseek-flash-efficiency`。

**直接调 API**：把 [skill/SKILL.md](skill/SKILL.md) 里 `---` 之后的正文追加到系统消息末尾。

Skill 会让模型自己判断情况：
- **简单问题**直接给答案。
- **复杂问题**先核对依据和约束，再作答。
- **用工具时**第一次调用就把信息看全，已读的不再重读，合并步骤，长输出只截取需要的部分，验收通过就停。

## 实测效果（只装 Skill，不改任何代码）

在同一个 DeepSeek-V4.1-Flash-1017 接口上做 A/B 对照，题目都是合成数据。

**终端任务**：36 道沙箱题，覆盖修测试、离线装依赖、git 提交、日志统计、C 编译修错和改配置。旧版和当前版各跑两批，下表取平均；“不装 Skill”只跑了一批。

| | 不装 Skill | 旧版 Skill | **当前版** |
|---|---:|---:|---:|
| 通过 | 36/36 | 36/36 | **36/36** |
| 总 token | 307,634 | 250,658 | **197,005** |
| 比不装 | — | -18.5% | **-36.0%** |

**普通问答**：120 道题，覆盖计算、提取、去重、改写、澄清、写测试清单等。

| | 不装 Skill | 旧版 Skill | **当前版** |
|---|---:|---:|---:|
| 通过 | 110/120 | 112/120 | **117/120** |
| 总 token | 59,599 | 56,870 | 62,989 |

普通问答上，当前版每题平均多用约 50 token，主要是系统指令变长了。换来的是通过数从 110 升到 117，其中“写测试清单”一类从 0/10 升到 9/10。终端和工具任务一次就要几千 token，在那里省下的量远大于这点开销。

我们也试过把工具规则压缩成一句。普通问答省了一点，但在同一批终端题里，相比旧版的节省从 22% 降到 15%，所以没有采用。

## 想再省更多：改调用端（可选）

Skill 改得了模型的行为，改不了你的程序怎么发请求。如果你能改调用代码，[skill/references/](skill/references/) 里还有几种做法，实测能再省一大截：

| 场景 | 文档 | 做法 | 实测 |
|---|---|---|---|
| 终端命令 | `terminal.md` | 首条消息附项目信息，压缩输出，验收通过后由程序收尾 | 比基线 -61.5% |
| 本机文件 | `local-files.md` | 一次提交全部修改，校验通过后由程序收尾 | -58.9% |
| Agent 查记录 | `agent-records.md` | 预先取齐必查记录，缺证时停止重复查询 | -70.4% |
| 逐字提取、去重 | `api-params.md` | `reasoning_effort: "none"` | 约少一半 |

关闭推理只适合提取和去重，用在计算题上会答错。

## 目录

```
skill/                     Skill 本体（SKILL.md + references + scripts）
eval/pure-skill/           只装 Skill 的对照：各版指令、终端两批结果、120 道问答结果
eval/terminal/             终端评测脚本、题目和调用端方案的 144 条结果
```

复现终端评测（只支持 macOS，依赖 `sandbox-exec`）：

```bash
cd eval/terminal
DEEPSEEK_BASE_URL=https://your-endpoint/v1 DEEPSEEK_MODEL=你的模型名 python3 term_eval.py --workers 12
```

API key 从环境变量 `DEEPSEEK_API_KEY` 读取。测试中，模型执行的命令只能写临时项目目录，不能联网，也读不到 `/Users` 下的文件。测试时模型曾从 `ls -la` 显示的文件属主猜出主目录并尝试进入，所以读取也必须拦住。

## 局限

- 题目都是合成数据。用到真实业务前，请先自己跑一遍对照。
- 普通问答 120 题重复跑了两次，结果完全一样，说明接口对相同请求的输出是确定的。终端题两批之间有 4%–7% 的波动。
- 没有覆盖联网安装、长时间运行的命令，以及没有验收方式的开放任务。

## 版权

版权所有 © 2026 仓库作者，保留所有权利。

欢迎阅读、下载、在自己的项目里试用。未经许可，请不要修改后再发布，也不要用于商业分发。
