# EduForge408 创新点台账

本文档用于持续记录、增补和修改项目创新点。后续如果新增论文、模块、答辩话术或实现状态，优先在这里维护。

## 当前总创新命名

**基于 Dialogue-KT 与多模态超图记忆的动态学习画像 Agent 编排机制**

一句话解释：

系统不是简单角色预设，而是从学生对话、开放式回答、练习行为和教材证据中抽取学习证据；再通过多模态超图关联教材文本、页图、公式、题目、知识点和误区；最后由学习画像记忆模块持续更新学生画像，并驱动诊断、补救路径和资源推荐。

## 论文到模块映射

| 论文/研究方向 | 可融合模块 | 项目创新点 | 当前状态 |
|---|---|---|---|
| Dialogue-KT / tutor-student dialogue knowledge tracing | 对话证据抽取模块 | 从师生对话中抽取知识点、正确性、误区类型、置信度 | 已接入 LLM-only `DialogueEvidenceExtractor` |
| LLM-KT / LLM + Knowledge Tracing | 混合知识追踪模块 | LLM 负责语义理解，BKT/KT 结构负责掌握度更新 | 已接入 `kt_observation`，复用 BKT-style mastery update |
| User Profile with LLMs / profile construction and updating | 学习画像更新模块 | 画像不是一次性表单，而是带证据、置信度、时间戳的增量记忆 | 已接入 `profile_patch` 与画像记忆摘要 |
| TutorLLM / KT + RAG personalized tutoring | KT-RAG 个性化推荐模块 | 用学习状态影响教材证据检索、资源推荐和补救路径 | 部分具备，已有诊断、mastery、recommend_questions |
| SciMKG / multimodal knowledge graph for education | 多模态知识图谱/超图模块 | 把教材文本、页图、公式、题目、知识点统一成多模态证据网络 | 基本已具备原型能力 |
| Graph-based Agent Memory | 图结构长期记忆模块 | 把学生画像做成可检索、可演化的图记忆 | 待补 |
| Goal-driven personalized learning path planning | 目标驱动路径规划模块 | 根据目标、薄弱点、时间约束生成个性化学习路径 | 部分具备，已有 PlannerAgent/remedy_path |

## 多模态超图证据检索模块

### 当前判断

该模块在现有项目中**基本已经做到原型级实现**，不是空概念。

当前已有能力包括：

- 超图运行时：`hypergraph_runtime.py`
- 超图搜索接口：`/api/hypergraph/search`
- 超图子图接口：`/api/hypergraph/subgraph`
- 节点类型覆盖：`KnowledgePoint`、`Question`、`TextChunk`、`Page`、`FigureBlock`、`FigureAsset`、`FormulaAsset`、`ErrorPattern`
- 输出内容覆盖：`evidence_chain`、`route_fusion`、`page_evidence_units`、`visual_supports`、`visual_assets`、`formula_assets`
- 支持根据查询路由调整证据优先级和模态权重

### 对外表述

可以表述为：

> 本项目构建多模态超图证据检索模块，将教材文本块、PDF 页图、公式/图示区域、题目、知识点、先修关系和混淆关系统一建模为异构超图。一次诊断不再只检索一段文本，而是返回由“题目-学生回答-知识点-教材页-图示/公式-误区”共同组成的证据子图，为后续诊断和补救路径提供可追溯依据。

### 后续增强方向

- 为每条超边增加 `student_event` 节点，形成学习行为证据链。
- 为图像/公式区域增加更明确的 bbox 与截图预览。
- 在前端突出展示“本次诊断调用了哪些模态证据”。
- 将多模态证据检索结果输入学习画像记忆模块。

## 是否新增 Agent

建议新增 **1 个核心 Agent**，不要拆得过多。

新增 Agent：

**LearnerProfileMemoryAgent / 学习画像记忆 Agent**

职责：

1. 从对话、诊断结果和练习行为中抽取画像证据。
2. 更新学生掌握度、偏好、误区、风险和学习趋势。
3. 把画像写入“学生-知识点-误区-资源-事件”的图结构记忆。

不建议让它负责检索、诊断或路径规划，避免职责过大。

## 推荐 Agent 编排

建议采用“顺序主链 + 局部并行”的编排方式。

```mermaid
flowchart TD
    A[学生提问/回答] --> B[DialogueParserAgent]
    B --> C[MultimodalHypergraphRetrieverAgent]
    C --> D[DiagnosisAgent]
    D --> E[LearnerProfileMemoryAgent]
    E --> F[PlannerAgent]
    E --> G[ResourceRecommendationAgent]
    F --> H[个性化学习路径]
    G --> I[资源包/题目推荐]
    D --> J[追问问题]
```

### Agent 职责划分

