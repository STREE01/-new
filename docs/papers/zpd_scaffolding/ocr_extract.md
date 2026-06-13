# ZPD / Scaffolding 论文抽取笔记

- 状态：`downloaded_and_text_extracted`
- 提取时间：`2026-06-11`
- 提取方式：`pypdf` 文本抽取后转 Markdown
- 临时源文件：`C:\Users\stree\AppData\Local\Temp\scaffolding_2010.pdf`
- 论文：`Scaffolding in Teacher Student Interaction: A Decade of Research`（2010 review）

## 核心结论

- 综述将脚手架归纳为三个关键特征：
  - `contingency`：支持要贴合学生当前水平；
  - `fading`：支持要逐步撤离；
  - `transfer of responsibility`：控制权逐步交给学生。
- 论文认为脚手架总体有效，但难点在于测量与量化。
- 论文把 ZPD 视为支架设计的理论背景：支持应落在“学生独立做不到，但在引导下能做到”的区间。

## 与当前项目的对应关系

- 当前题目推荐中的 ZPD 不是直接论文复现，而是一个工程化近似：
  - 用 BKT 掌握度估计学生当前水平；
  - 用 `expected_correct` 落在 `[0.35, 0.75]` 区间作为“最近区”启发式标准；
  - 题目排序优先保留 `within_zpd` 的候选。
- 当前多模态资源卡片中的脚手架控制项也借用了综述思想：
  - `segmenting`
  - `worked_example_first`
  - `signaling`
  - `pretraining`

## 已落地模块边界

- 已实现：
  - `zpd_fit`、`zpd_label`、`zpd_distance`；
  - API 返回 `zpd_range`、`zpd_candidate_count`、`zpd_item_count`、`zpd_coverage_ratio`；
  - 前端展示 ZPD 覆盖比例；
  - 资源推荐里按薄弱类型切换脚手架策略。
- 未实现：
  - 基于真实学生作答日志拟合的动态能力估计；
  - 更细粒度的 fading 计划；
  - 严格的教师—学生交互脚手架测量框架。

## 对工程设计的约束

- 当前 ZPD 推题应描述为：`expected-correct band heuristic`。
- 不应宣称已经完成教育心理学意义上的完整 ZPD 测量。
- 答辩时建议表述为：
  - “我们把 ZPD 落成了一个可运行的推荐约束，先用掌握度和预测正确率把题目限制在不过难也不过易的区间内。”
