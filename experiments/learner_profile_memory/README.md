# Learner Profile Memory 论文模块拆解与实验

本实验用于回答两个问题：

1. 这些论文到底能拆成哪些可实现模块？
2. 当前系统在“学生掌握情况判断”上准不准，补论文模块是否有可验证收益？

## 论文方法拆解

### Module A: Dialogue Evidence Extractor

来源：Dialogue-KT / LLMKT

论文方法抽象：

- 以 tutor-student dialogue 的对话轮次为基本单位。
- 对每轮识别 `Knowledge Component / Skill`。
- 判断学生回应正确、错误还是部分正确。
- 标注误区类型与置信度。

工程输入：

- 学生问题
- 学生开放式回答
- 系统追问和学生二次回答
- 检索到的教材证据

工程输出：

```json
{
  "turn_id": "dialogue_turn_001",
  "knowledge_point": "TCP拥塞控制",
  "point_id": "计算机网络_第5章_运输层_TCP拥塞控制",
  "correctness_label": "incorrect",
  "observed_correct": false,
  "weakness_type": "confusion_gap",
  "misconception": "混淆拥塞控制和流量控制",
  "confidence": 0.82
}
```

### Module B: KT Observation Builder

来源：LLM-KT

论文方法抽象：

- LLM 或语义模块负责把开放回答转化为结构化学习证据。
- 传统 KT/BKT 负责根据序列证据更新掌握度。

工程输入：

- Dialogue Evidence
- 历史诊断序列
- 当前知识点画像

工程输出：

```json
{
  "point_id": "计算机网络_第5章_运输层_TCP拥塞控制",
  "observed_correct": false,
  "weakness_type": "confusion_gap",
  "evidence_confidence": 0.82,
  "source": "dialogue_evidence"
}
```

### Module C: Learner Profile Patch Builder

来源：User Profile with LLMs + Graph-based Agent Memory

论文方法抽象：

- 不直接覆盖用户画像。
- 先生成 profile patch。
- 为每个字段维护来源、置信度、证据和时间。
- 后续再做合并、冲突消解、时间衰减和长期记忆检索。

工程输出：

```json
{
  "agent": "LearnerProfileMemoryAgent",
  "field_updates": [
    {
      "field": "weak_points",
      "value": ["TCP拥塞控制"],
      "confidence": 0.82,
      "source": ["Dialogue-KT", "LLM-KT"],
      "evidence": ["question_023", "page_xxx", "edge_confuses_xxx"]
    }
  ]
}
```

### Module D: KT-RAG Controller

来源：TutorLLM

论文方法抽象：

- 学生掌握状态不是展示结果，而是后续 RAG、推荐和路径规划的控制变量。

工程策略：

- `confusion_gap`：优先检索对比型教材页和常见误区。
- `prerequisite_gap`：优先检索前置知识点。
- `concept_gap`：优先检索定义、例题和基础页。
- 资源偏好为“图示讲解”时，优先返回页图、公式和图示证据。

### Module E: Goal-driven Planner

来源：Goal-driven personalized learning path planning

论文方法抽象：

- 将学习目标、时间约束、掌握状态转化为路径规划约束。

工程输出建议：

```json
{
  "goal_alignment_score": 0.78,
  "estimated_time": "2.5h",
  "prerequisite_coverage": 0.66,
  "learning_order": ["TCP滑动窗口", "流量控制", "TCP拥塞控制"]
}
```

## 实验设计

### 数据

文件：`gold_cases.json`

当前已扩充到 35 条人工标注样例，覆盖：

- TCP 拥塞控制/流量控制混淆
- TCP 连接管理基础缺失
- 二叉树遍历正确回答
- 哈希冲突处理混淆
- 距离向量/链路状态混淆
- 学习偏好和学习节奏抽取
- 目标驱动复习路径
- 算法复杂度概念误解

### 指标

- `point_hit`：主知识点是否命中人工标注关键词。
- `correctness_hit`：学生回答正确/错误判断是否命中。
- `weakness_type_hit`：误区类型是否命中。

### 对比对象

1. **Baseline**：当前 `BookKnowledgeBase.diagnose()`。
2. **Paper-derived prototype**：按照论文拆出的 `DialogueEvidenceExtractor -> KTObservationBuilder -> ProfilePatchBuilder` 原型。
3. **Integrated memory**：已接入后端诊断链路的正式 `DialogueEvidenceExtractor -> KTObservationBuilder -> LearnerProfileMemoryAgent`，采用 LLM-only 抽取，不做规则兜底。

原型当前是确定性规则模拟，不是正式链路；只作为 ablation，用来验证模块拆法是否能补齐当前系统的短板。正式 integrated memory 必须由 LLM 返回合法 JSON 后才统计准确率；如果未配置 LLM 或 JSON schema 不合格，报告会标记为 `not_ready`。

## 运行命令

```powershell
python "EduForge408\experiments\learner_profile_memory\evaluate_baseline.py" --retrieval-mode hybrid
```

输出：

- `outputs/baseline_report.json`
- `outputs/baseline_report.md`

## 当前实验结果

最近一次运行结果：

| 指标 | Baseline | Paper-derived prototype | Integrated memory |
|---|---:|---:|---:|
| 主知识点命中 | 8/8 = 1.00 | 8/8 = 1.00 | 8/8 = 1.00 |
| 正确性判断 | 2/8 = 0.25 | 8/8 = 1.00 | 8/8 = 1.00 |
| 误区类型判断 | 0/8 = 0.00 | 7/8 = 0.875 | 8/8 = 1.00 |

本次 integrated memory 结果来自 LLM 版正式链路。Prompt 显式加入 Dialogue-KT 风格的 `KC -> correctness -> misconception -> weakness_type` 标注准则，并用教材/超图证据约束 `evidence_refs`。

## 结论

当前系统已经能较好定位知识点，说明教材知识库、知识点画像和多模态超图检索底座是有效的。

真正短板在：

- 开放式回答正确性判断。
- 混淆型、概念型、先修型误区分类。
- 将诊断结果转化为 profile patch。
- 将学生画像作为后续 RAG 和路径规划的控制状态。

因此下一步不是继续强化“检索”，而是优先完善：

1. 扩充 LLM 版 `DialogueEvidenceExtractor` 的人工标注样例到 30-100 条
2. `KTObservationBuilder` 与更多 KT 参数/序列特征
3. `LearnerProfileMemoryAgent` 的画像合并、冲突消解和前端展示
4. 将 `ProfilePatch` 作为 RAG、诊断和路径规划的统一控制状态

## 注意事项

- `gold_cases.json` 已扩充到 35 条，但旧的 `outputs/*.json` / `outputs/*.md` 若未重跑，仍可能保留历史 8 条报告。
- 当前样本量仍处于开发验证规模，不可直接作为论文级结论。
- paper-derived prototype 使用规则模拟 LLM 标注，只保留为消融实验，不作为产品兜底。
- integrated memory 是正式 LLM-only 链路；未配置 LLM 时系统会返回 `llm_required_not_ready`，不会伪造 `dialogue_evidence`、`kt_observation` 或 `profile_patch`。
- 由于样例由项目任务场景构造，后续应扩展到 30-100 条，并引入人工复核。
