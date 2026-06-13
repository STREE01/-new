# Critic Agent 论文抽取笔记

- 状态：`downloaded_and_text_extracted`
- 提取时间：`2026-06-11`
- 提取方式：`pypdf` 文本抽取后转 Markdown
- 临时源文件：`C:\Users\stree\AppData\Local\Temp\critic_2305_11738.pdf`
- 论文：`CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing`（ICLR 2024）

## 核心结论

- 论文主张不是让 LLM 盲目自我反思，而是先调用外部工具做验证，再根据反馈修正答案。
- 关键流程是 `verify -> critique -> correct`，并且可以迭代执行。
- 论文强调：没有外部反馈时，纯自我纠错并不稳定，甚至可能退化。

## 与当前项目的对应关系

- 我们没有直接复刻通用 CRITIC 框架，而是抽取其中最适合比赛链路的一层：`evidence-grounding critic`。
- 当前 `CriticAgent` 的职责是：
  - 检查 `structured_diagnosis.evidence_refs` 是否真的存在于超图/页证据中；
  - 检查主诊断知识点是否能在当前证据包中落地；
  - 检查路由是否与薄弱类型基本对齐。
- 这对应论文里“用外部证据约束修正”的思想，但实现上是教育场景下的定制裁剪版。

## 已落地模块边界

- 已实现：
  - `grounded / partially_grounded / unsupported` 三档裁决；
  - `missing_evidence_refs`、`unsupported_claims`、`evidence_ref_integrity`；
  - 对 `unsupported` 诊断触发拒收，避免把无依据结论写进画像。
- 未实现：
  - 论文中的多轮工具交互式再生成；
  - 自动改写答案后的再次验证闭环；
  - 面向开放 QA / 数学程序 / 毒性控制的通用 Critic 任务框架。

## 对工程设计的约束

- 当前 Critic 只能被描述为：`evidence-integrity checker`。
- 不应宣传为“完整复现 CRITIC 论文”。
- 答辩时可以诚实表述为：
  - “我们吸收了 CRITIC 的 verify-then-correct 思路，在教育诊断链路里先做证据落地校验，再决定是否接受 LLM 诊断。”
