# deepseek-flash-efficiency

给 **DeepSeek-V4.1-Flash-1017** 用的提效 Skill：在不降低正确率的前提下少用 token。

它有两部分：

- **一段很短的系统指令**（[skill/SKILL.md](skill/SKILL.md)），让模型按任务复杂度决定答多细。
- **一组调用端做法**（[skill/references/](skill/references/)），比如按任务调推理强度、预先提供资料、校验通过就由本机收尾。实测下来，大部分节省来自这一部分。

## 实测结果

全部在同一个 DeepSeek-V4.1-Flash-1017 接口上做 A/B 对照，题目都是合成数据。

| 场景 | 规模 | token 变化 | 通过率 |
|---|---|---:|---|
| 普通问答 / 写作 / 分析 | 120 题 | -2.8% | 110 → 114 / 120 |
| 只读 Agent 查记录 | 168 题 | -70.4% | 165 → 168 / 168 |
| 本机文件修改 | 42 题 | -58.9%（预读点名文件再 -20.7%） | 42/42 → 42/42 |
| 终端命令（沙箱） | 36 题 × 4 方案 | **-61.5%** | 36/36 → 36/36 |

几点结论：

- **只改提示词，收益有限**，通常只省几个百分点。
- **调用端的做法才是大头**：预先给资料、合并操作、验收通过后由本机收尾，省掉模型重复读取和最后写总结的那几轮。
- 关闭推理（`reasoning_effort: "none"`）只适合逐字提取和去重这类任务，用在计算题上会答错。

## 目录

```
skill/
  SKILL.md                 系统指令本体
  references/
    api-params.md          按任务类型选择 reasoning_effort
    agent-records.md       只读 Agent：预取关联记录、缺证时停止重复查询
    local-files.md         本机文件：文件清单、apply_changes 一次提交、本机收尾
    terminal.md            终端命令：输出压缩、首条消息附项目信息、验收后收尾
    test-cases.md          批量操作测试用例的写法
  scripts/                 调用端辅助函数和问答 benchmark
eval/terminal/             终端命令评测：题目、脚本、144 条逐题结果
```

## 怎么用

**作为 Skill：** 把 `skill/` 目录放进支持 SKILL.md 的工具的 skills 目录。

**直接接 API：** 把 SKILL.md 正文（`---` 之后的部分）追加到系统消息里。再按任务类型参考 `references/` 下对应的文档，改调用端。

**复现终端评测**（只支持 macOS，依赖 `sandbox-exec`）：

```bash
cd eval/terminal
DEEPSEEK_BASE_URL=https://your-endpoint/v1 DEEPSEEK_MODEL=你的模型名 python3 term_eval.py --workers 12
```

API key 从环境变量 `DEEPSEEK_API_KEY` 读取，没设置就在运行时提示输入。模型执行的命令只能写临时项目目录，不能联网，也读不到 `/Users` 下的文件。测试中模型曾从 `ls -la` 的属主名猜出主目录并尝试进入，所以读取也要拦住。

## 局限

- 测试题都是合成数据，换到你的真实业务上请先自己跑一遍对照。
- 终端评测没有覆盖联网安装、长时间运行的命令和没有验收脚本的开放任务。
- 「本机收尾」的前提是验收命令能覆盖用户的全部要求。验收太松时，模型可能用改接口之类的方式凑过验收。

## 版权

版权所有 © 2026 仓库作者，保留所有权利。

欢迎阅读、下载、在自己的项目里试用。未经许可，请不要修改后再发布，也不要用于商业分发。
