# CLT 多模态资源生成笔记

- 状态：`metadata_only_fulltext_blocked`
- 更新时间：`2026-06-11`
- 元数据文件：`C:\Users\stree\AppData\Local\Temp\openalex_clt.json`
- 目标论文主题：`Implications of Cognitive Load Theory for Multimedia Learning`

## 当前拿到的证据

- 通过 OpenAlex 拿到了 2005、2014、2021 三个版本的条目元数据。
- 元数据摘要清楚表明：
  - CLT 关注人类认知架构；
  - 可用于推断教学设计优劣；
  - 与 multimedia instruction 密切相关。
- 2005 版本显示存在绿色开放获取线索，但实际访问仓储页面时出现 `503`，未成功拿到全文。

## 当前工程中可以诚实落地的部分

- 可以使用“受 CLT 启发的多模态脚手架控制项”，例如：
  - `signaling`
  - `segmenting`
  - `worked_example_first`
  - `modality_balance`
- 可以把这些控制项作为资源推荐器的启发式参数，而不是论文复现宣称。

## 明确不能夸大的部分

- 当前不能宣称：
  - 已完成 CLT 全文阅读与复现；
  - 已构建论文级别的 CLT 多模态资源生成引擎；
  - 当前控制项已经过严格实验验证。

## 当前项目里的正确表述

- 当前 `ResourceRecommendationAgent` 是：
  - `heuristic_multimodal_scaffold_v1`
  - 受脚手架综述与 CLT 元数据启发
  - 但 `CLT full-text grounding` 仍未完成

## 后续补齐建议

- 优先拿到 CLT 相关章节全文，再做：
  - 原则到资源模板的逐条映射；
  - 图文/公式/例题组合规则的证据化；
  - 前端展示“该资源卡片使用了哪些 CLT 原则”。