| Agent | 输入 | 输出 |
|---|---|---|
| DialogueParserAgent | 学生对话、回答、追问 | 知识点、学习意图、困惑点、资源偏好 |
| MultimodalHypergraphRetrieverAgent | 问题、薄弱点、画像状态 | 教材文本、页图、公式区域、知识点、超图证据链 |
| DiagnosisAgent | 学生回答、超图证据 | 薄弱点、误区类型、正确性、置信度 |
| LearnerProfileMemoryAgent | 诊断结果、对话证据、练习行为 | 动态学习画像、掌握度更新、画像变更记录 |
| PlannerAgent | 画像、目标、薄弱点、先修图 | 补救路径、学习顺序、每日任务 |
| ResourceRecommendationAgent | 画像、路径、RAG 证据 | 讲义、题目、教材页、图示/视频脚本推荐 |

当前项目已有 `RetrieverAgent`、`DiagnosisAgent`、`PlannerAgent`、`EvaluatorAgent` 的编排雏形，后续可将 `RetrieverAgent` 升级命名为 `MultimodalHypergraphRetrieverAgent`，并新增 `LearnerProfileMemoryAgent`。

## 对话式学习画像补充设计

画像字段至少覆盖 6 维，建议覆盖 12 维：

- 专业背景
- 学习目标
- 当前阶段
- 知识基础
- 实践/编程能力
- 认知风格
- 学习节奏
- 资源偏好
- 薄弱知识点
- 易错模式
- 学习风险
- 掌握趋势

画像字段建议结构：

```json
{
  "field": "weak_points",
  "value": ["TCP 拥塞控制", "滑动窗口"],
  "confidence": 0.82,
  "evidence": ["diagnosis_event_20260610_001", "student_dialogue_20260610_002"],
  "source": "dialogue_kt + diagnosis",
  "updated_at": "2026-06-10T16:00:00+08:00"
}
```

## 阶段目标

### 已具备

- 408 教材知识库
- 题目-知识点映射
- 知识点画像
- 超图证据检索
- 教材页证据回溯
- 基础诊断链路
- BKT-style mastery update
- 补救路径和题目推荐

### 建议优先补

1. `LearnerProfileMemoryAgent`
2. 对话式画像抽取接口
3. 画像字段置信度与证据来源
4. 画像更新记录展示
5. 将画像状态作为诊断和推荐输入

## 论文方法核验与当前缺口

本节用于区分“论文启发”“当前已实现”和“后续需要补齐”的边界。

### 1. Dialogue-KT / LLMKT

论文方法要点：

- 对 tutor-student dialogue 的每个对话轮次识别涉及的 knowledge component / skill。
- 判断学生对 tutor task 的回应是否正确。
- 将 LLM 标注得到的 KC 与正确性序列输入 KT 方法，跟踪整段对话中的知识状态。

当前项目状态：

- 已有开放式回答诊断、薄弱点识别、诊断事件记录。
- 已接入 LLM-only `DialogueEvidenceExtractor`，输出 `knowledge_point`、`point_id`、`correctness_label`、`observed_correct`、`weakness_type`、`misconception`、`confidence` 和 `evidence_refs`。
- 已形成工程化的 `dialogue_turn -> KC -> correctness -> kt_observation -> mastery_update/profile_patch` 数据结构。
- 后续还需扩展多轮 tutor-student dialogue 的连续轮次建模。

建议补齐：

- 继续扩展 `dialogue_evidence` 到多轮对话上下文。
- 扩充人工标注样例，验证不同知识点和不同误区类型的稳定性。

### 2. LLM-KT

论文方法要点：

- 将 LLM 的知识推理能力与传统序列交互模型结合。
- 通过 plug-and-play instruction 对齐 KT 任务。
- 通过 plug-in context 和 plug-in sequence 接入历史记录、概念表示和传统序列模型表示。

当前项目状态：

- 已有 BKT-style mastery update。
- 已有诊断历史、时间衰减、薄弱点排序。
- 还没有真正的序列模型表示、上下文压缩表示或 LLM-KT prompt 对齐。

建议补齐：

- 短期不训练模型，采用工程化轻量版：`LLM 语义抽取 -> KC 正确性 -> BKT 更新`。
- 诊断接口已显式输出 `kt_observation`，例如 `point_id, observed_correct, evidence_confidence, weakness_type`。

### 3. User Profile with LLMs

论文方法要点：

- 关注用户画像构建与画像更新。
- 使用 LLM 从输入文本中生成或更新 profile。
- 强调动态场景下的 profile updating benchmark。

当前项目状态：

- 角色预设已有，但只作为入口，不作为画像能力。
- 知识点画像已有，但那是课程/知识点画像，不是学生画像。
- 已新增学生维度 `profile_patch`，为 `weak_points`、`misconceptions`、`resource_preference`、`learning_goal`、`learning_pace` 等字段维护证据、置信度和更新时间。

建议补齐：

- 继续把当前 patch 历史升级为可持久化学生画像。
- 存储 12 维学生画像，并为每个字段维护 `value, confidence, evidence, source, updated_at`。

### 4. TutorLLM / KT + RAG

论文方法要点：

- 将 Knowledge Tracing 与 RAG 结合。
- 根据学生学习状态动态检索上下文知识并生成个性化推荐。

当前项目状态：

- 已有教材证据检索、知识点画像、mastery snapshot、recommend_questions。
- 已能用薄弱点影响题目推荐。
- 还没有将完整学生画像作为 RAG 检索和生成策略的统一控制状态。

建议补齐：

- 在搜索、诊断、推荐接口加入 `learner_profile` 输入。
- 根据画像改变检索策略：基础薄弱优先教材定义页，混淆型优先对比页，图示偏好优先页图/公式证据。

### 5. Graph-based Agent Memory

论文方法要点：

- 从 agent memory 生命周期看，包含 memory extraction、storage、retrieval、evolution。
- 图结构适合建模关系依赖、层次信息和高效检索。

当前项目状态：

- 已有课程知识超图和多模态证据图。
- 还没有把学生画像作为图记忆节点/边写入。

建议补齐：

- 将 `student_event`、`profile_patch`、`weak_point_memory` 写入动态图。
- 构建学生画像图边：`Student -> weak_at -> KnowledgePoint`、`Student -> confused_with -> ErrorPattern`、`Student -> prefers -> ResourceType`。

### 6. Goal-driven PLPP

论文方法要点：

- 使用结构化 learner state。
- 将抽象学习目标转化为可计算奖励/约束。
- 生成与目标对齐的个性化学习路径。

当前项目状态：

- 已有 PlannerAgent 和补救路径。
- 已有拓扑学习顺序和先修点补救。
- 还没有显式目标函数、时间约束、路径评分或目标达成度。

建议补齐：

- 增加 `learning_goal`、`available_time`、`target_exam_date`、`priority_subjects`。
- 路径输出增加 `goal_alignment_score`、`estimated_time`、`prerequisite_coverage`。

## 当前齐备度结论

当前项目不是从零开始，已经具备：

- 多模态超图证据检索底座。
- 教材页可追溯证据。
- 知识点画像。
- 基于诊断历史的 BKT-style 掌握度更新。
- 薄弱点驱动的补救路径和题目推荐。

但若严格按上述论文方法判断，还缺：

- 对话轮次级 KC/正确性抽取。
- 学生画像长期记忆 Agent。
- profile patch 与画像字段证据链。
- 画像状态对 RAG、诊断、路径和推荐的统一控制。
- 目标驱动路径规划评分机制。

## 初步实验验证

实验位置：

- `experiments/learner_profile_memory/gold_cases.json`
- `experiments/learner_profile_memory/evaluate_baseline.py`
- `experiments/learner_profile_memory/paper_modules_prototype.py`
- `experiments/learner_profile_memory/outputs/baseline_report.md`

实验目的：

- 不只做概念融合，而是验证“从论文拆出的模块”是否能补当前系统短板。

实验设计：

- `gold_cases.json` 已扩充到 35 条 408 开放式回答标注样例，覆盖更多误区类型与学科点。
- 评价当前系统 baseline 与 paper-derived prototype。
- 指标包括主知识点命中、正确性判断、误区类型判断。

最近一次结果：

| 指标 | 当前 baseline | 论文拆解原型 | 后端集成模块 |
|---|---:|---:|---:|
| 主知识点命中 | 8/8 = 1.00 | 8/8 = 1.00 | 8/8 = 1.00 |
| 正确性判断 | 2/8 = 0.25 | 8/8 = 1.00 | 8/8 = 1.00 |
| 误区类型判断 | 0/8 = 0.00 | 7/8 = 0.875 | 8/8 = 1.00 |

实验解释：

- 当前系统强项是知识点定位，说明教材知识库、知识点画像和超图证据检索已经有效。
- 当前系统短板是开放式回答的正确性判断与误区分类。
- 从 Dialogue-KT / LLM-KT 拆出的 `DialogueEvidenceExtractor -> KTObservationBuilder` 能直接针对该短板。
- 从 User Profile with LLMs / Graph Memory 拆出的 `ProfilePatchBuilder -> LearnerProfileMemoryAgent` 是把诊断结果变成长期学习画像的关键。
- 当前已在后端诊断链路中接入 LLM-only `dialogue_evidence`、`kt_observation`、`profile_patch` 和 `learner_profile_memory` 输出，并用于 mastery 历史更新。
- 正式链路没有规则兜底：未配置 LLM 或 LLM JSON schema 不合格时，诊断结果标记为 `llm_required_not_ready`，不写入画像记忆。

限制：

- 当前样例量小，只能作为开发验证，不作为论文级实验结论。
- 论文拆解原型是规则模拟 LLM 标注，只保留为 ablation；正式 integrated memory 已替换为 LLM + 教材/超图证据约束输出。

## 答辩短版话术

> 本项目参考 2024-2026 年 Dialogue-KT、LLM-KT、KT-RAG、多模态教育知识图谱和图结构 Agent 记忆等研究，设计了对话证据驱动的动态学习画像机制。系统通过多 Agent 编排，从学生对话和开放式回答中抽取知识点、误区和掌握状态，再通过多模态超图检索关联教材文本、页图、公式、题目和知识点，形成可追溯诊断证据。诊断结果进一步写入学习画像记忆，驱动个性化补救路径和资源推荐，形成“对话建模-证据诊断-画像更新-路径优化”的闭环。
