import { useCallback, useEffect, useMemo, useState } from "react";
import KnowledgeGraphExplorer from "./KnowledgeGraphExplorer.jsx";

const PROFILE_STORAGE_KEY = "eduforge408-profile";

const ROLE_PRESETS = {
  student: {
    role: "student",
    label: "学生端",
    major: "计算机类",
    course: "408统考",
    stage: "初次上手",
    goal: "定位掌握不足",
    headerTitle: "把不会的地方，落到一张可追溯的知识图上。",
    headerKicker: "408 学情诊断",
    primaryAction: "开始诊断",
    gateNote: "",
  },
  teacher: {
    role: "teacher",
    label: "教师 / 教研端",
    major: "课程与教研",
    course: "408资源建设",
    stage: "教研协同",
    goal: "维护课程与题库映射",
    headerTitle: "把教材、题目和知识点组织成可持续维护的课程底座。",
    headerKicker: "教师 / 教研工作台",
    primaryAction: "查看证据",
    gateNote: "",
  },
  admin: {
    role: "admin",
    label: "管理端",
    major: "系统治理",
    course: "平台运行",
    stage: "全局巡检",
    goal: "统一治理权限与模型配置",
    headerTitle: "围绕权限、模型和任务流，保持整套系统稳定运行。",
    headerKicker: "系统治理看板",
    primaryAction: "查看图谱",
    gateNote: "",
  },
};

const DEFAULT_QUESTION = "TCP 滑动窗口中，发送窗口什么时候可以向前移动？";
const DEFAULT_ANSWER = "收到确认就移动。";
const DEFAULT_QUERY = "滑动窗口 确认 发送窗口";
const DEFAULT_WEAK_POINT = "TCP可靠传输";

function readStoredProfile() {
  try {
    const raw = window.localStorage.getItem(PROFILE_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeStoredProfile(profile) {
  window.localStorage.setItem(PROFILE_STORAGE_KEY, JSON.stringify(profile));
}

function removeStoredProfile() {
  window.localStorage.removeItem(PROFILE_STORAGE_KEY);
}

function buildQuery(params) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === "") return;
    search.set(key, String(value));
  });
  const query = search.toString();
  return query ? `?${query}` : "";
}

async function requestJson(path, options = {}) {
  const response = await fetch(path, options);
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const detail = payload?.detail ?? payload?.message ?? payload;
    const message =
      typeof detail === "string"
        ? detail
        : detail?.message || detail?.fallback_reason || JSON.stringify(detail || payload);
    throw new Error(message || `Request failed: ${response.status}`);
  }
  return payload;
}

function shortText(text, size = 140) {
  const value = String(text || "").trim();
  return value.length > size ? `${value.slice(0, size)}...` : value;
}

function percent(value) {
  return `${Math.round((Number(value) || 0) * 100)}%`;
}

function normalizeText(text) {
  return String(text || "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "");
}

function riskTone(level) {
  if (level === "high") return "warn";
  if (level === "medium") return "mid";
  if (level === "ok" || level === "low" || level === "enabled" || level === "ready") return "ok";
  return "neutral";
}

function confidenceTone(level) {
  if (level === "page_only") return "warn";
  if (level === "weak" || level === "medium") return "mid";
  if (level === "strong" || level === "high") return "ok";
  return "neutral";
}

function overallTone(score) {
  if ((Number(score) || 0) >= 0.8) return "ok";
  if ((Number(score) || 0) >= 0.65) return "mid";
  return "warn";
}

function criticTone(verdict) {
  if (verdict === "grounded") return "ok";
  if (verdict === "partially_grounded") return "mid";
  if (verdict === "unsupported") return "warn";
  return "neutral";
}

function zpdTone(label) {
  if (label === "within_zpd") return "ok";
  if (label === "too_easy") return "mid";
  if (label === "too_hard") return "warn";
  return "neutral";
}

function nodeStatusLabel(status) {
  if (status === "focus") return "当前薄弱焦点";
  if (status === "related") return "关联链路";
  if (status === "recent") return "最近命中";
  return "知识点画像";
}

function nodeStatusTone(status) {
  if (status === "focus") return "warn";
  if (status === "related") return "ok";
  if (status === "recent") return "mid";
  return "neutral";
}

function runtimeState(status) {
  if (!status || typeof status !== "object") {
    return { label: "unknown", tone: "neutral", detail: "" };
  }

  if (status.enabled === true || status.ready === true) {
    return {
      label: status.enabled === true ? "enabled" : "ready",
      tone: "ok",
      detail: status.backend || status.mode || status.reason || "",
    };
  }

  if (status.configured === true) {
    return {
      label: "configured",
      tone: "mid",
      detail: status.reason || status.backend || "",
    };
  }

  if (status.available === true) {
    return {
      label: "available",
      tone: "mid",
      detail: status.reason || status.backend || "",
    };
  }

  if (status.enabled === false) {
    return {
      label: "disabled",
      tone: "warn",
      detail: status.reason || status.error || "",
    };
  }

  return {
    label: "not_ready",
    tone: "warn",
    detail: status.reason || status.error || status.backend || "",
  };
}

function Badge({ label, tone = "neutral" }) {
  if (!label) return null;
  return <span className={`badge badge-${tone}`}>{label}</span>;
}

function ConfidenceSummaryCard({ summary }) {
  if (!summary) return null;
  const notes = Array.isArray(summary.notes) ? summary.notes : [];
  return (
    <article className="confidence-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Evidence Mode</div>
          <h3>{summary.label || "参考结论"}</h3>
        </div>
        <div className="badge-row">
          <Badge label={summary.review_status_label || "状态未知"} tone="neutral" />
          <Badge label={`题目质量 ${percent(summary.question_quality_signal)}`} tone={confidenceTone(summary.level)} />
          <Badge label={`证据 ${summary.evidence_level || "unknown"}`} tone={riskTone(summary.evidence_level)} />
        </div>
      </div>
      <p className="summary">{summary.description || ""}</p>
      <div className="mini-grid confidence-grid">
        <div>
          <div className="mini-title">映射题目</div>
          <div className="mini-item">{summary.mapped_question_count ?? 0}</div>
        </div>
        <div>
          <div className="mini-title">高质量题目</div>
          <div className="mini-item">{summary.ready_question_count ?? 0}</div>
        </div>
        <div>
          <div className="mini-title">使用建议</div>
          <div className="mini-item">
            {summary.level === "page_only"
              ? "先看教材页"
              : summary.level === "weak"
                ? "先证据后关系"
                : "可作诊断参考"}
          </div>
        </div>
      </div>
      {notes.length ? (
        <div className="hint-list">
          {notes.map((item) => (
            <div className="hint-item" key={item}>
              {item}
            </div>
          ))}
        </div>
      ) : null}
    </article>
  );
}

function DiagnosisQualityCard({ quality }) {
  if (!quality) return null;
  return (
    <article className="confidence-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Evaluation</div>
          <h3>{quality.framework || "CIDDP-lite"}</h3>
        </div>
        <div className="badge-row">
          <Badge label={`overall ${percent(quality.overall)}`} tone={overallTone(quality.overall)} />
          <Badge label={quality.overall_label} tone={overallTone(quality.overall)} />
        </div>
      </div>
      <div className="mini-grid confidence-grid">
        <div>
          <div className="mini-title">准确性</div>
          <div className="mini-item">{percent(quality.accuracy)}</div>
        </div>
        <div>
          <div className="mini-title">可操作性</div>
          <div className="mini-item">{percent(quality.actionability)}</div>
        </div>
        <div>
          <div className="mini-title">追问质量</div>
          <div className="mini-item">{percent(quality.followup_quality)}</div>
        </div>
      </div>
      <div className="badge-row">
        <Badge label={`route ${subgraph.query_route || "concept"}`} tone="neutral" />
        <Badge label={routeFusion.fusion_mode ? `fusion ${routeFusion.fusion_mode}` : ""} tone="mid" />
        <Badge label={evidenceChain.chain_type ? `chain ${evidenceChain.chain_type}` : ""} tone="ok" />
        <Badge label={pageEvidenceUnits.length ? `units ${pageEvidenceUnits.length}` : ""} tone="neutral" />
      </div>
      <div className="hint-list">
        {(quality.notes || []).map((item) => (
          <div className="hint-item" key={item}>
            {item}
          </div>
        ))}
      </div>
    </article>
  );
}

function ProfileCard({ profile }) {
  if (!profile) return null;

  const prereq = (profile.recommended_prerequisites || []).slice(0, 2);
  const confuse = (profile.likely_confused_with || []).slice(0, 2);
  const incoming = (profile.often_confused_from || []).slice(0, 2);
  const unresolved = (profile.unresolved_prerequisites || []).slice(0, 2);

  return (
    <article className="profile-card">
      <div className="profile-top">
        <div>
          <div className="meta">
            {profile.subject || "未分类"} · {profile.chapter || "未分章"}
          </div>
          <h3>{profile.knowledge_point || "未命名知识点"}</h3>
        </div>
        <div className="badge-row">
          <Badge label={`先修 ${profile.risk_levels?.prerequisite || "unknown"}`} tone={riskTone(profile.risk_levels?.prerequisite)} />
          <Badge label={`混淆 ${profile.risk_levels?.confusion || "unknown"}`} tone={riskTone(profile.risk_levels?.confusion)} />
          <Badge label={`证据 ${profile.risk_levels?.evidence || "unknown"}`} tone={riskTone(profile.risk_levels?.evidence)} />
        </div>
      </div>
      <p className="summary">{profile.diagnostic_summary || ""}</p>
      <div className="mini-grid">
        <div>
          <div className="mini-title">前置点</div>
          {prereq.length ? (
            prereq.map((item) => (
              <div className="mini-item" key={`${profile.point_id}-prereq-${item.point_id || item.knowledge_point}`}>
                {item.knowledge_point} · {item.prerequisite_score ?? item.score}
              </div>
            ))
          ) : (
            <div className="mini-item muted">暂无明确前置点</div>
          )}
        </div>
        <div>
          <div className="mini-title">易混点</div>
          {confuse.length ? (
            confuse.map((item) => (
              <div className="mini-item" key={`${profile.point_id}-confuse-${item.point_id || item.knowledge_point}`}>
                {item.knowledge_point} · {item.tendency_score ?? item.score}
              </div>
            ))
          ) : (
            <div className="mini-item muted">暂无主要外向混淆</div>
          )}
        </div>
        <div>
          <div className="mini-title">被谁带偏</div>
          {incoming.length ? (
            incoming.map((item) => (
              <div className="mini-item" key={`${profile.point_id}-incoming-${item.point_id || item.knowledge_point}`}>
                {item.knowledge_point} · {item.tendency_score ?? item.score}
              </div>
            ))
          ) : (
            <div className="mini-item muted">暂无主要内向混淆</div>
          )}
        </div>
      </div>
      {unresolved.length ? (
        <div className="fallback-row">
          <div className="fallback-note">概念层前置仍未稳定落点，下面先展示概念级证据，不强行映射到具体知识点。</div>
          <div className="concept-grid">
            {unresolved.map((item, index) => {
              const pages = (item.evidence_pages || []).slice(0, 2);
              return (
                <div className="concept-card" key={`${profile.point_id}-concept-${index}`}>
                  <div className="concept-top">
                    <div className="concept-name">{item.concept_label || "未命名概念"}</div>
                    <div className="badge-row">
                      <Badge label={`证据页 ${item.evidence_page_count || 0}`} tone={item.evidence_page_count ? "ok" : "mid"} />
                    </div>
                  </div>
                  <div className="concept-note">
                    {pages.length
                      ? "当前只能稳定到概念层，建议先回看教材中的概念定义与例子。"
                      : "当前还没有命中稳定的概念页证据，先保留为概念层提示，不强行下沉到具体知识点。"}
                  </div>
                  {pages.length ? (
                    <div className="concept-evidence-list">
                      {pages.map((page, pageIndex) => (
                        <div className="concept-evidence-item" key={`${profile.point_id}-concept-page-${pageIndex}`}>
                          <span>{page.book_title || page.book_id || "教材"}</span>
                          <span>第 {page.pdf_page || "-"} 页</span>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
    </article>
  );
}

function WeakPointSummaryCard({ primary, candidates }) {
  if (!primary) return null;
  const candidateList = Array.isArray(candidates) ? candidates : [];
  return (
    <article className="focus-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Primary Weak Point</div>
          <h3>{primary.knowledge_point || "未识别"}</h3>
          <p className="summary">{primary.reason_summary || ""}</p>
        </div>
        <div className="badge-row">
          <Badge label={primary.reason_label || "候选薄弱点"} tone="neutral" />
          <Badge label={primary.confidence_label || "待确认"} tone={confidenceTone(primary.confidence_level)} />
        </div>
      </div>
      <div className="focus-meta">
        <div className="mini-item">
          {primary.subject || "未分类"} · {primary.chapter || "未分章"}
        </div>
        <div className="mini-item">{primary.action_hint || ""}</div>
      </div>
      {candidateList.length ? (
        <div className="focus-candidate-list">
          {candidateList.map((item, index) => (
            <div className={`focus-candidate-item ${index === 0 ? "is-primary" : ""}`} key={`${item.point_id || item.knowledge_point}-${index}`}>
              <div>
                <div className="mini-title">候选 {index + 1}</div>
                <div className="focus-candidate-name">{item.knowledge_point || "未命名知识点"}</div>
              </div>
              <div className="badge-row">
                <Badge label={item.reason_label || "候选薄弱点"} tone="neutral" />
                <Badge label={item.recommended_prerequisite ? `先补 ${item.recommended_prerequisite}` : ""} tone="mid" />
                <Badge label={item.confusion_target ? `易混 ${item.confusion_target}` : ""} tone="warn" />
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </article>
  );
}

function HypergraphSummaryCard({ effectiveMode, fallbackReason, subgraph, queryRoute, llmMode, criticVerdict }) {
  if (!subgraph) return null;
  const edges = subgraph.edges || [];
  const pageEvidence = subgraph.page_evidence || [];
  const visualSupports = subgraph.visual_supports || [];
  const pageEvidenceUnits = subgraph.page_evidence_units || [];
  const routeFusion = subgraph.route_fusion || {};
  const evidenceChain = subgraph.evidence_chain || {};
  return (
    <article className="focus-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Retrieval Summary</div>
          <h3>{subgraph.focus_point_label || "未稳定焦点"}</h3>
        </div>
        <div className="badge-row">
          <Badge label={effectiveMode || "unknown"} tone="ok" />
          <Badge label={queryRoute ? `route ${queryRoute}` : ""} tone="mid" />
          <Badge label={llmMode || ""} tone="neutral" />
          <Badge label={criticVerdict ? `critic ${criticVerdict}` : ""} tone={criticTone(criticVerdict)} />
          <Badge label={fallbackReason} tone="warn" />
          <Badge label={`节点 ${subgraph.node_count || 0}`} tone="neutral" />
          <Badge label={`超边 ${subgraph.edge_count || 0}`} tone="mid" />
        </div>
      </div>
      <div className="mini-grid confidence-grid">
        <div>
          <div className="mini-title">视觉证据</div>
          <div className="mini-item">{visualSupports.length}</div>
        </div>
        <div>
          <div className="mini-title">Page 证据</div>
          <div className="mini-item">{pageEvidence.length}</div>
        </div>
        <div>
          <div className="mini-title">命中边</div>
          <div className="mini-item">{edges.length}</div>
        </div>
      </div>
      <div className="hint-list">
        {edges.length ? (
          edges.slice(0, 4).map((item, index) => (
            <div className="hint-item" key={`${item.edge_id || item.label || "edge"}-${index}`}>
              {item.edge_type || "Edge"} · {item.label || ""}
            </div>
          ))
        ) : (
          <div className="hint-item">当前没有稳定的图谱关系摘要，已退回快速结构化路径。</div>
        )}
        {pageEvidenceUnits.slice(0, 3).map((item) => (
          <div className="hint-item" key={item.unit_id || `${item.book_id}-${item.pdf_page}`}>
            {item.chain_type || "page_unit"} / {item.book_id || "book"} / {item.pdf_page || "-"} / score {item.unit_score ?? 0}
          </div>
        ))}
      </div>
    </article>
  );
}

function WorkflowCard({ workflow }) {
  if (!workflow) return null;
  const summary = workflow.system_summary || {};
  return (
    <article className="focus-card workflow-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Orchestrator</div>
          <h3>{workflow.workflow_version || "openmaic-lite-v1"}</h3>
        </div>
        <div className="badge-row">
          {(workflow.activated_agents || []).map((item) => (
            <Badge label={item} tone="neutral" key={item} />
          ))}
        </div>
      </div>
      <div className="mini-grid workflow-grid">
        <div>
          <div className="mini-title">解析薄弱点</div>
          <div className="mini-item">{summary.resolved_weak_point || "未稳定识别"}</div>
        </div>
        <div>
          <div className="mini-title">检索模式</div>
          <div className="mini-item">{summary.retrieval_mode_effective || "sparse"}</div>
        </div>
        <div>
          <div className="mini-title">诊断模式</div>
          <div className="mini-item">{summary.diagnosis_mode || "unknown"}</div>
        </div>
        <div>
          <div className="mini-title">补救模式</div>
          <div className="mini-item">{summary.remedy_mode || "unknown"}</div>
        </div>
        <div>
          <div className="mini-title">评估框架</div>
          <div className="mini-item">{summary.evaluation_framework || "CIDDP-lite"}</div>
        </div>
        <div>
          <div className="mini-title">推荐模式</div>
          <div className="mini-item">{summary.recommendation_mode || "bootstrap_1pl_heuristic"}</div>
        </div>
      </div>
    </article>
  );
}

function LearnerProfileCard({ memory }) {
  if (!memory) return null;
  const sixDimensions = memory.six_dimensions || [];
  const snapshot = memory.snapshot || {};
  const labels = ["薄弱点", "误区", "薄弱类型", "资源偏好", "学习目标", "学习节奏"];

  const renderValue = (value) => {
    if (!value) return "暂无";
    if (Array.isArray(value)) return value.length ? value.slice(0, 3).join("、") : "暂无";
    if (typeof value === "object") return String(value.value || value.label || JSON.stringify(value));
    return String(value);
  };

  return (
    <article className="focus-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Learner Profile</div>
          <h3>六维动态画像</h3>
          <p className="summary">画像补丁会随诊断累积，并写回本地 JSON。</p>
        </div>
        <div className="badge-row">
          <Badge label={`patches ${memory.patch_count ?? 0}`} tone="neutral" />
          <Badge label={snapshot.dominant_weakness_type ? `type ${snapshot.dominant_weakness_type}` : ""} tone="warn" />
          <Badge label={snapshot.preferred_resource ? `pref ${snapshot.preferred_resource}` : ""} tone="mid" />
        </div>
      </div>
      <div className="profile-dimension-grid">
        {sixDimensions.map((item, index) => (
          <div className="profile-dimension-card" key={`${labels[index] || "dimension"}-${index}`}>
            <div className="mini-title">{labels[index] || `维度 ${index + 1}`}</div>
            <div className="mini-item">{renderValue(item)}</div>
          </div>
        ))}
      </div>
      <div className="hint-list">
        {snapshot.current_goal ? <div className="hint-item">当前目标：{snapshot.current_goal}</div> : null}
        {snapshot.learning_pace ? <div className="hint-item">学习节奏：{snapshot.learning_pace}</div> : null}
        {memory.storage?.summary_json ? <div className="hint-item">画像存储：{memory.storage.summary_json}</div> : null}
      </div>
    </article>
  );
}

function RecommendationPanel({ data }) {
  if (!data) return null;
  const items = data.items || [];
  return (
    <article className="focus-card recommendation-panel">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Recommendation</div>
          <h3>下一组推荐练习</h3>
        </div>
        <div className="badge-row">
          <Badge label={data.irt_mode || "bootstrap_1pl_heuristic"} tone="neutral" />
          <Badge label={`题目 ${items.length}`} tone={items.length ? "ok" : "mid"} />
        </div>
      </div>
      <p className="summary">{data.note || ""}</p>
      <div className="recommendation-list">
        {items.length ? (
          items.map((item, index) => (
            <article className="recommendation-item" key={item.item_id || `${item.stem}-${index}`}>
              <div className="recommendation-rank">{index + 1}</div>
              <div className="recommendation-main">
                <div className="badge-row">
                  <Badge label={item.subject || "408"} tone="neutral" />
                  <Badge label={`score ${item.recommendation_score ?? 0}`} tone="mid" />
                  <Badge label={`I ${item.irt?.information_gain ?? 0}`} tone="ok" />
                </div>
                <p className="summary">{shortText(item.stem || "", 96)}</p>
                <div className="mini-grid recommendation-mini-grid">
                  <div>
                    <div className="mini-title">目标命中</div>
                    <div className="mini-item">{item.recommendation_reason?.target_overlap ?? 0}</div>
                  </div>
                  <div>
                    <div className="mini-title">先修命中</div>
                    <div className="mini-item">{item.recommendation_reason?.prerequisite_overlap ?? 0}</div>
                  </div>
                  <div>
                    <div className="mini-title">预测正确率</div>
                    <div className="mini-item">{percent(item.irt?.expected_correct)}</div>
                  </div>
                </div>
              </div>
            </article>
          ))
        ) : (
          <div className="muted">当前还没有稳定的薄弱点，推荐题暂未生成。</div>
        )}
      </div>
    </article>
  );
}

function JudgeEvidenceCard({ diagnosis }) {
  if (!diagnosis) return null;
  const pageUnits = diagnosis.page_evidence_units || [];
  const evidenceRefs = diagnosis.structured_diagnosis?.evidence_refs || [];
  return (
    <article className="focus-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Evidence View</div>
          <h3>超图工作证据</h3>
        </div>
        <div className="badge-row">
          <Badge label={diagnosis.query_route ? `route ${diagnosis.query_route}` : ""} tone="mid" />
          <Badge label={diagnosis.llm_participation_mode || ""} tone="neutral" />
          <Badge
            label={diagnosis.critic?.critic_verdict ? `critic ${diagnosis.critic.critic_verdict}` : ""}
            tone={criticTone(diagnosis.critic?.critic_verdict)}
          />
        </div>
      </div>
      <div className="mini-grid judge-evidence-grid">
        <div>
          <div className="mini-title">Query route</div>
          <div className="mini-item">{diagnosis.query_route || "unknown"}</div>
        </div>
        <div>
          <div className="mini-title">Chain type</div>
          <div className="mini-item">{diagnosis.evidence_chain?.chain_type || "unknown"}</div>
        </div>
        <div>
          <div className="mini-title">Page units</div>
          <div className="mini-item">{pageUnits.length}</div>
        </div>
      </div>
      <div className="hint-list">
        {diagnosis.route_source ? (
          <div className="hint-item">
            route source {diagnosis.route_source}
            {diagnosis.requested_route ? ` / requested ${diagnosis.requested_route}` : ""}
            {diagnosis.inferred_route ? ` / inferred ${diagnosis.inferred_route}` : ""}
          </div>
        ) : null}
        {diagnosis.route_fusion?.fusion_mode ? (
          <div className="hint-item">
            fusion {diagnosis.route_fusion.fusion_mode} / page units {diagnosis.route_fusion.page_unit_count ?? pageUnits.length}
          </div>
        ) : null}
        {diagnosis.evidence_chain?.chain_type ? (
          <div className="hint-item">
            {diagnosis.evidence_chain.chain_type} / coherence {diagnosis.evidence_chain.chain_coherence_score ?? 0}
          </div>
        ) : null}
        {pageUnits.slice(0, 3).map((item) => (
          <div className="hint-item" key={item.unit_id || `${item.book_id}-${item.pdf_page}`}>
            {item.chain_type || "page_unit"} / {item.book_id || "book"} / {item.pdf_page || "-"} / score {item.unit_score ?? 0}
          </div>
        ))}
        {evidenceRefs.slice(0, 4).map((item) => (
          <div className="hint-item" key={item}>
            evidence ref: {item}
          </div>
        ))}
      </div>
    </article>
  );
}

function CriticCard({ critic }) {
  if (!critic) return null;
  const missingRefs = critic.missing_evidence_refs || [];
  const unsupportedClaims = critic.unsupported_claims || [];
  return (
    <article className="focus-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Critic</div>
          <h3>{critic.critic_summary || "Grounding review"}</h3>
        </div>
        <div className="badge-row">
          <Badge label={critic.critic_verdict || "unknown"} tone={criticTone(critic.critic_verdict)} />
          <Badge label={`integrity ${percent(critic.evidence_ref_integrity)}`} tone={criticTone(critic.critic_verdict)} />
          <Badge label={critic.primary_point_grounded ? "primary grounded" : "primary ungrounded"} tone={critic.primary_point_grounded ? "ok" : "warn"} />
          <Badge label={critic.route_alignment ? "route aligned" : "route mismatch"} tone={critic.route_alignment ? "ok" : "warn"} />
        </div>
      </div>
      <div className="mini-grid critic-grid">
        <div>
          <div className="mini-title">Missing refs</div>
          <div className="mini-item">{missingRefs.length}</div>
        </div>
        <div>
          <div className="mini-title">Unsupported claims</div>
          <div className="mini-item">{unsupportedClaims.length}</div>
        </div>
        <div>
          <div className="mini-title">Checked route</div>
          <div className="mini-item">{critic.checked_route || "unknown"}</div>
        </div>
      </div>
      <div className="hint-list">
        {missingRefs.slice(0, 4).map((item) => (
          <div className="hint-item" key={item}>
            missing ref: {item}
          </div>
        ))}
        {unsupportedClaims.slice(0, 4).map((item) => (
          <div className="hint-item" key={item}>
            {item}
          </div>
        ))}
      </div>
    </article>
  );
}

function ResourcePanel({ resource }) {
  if (!resource) return null;
  const cards = resource.resource_cards || [];
  const researchBasis = resource.research_basis || {};
  return (
    <article className="focus-card">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Scaffold</div>
          <h3>{resource.scaffold_strategy || "heuristic_multimodal_scaffold_v1"}</h3>
        </div>
        <div className="badge-row">
          <Badge label={resource.resource_generation_mode || ""} tone="neutral" />
          <Badge
            label={resource.critic_gate?.critic_verdict ? `critic ${resource.critic_gate.critic_verdict}` : ""}
            tone={criticTone(resource.critic_gate?.critic_verdict)}
          />
        </div>
      </div>
      <div className="badge-row">
        {(resource.recommended_modalities || []).map((item) => (
          <Badge label={item} tone="mid" key={item} />
        ))}
      </div>
      <div className="badge-row">
        {(resource.cognitive_load_controls || []).map((item) => (
          <Badge label={item} tone="neutral" key={item} />
        ))}
      </div>
      <div className="hint-list">
        {resource.paper_grounding_status ? <div className="hint-item">grounding {resource.paper_grounding_status}</div> : null}
        {resource.disclosure ? <div className="hint-item">{resource.disclosure}</div> : null}
        {Object.entries(researchBasis).map(([key, value]) => (
          <div className="hint-item" key={key}>
            {key}: {value}
          </div>
        ))}
      </div>
      <div className="resource-card-list">
        {cards.length ? (
          cards.map((item, index) => (
            <article className="resource-card-tile" key={`${item.card_type || "card"}-${index}`}>
              <div className="mini-title">{item.card_type || "resource"}</div>
              <div className="mini-item">{item.title || "Untitled"}</div>
              <p className="summary">{shortText(item.description || "", 120)}</p>
              <div className="hint-item">{item.evidence_ref || "no evidence ref"}</div>
            </article>
          ))
        ) : (
          <div className="muted">暂无可展示的多模态脚手架卡片。</div>
        )}
      </div>
    </article>
  );
}

function RecommendationPanelV2({ data }) {
  if (!data) return null;
  const items = data.items || [];
  return (
    <article className="focus-card recommendation-panel">
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Recommendation</div>
          <h3>下一组推荐练习</h3>
        </div>
        <div className="badge-row">
          <Badge label={data.irt_mode || "bootstrap_1pl_heuristic"} tone="neutral" />
          <Badge
            label={data.zpd_coverage_ratio == null ? "" : `ZPD ${percent(data.zpd_coverage_ratio)}`}
            tone={(Number(data.zpd_coverage_ratio) || 0) >= 0.5 ? "ok" : "mid"}
          />
          <Badge label={`items ${items.length}`} tone={items.length ? "ok" : "mid"} />
        </div>
      </div>
      <p className="summary">{data.note || ""}</p>
      <div className="hint-list">
        <div className="hint-item">
          ZPD range: {(data.zpd_range || []).join(" - ") || "0.35 - 0.75"} / candidates {data.zpd_candidate_count ?? 0}
        </div>
      </div>
      <div className="recommendation-list">
        {items.length ? (
          items.map((item, index) => (
            <article className="recommendation-item" key={item.item_id || `${item.stem}-${index}`}>
              <div className="recommendation-rank">{index + 1}</div>
              <div className="recommendation-main">
                <div className="badge-row">
                  <Badge label={item.subject || "408"} tone="neutral" />
                  <Badge label={`score ${item.recommendation_score ?? 0}`} tone="mid" />
                  <Badge label={`I ${item.irt?.information_gain ?? 0}`} tone="ok" />
                  <Badge label={item.zpd_label || ""} tone={zpdTone(item.zpd_label)} />
                </div>
                <p className="summary">{shortText(item.stem || "", 96)}</p>
                <div className="mini-grid recommendation-mini-grid">
                  <div>
                    <div className="mini-title">Target overlap</div>
                    <div className="mini-item">{item.recommendation_reason?.target_overlap ?? 0}</div>
                  </div>
                  <div>
                    <div className="mini-title">Prerequisite overlap</div>
                    <div className="mini-item">{item.recommendation_reason?.prerequisite_overlap ?? 0}</div>
                  </div>
                  <div>
                    <div className="mini-title">Expected correct</div>
                    <div className="mini-item">{percent(item.irt?.expected_correct)}</div>
                  </div>
                  <div>
                    <div className="mini-title">ZPD distance</div>
                    <div className="mini-item">{item.zpd_distance ?? 0}</div>
                  </div>
                </div>
              </div>
            </article>
          ))
        ) : (
          <div className="muted">当前还没有稳定的薄弱点，因此还没有生成推荐题。</div>
        )}
      </div>
    </article>
  );
}

function EvidencePagesPanel({ pages }) {
  const pageList = Array.isArray(pages) ? pages : [];
  if (!pageList.length) {
    return <div className="evidence-grid empty">诊断或补救路径生成后，这里会展示教材证据页。</div>;
  }

  return (
    <div className="evidence-grid">
      {pageList.map((page, index) => (
        <article className="evidence-card" key={`${page.book_id || page.book_title}-${page.pdf_page || index}-${index}`}>
          {page.page_image_url ? (
            <div className="page-preview">
              <img src={page.page_image_url} alt={`page ${page.pdf_page || index + 1}`} />
              <div className="page-overlay">
                {(page.highlight_overlays || []).map((overlay, overlayIndex) => (
                  <div
                    className="overlay-box"
                    key={`${overlay.block_id || overlayIndex}-${overlayIndex}`}
                    title={overlay.block_id || ""}
                    style={{
                      left: `${(overlay.left || 0) * 100}%`,
                      top: `${(overlay.top || 0) * 100}%`,
                      width: `${(overlay.width || 0) * 100}%`,
                      height: `${(overlay.height || 0) * 100}%`,
                    }}
                  >
                    <span>{overlay.label || ""}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
          <div>
            <div className="meta">
              {page.book_title || page.book_id || "教材"} · PDF 第 {page.pdf_page || "-"} 页
            </div>
            <div className="blocks">
              {page.source_label || "教材证据页"} · 证据 chunk {(page.chunk_ids || []).length} 个 · 高亮块 {page.highlight_block_count || 0} 个
            </div>
            {(page.highlight_blocks || []).length ? (
              <div className="highlight-list">
                {(page.highlight_blocks || []).map((block, blockIndex) => (
                  <div className="highlight-item" key={`${block.block_id || blockIndex}-${blockIndex}`}>
                    <div className="highlight-meta">
                      <span>
                        块 {blockIndex + 1} · {block.block_id || ""}
                      </span>
                      <span>match {block.match_score || 0}</span>
                    </div>
                    <div className="highlight-text">{shortText(block.text || "", 120)}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="muted">当前页暂未定位到稳定的版面块，先按整页证据查看。</div>
            )}
          </div>
        </article>
      ))}
    </div>
  );
}

function SearchResults({ data, loading, error }) {
  if (loading) {
    return <div className="results">正在检索教材证据...</div>;
  }

  if (error) {
    return <div className="results">检索失败：{error}</div>;
  }

  if (!data) {
    return <div className="results">输入关键词后，这里会返回教材块、页图和检索模式。</div>;
  }

  const items = data.results || [];
  return (
    <div className="results">
      <article className="focus-card">
        <div className="section-head">
          <div>
            <div className="eyebrow-inline">Retrieval Mode</div>
            <h3>{data.query || "教材证据检索"}</h3>
          </div>
          <div className="badge-row">
            <Badge label={`requested ${data.retrieval_mode || "sparse"}`} tone="neutral" />
            <Badge label={`effective ${data.effective_mode || data.retrieval_mode || "unknown"}`} tone="ok" />
            <Badge label={data.fallback_reason} tone="warn" />
            <Badge label={`结果 ${items.length}`} tone={items.length ? "ok" : "mid"} />
          </div>
        </div>
      </article>
      {items.length ? (
        items.map((item) => (
          <article className="result" key={item.chunk_id}>
            {item.page_image ? <img src={item.page_image} alt={`page ${item.pdf_page}`} /> : null}
            <div>
              <div className="meta">
                {item.book_title} · PDF 第 {item.pdf_page} 页 · score {item.score}
              </div>
              <p className="text">{shortText(item.text, 360)}</p>
              <div className="blocks">版面块：{(item.layout_blocks || []).length} 个，可用于后续 bbox 高亮</div>
            </div>
          </article>
        ))
      ) : (
        <p>没有找到相关教材证据。</p>
      )}
    </div>
  );
}

function MasteryPanel({ snapshot, loading }) {
  if (loading) {
    return <div className="mastery-grid empty">正在读取掌握度快照...</div>;
  }

  const topWeakPoints = snapshot?.top_weak_points || [];
  const recentDiagnoses = snapshot?.recent_diagnoses || [];

  if (!topWeakPoints.length) {
    return <div className="mastery-grid empty">{snapshot?.message || "完成几次诊断后，这里会汇总你反复薄弱的知识点。"}</div>;
  }

  return (
    <div className="mastery-grid">
      <article className="mastery-card">
        <div className="section-head">
          <div>
            <div className="eyebrow-inline">Mastery Snapshot</div>
            <h3>{snapshot.message || "当前会话弱点汇总"}</h3>
          </div>
          <div className="badge-row">
            <Badge label={`诊断 ${snapshot.tracked_event_count || 0} 次`} tone="neutral" />
            <Badge label={`薄弱点 ${snapshot.distinct_weak_point_count || 0} 个`} tone="mid" />
          </div>
        </div>
        <div className="mini-grid mastery-summary-grid">
          <div>
            <div className="mini-title">高频薄弱学科</div>
            <div className="mini-item">{Object.keys(snapshot.subject_distribution || {}).join("、") || "暂无"}</div>
          </div>
          <div>
            <div className="mini-title">最常见薄弱类型</div>
            <div className="mini-item">{Object.keys(snapshot.reason_distribution || {})[0] || "暂无"}</div>
          </div>
          <div>
            <div className="mini-title">半衰期</div>
            <div className="mini-item">{snapshot.half_life_days || 7} 天</div>
          </div>
        </div>
      </article>
      <div className="mastery-list">
        {topWeakPoints.map((item, index) => (
          <article className="mastery-item" key={`${item.point_id || item.knowledge_point}-${index}`}>
            <div className="mastery-rank">{index + 1}</div>
            <div className="mastery-main">
              <div className="section-head">
                <div>
                  <div className="meta">
                    {item.subject || "未分类"} · {item.chapter || "未分章"}
                  </div>
                  <h3>{item.knowledge_point || "未命名知识点"}</h3>
                </div>
                <div className="badge-row">
                  <Badge label={`命中 ${item.hit_count || 0} 次`} tone="warn" />
                  <Badge label={item.dominant_reason_label || "候选薄弱点"} tone="mid" />
                </div>
              </div>
              <p className="summary">{item.latest_reason_summary || ""}</p>
              <div className="mastery-tag-row">
                {item.recommended_prerequisite ? <div className="mini-item">先补前置：{item.recommended_prerequisite}</div> : null}
                {item.confusion_target ? <div className="mini-item">重点区分：{item.confusion_target}</div> : null}
                <div className="mini-item">最近题目：{shortText(item.latest_question || "", 56)}</div>
              </div>
            </div>
          </article>
        ))}
      </div>
      {recentDiagnoses.length ? (
        <div className="mastery-recent">
          <div className="mini-title">最近诊断</div>
          {recentDiagnoses.map((item, index) => (
            <div className="mastery-recent-item" key={`${item.event_id || index}-${index}`}>
              <span>{item.knowledge_point || "未命中知识点"}</span>
              <span>{shortText(item.question || "", 64)}</span>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function KnowledgeMapPanel({ data, selectedNodeId, onSelectNode, mapSearch, onMapSearchChange }) {
  const nodes = data?.nodes || [];
  const term = normalizeText(mapSearch);
  const filteredNodes = useMemo(
    () =>
      nodes.filter((node) => {
        if (!term) return true;
        return [node.label, node.subject, node.chapter].some((item) => normalizeText(item).includes(term));
      }),
    [nodes, term],
  );
  const visibleNodes = term ? filteredNodes.slice(0, 48) : filteredNodes.slice(0, 24);
  const selectedNode = nodes.find((node) => node.id === selectedNodeId) || null;
  const topWeakPoints = data?.top_weak_points || [];
  const subjects = data?.subjects || [];
  const recommendedOrder = data?.recommended_learning_order || [];

  return (
    <>
      <div className="app-panel-head">
        <div>
          <p className="app-section-label">Knowledge Map</p>
          <h2>用户知识体系全景图</h2>
        </div>
        <div className="map-search app-search-compact">
          <label className="visually-hidden" htmlFor="mapSearch">
            搜索知识点
          </label>
          <input
            id="mapSearch"
            type="search"
            placeholder="搜索知识点 / 学科 / 章节"
            value={mapSearch}
            onChange={(event) => onMapSearchChange(event.target.value)}
          />
        </div>
      </div>

      <div className="map-overview">
        <div className="map-overview-hero">
          <div>
            <div className="eyebrow-inline">Panorama</div>
            <h3>{data?.overview?.focus_point_label ? `优先补强：${data.overview.focus_point_label}` : "用户知识图谱已就绪"}</h3>
            <p className="summary">{data?.overview?.message || "先做几道诊断题，图上会逐渐点亮你的薄弱链路。"}</p>
          </div>
          <div className="badge-row">
            <Badge label={`${data?.stats?.node_count || 0} 个知识点`} tone="neutral" />
            <Badge label={`${data?.stats?.edge_count || 0} 条关系`} tone="neutral" />
            <Badge label={`${data?.stats?.focus_count || 0} 个当前焦点`} tone={data?.stats?.focus_count ? "warn" : "neutral"} />
            <Badge label={data?.overview?.weakest_subject ? `当前薄弱学科 ${data.overview.weakest_subject}` : ""} tone="mid" />
          </div>
        </div>
        {subjects.length ? (
          <div className="map-subject-strip">
            {subjects.slice(0, 4).map((item) => (
              <div className="map-subject-pill" key={item.name}>
                <strong>{item.name}</strong>
                <span>{item.focus_count ? `${item.focus_count} 个焦点点亮` : `${item.node_count} 个知识点`}</span>
              </div>
            ))}
          </div>
        ) : null}
        {topWeakPoints.length ? (
          <div className="map-focus-strip">
            {topWeakPoints.map((item, index) => (
              <button
                className={`map-focus-chip ${item.point_id === selectedNodeId ? "is-selected" : ""}`}
                key={`${item.point_id || item.knowledge_point}-${index}`}
                type="button"
                onClick={() => onSelectNode(item.point_id)}
              >
                <span className="map-focus-rank">{index + 1}</span>
                <span>{item.knowledge_point || "未命名知识点"}</span>
              </button>
            ))}
          </div>
        ) : (
          <div className="map-focus-empty">还没有稳定聚焦的薄弱点，先从下面的学情诊断开始。</div>
        )}
      </div>

      <div className="knowledge-map-layout">
        <div className="knowledge-map-stage-wrap">
          <div className="knowledge-map-stage knowledge-map-stage-react">
            <div className="map-stage-title">
              <span></span>
              <strong>React 工作台知识图谱</strong>
              <span></span>
            </div>
            <div className="map-node-grid">
              {visibleNodes.length ? (
                visibleNodes.map((node) => (
                  <button
                    className={`map-focus-chip map-node-chip is-${node.status} ${node.id === selectedNodeId ? "is-selected" : ""}`}
                    key={node.id}
                    type="button"
                    onClick={() => onSelectNode(node.id)}
                  >
                    <div className="map-node-chip-main">
                      <strong>{node.label || "未命名知识点"}</strong>
                      <span>
                        {node.subject || "未分类"} · {node.chapter || "未分章"}
                      </span>
                    </div>
                    <div className="badge-row">
                      <Badge label={nodeStatusLabel(node.status)} tone={nodeStatusTone(node.status)} />
                      <Badge label={`命中 ${node.hit_count || 0}`} tone={node.hit_count ? "warn" : "neutral"} />
                    </div>
                  </button>
                ))
              ) : (
                <div className="map-focus-empty">没有匹配到相关知识点，换个关键词试试。</div>
              )}
            </div>
            <div className="map-note">
              已展示 {visibleNodes.length} / {filteredNodes.length || nodes.length} 个知识点。
              {recommendedOrder.length ? ` 当前推荐学习顺序长度 ${recommendedOrder.length}。` : ""}
            </div>
          </div>
        </div>

        <aside className="knowledge-map-detail">
          {selectedNode ? (
            <div className="map-detail-card">
              <div className="map-detail-head">
                <div>
                  <div className="eyebrow-inline">Knowledge Point</div>
                  <h3>{selectedNode.label || "未命名知识点"}</h3>
                  <p className="summary">
                    {selectedNode.latest_reason_summary || selectedNode.diagnostic_summary || "这个知识点已经被纳入当前用户知识图谱。"}
                  </p>
                </div>
                <div className="badge-row">
                  <Badge label={selectedNode.subject || "未分类"} tone="neutral" />
                  <Badge label={nodeStatusLabel(selectedNode.status)} tone={nodeStatusTone(selectedNode.status)} />
                  <Badge label={`证据 ${selectedNode.risk_levels?.evidence || "unknown"}`} tone={riskTone(selectedNode.risk_levels?.evidence)} />
                </div>
              </div>
              <div className="map-detail-meta">{selectedNode.chapter || ""}</div>
              <div className="map-metric-grid">
                <div>
                  <div className="mini-title">命中次数</div>
                  <div className="mini-item">{selectedNode.hit_count || 0}</div>
                </div>
                <div>
                  <div className="mini-title">题目质量</div>
                  <div className="mini-item">{percent(selectedNode.question_quality_signal)}</div>
                </div>
                <div>
                  <div className="mini-title">PageRank</div>
                  <div className="mini-item">{selectedNode.pagerank_score || 0}</div>
                </div>
              </div>
              {selectedNode.latest_question ? (
                <div className="map-detail-section">
                  <div className="mini-title">最近触发题目</div>
                  <div className="map-note">{shortText(selectedNode.latest_question, 88)}</div>
                </div>
              ) : null}
              {selectedNode.latest_action_hint ? (
                <div className="map-detail-section">
                  <div className="mini-title">当前建议</div>
                  <div className="map-note">{selectedNode.latest_action_hint}</div>
                </div>
              ) : null}
              <div className="map-detail-section">
                <div className="mini-title">先修关系</div>
                <div className="relation-list">
                  {(selectedNode.recommended_prerequisites || []).length ? (
                    selectedNode.recommended_prerequisites.map((item) => (
                      <div className="relation-item" key={`${selectedNode.id}-pre-${item.point_id || item.knowledge_point}`}>
                        <span>{item.knowledge_point || "未命名知识点"}</span>
                        <span>{item.score || 0}</span>
                      </div>
                    ))
                  ) : (
                    <div className="map-detail-empty">当前没有明确的先修关系。</div>
                  )}
                </div>
              </div>
              <div className="map-detail-section">
                <div className="mini-title">易混关系</div>
                <div className="relation-list">
                  {(selectedNode.likely_confused_with || []).length ? (
                    selectedNode.likely_confused_with.map((item) => (
                      <div className="relation-item" key={`${selectedNode.id}-confuse-${item.point_id || item.knowledge_point}`}>
                        <span>{item.knowledge_point || "未命名知识点"}</span>
                        <span>{item.score || 0}</span>
                      </div>
                    ))
                  ) : (
                    <div className="map-detail-empty">当前没有明显的外向易混点。</div>
                  )}
                </div>
              </div>
              <div className="map-detail-section">
                <div className="mini-title">容易被谁带偏</div>
                <div className="relation-list">
                  {(selectedNode.often_confused_from || []).length ? (
                    selectedNode.often_confused_from.map((item) => (
                      <div className="relation-item" key={`${selectedNode.id}-from-${item.point_id || item.knowledge_point}`}>
                        <span>{item.knowledge_point || "未命名知识点"}</span>
                        <span>{item.score || 0}</span>
                      </div>
                    ))
                  ) : (
                    <div className="map-detail-empty">当前没有明显的内向误带来源。</div>
                  )}
                </div>
              </div>
              <div className="map-detail-section">
                <div className="mini-title">教材证据页</div>
                <div className="map-evidence-list">
                  {(selectedNode.evidence_pages || []).length ? (
                    selectedNode.evidence_pages.map((page, index) => (
                      <div className="map-evidence-item" key={`${selectedNode.id}-page-${index}`}>
                        <span>{page.book_title || page.book_id || "教材"}</span>
                        <span>第 {page.pdf_page || "-"} 页</span>
                      </div>
                    ))
                  ) : (
                    <div className="map-detail-empty">当前没有挂到稳定的教材证据页。</div>
                  )}
                </div>
              </div>
              {recommendedOrder.length ? (
                <div className="map-detail-section">
                  <div className="mini-title">推荐学习顺序</div>
                  <div className="action-list">
                    {recommendedOrder.slice(0, 6).map((item, index) => (
                      <div className="action-item" key={`${item.point_id || item.knowledge_point}-${index}`}>
                        {index + 1}. {item.knowledge_point || item.point_id}
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          ) : (
            <div className="map-detail-card map-detail-card-empty">
              <div className="eyebrow-inline">Node Detail</div>
              <h3>{data?.overview?.focus_point_label ? "可以从右侧焦点开始看" : "从图上选一个知识点"}</h3>
              <p className="summary">{data?.overview?.message || "先做几道诊断题，或者直接点击知识点查看关系。"}</p>
            </div>
          )}
        </aside>
      </div>
    </>
  );
}

function RuntimePanel({ runtimeProfile, runtimeStatus, cacheActionMessage, onRefresh, onClearCache, loading }) {
  const alignment = runtimeProfile?.alignment || {};
  const summary = runtimeProfile?.summary || {};
  const services = [
    ["Embedding", runtimeStatus?.embedding_runtime],
    ["Reranker", runtimeStatus?.reranker_runtime],
    ["Redis", runtimeStatus?.redis_runtime],
    ["PostgreSQL", runtimeStatus?.postgres_runtime],
    ["pgvector", runtimeStatus?.pgvector_runtime],
    ["MinIO", runtimeStatus?.minio_runtime],
    ["Diagnosis LLM", runtimeStatus?.llm_runtime?.diagnosis],
    ["Profile LLM", runtimeStatus?.llm_runtime?.profile],
    ["Hypergraph", runtimeStatus?.hypergraph_runtime],
  ];
  const processCaches = Object.entries(runtimeStatus?.process_cache_stats || {});

  return (
    <section className="app-panel" id="runtime-stack">
      <div className="app-panel-head">
        <div>
          <p className="app-section-label">Stack-1 Runtime</p>
          <h2>技术栈对齐与运行态</h2>
        </div>
        <div className="runtime-inline-actions">
          <button className="app-ghost-action" type="button" onClick={onRefresh} disabled={loading}>
            {loading ? "刷新中..." : "刷新运行态"}
          </button>
          <button className="app-ghost-action" type="button" onClick={onClearCache} disabled={loading}>
            清空缓存
          </button>
        </div>
      </div>
      <div className="section-head">
        <div>
          <div className="eyebrow-inline">Target Stack</div>
          <h3>{runtimeProfile?.target_stack || "React + Vite + FastAPI + PostgreSQL/pgvector + Redis + MinIO + LangGraph（或轻量自编排）"}</h3>
          <p className="summary">
            页面已经由 React 工作台接管主链路，FastAPI 继续作为单体后端入口；当前默认模式依旧以快响应为优先。
          </p>
        </div>
        <div className="badge-row">
          <Badge label={summary.frontend || "frontend"} tone="ok" />
          <Badge label={summary.backend || "backend"} tone="ok" />
          <Badge label={summary.orchestration_mode || "lightweight_builtin"} tone="neutral" />
          <Badge label={summary.vector_backend ? `vector ${summary.vector_backend}` : ""} tone="mid" />
          <Badge label={summary.frontend_is_pure_html === false ? "前端非纯 HTML" : "前端仍为 HTML"} tone="ok" />
          <Badge label={summary.frontend_has_legacy_bridge ? "仍依赖旧桥接" : "React 直驱主工作台"} tone={summary.frontend_has_legacy_bridge ? "warn" : "ok"} />
          <Badge label={summary.frontend_dist_ready ? "dist 已就绪" : "dist 未构建"} tone={summary.frontend_dist_ready ? "ok" : "warn"} />
          <Badge label={summary.llm_mainline_enabled ? "LLM 主线已开启" : "LLM 主线显式关闭"} tone={summary.llm_mainline_enabled ? "mid" : "ok"} />
        </div>
      </div>
      {cacheActionMessage ? <div className="map-note">{cacheActionMessage}</div> : null}
      <div className="runtime-stack-grid">
        <div className="runtime-stack-card">
          <div className="mini-title">Implemented</div>
          <div className="runtime-bullet-list">
            {(alignment.implemented || []).map((item) => (
              <div className="runtime-bullet" key={item}>
                {item}
              </div>
            ))}
          </div>
        </div>
        <div className="runtime-stack-card">
          <div className="mini-title">Scaffolded</div>
          <div className="runtime-bullet-list">
            {(alignment.scaffolded || []).map((item) => (
              <div className="runtime-bullet" key={item}>
                {item}
              </div>
            ))}
          </div>
        </div>
        <div className="runtime-stack-card">
          <div className="mini-title">Not Yet Integrated</div>
          <div className="runtime-bullet-list">
            {(alignment.not_yet_integrated || []).map((item) => (
              <div className="runtime-bullet" key={item}>
                {item}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="runtime-service-grid">
        {services.map(([label, status]) => {
          const state = runtimeState(status);
          return (
            <article className="runtime-service-card" key={label}>
              <div className="section-head">
                <div>
                  <div className="mini-title">{label}</div>
                  <div className="mini-item">{state.detail || "状态已记录在运行态接口中"}</div>
                </div>
                <Badge label={state.label} tone={state.tone} />
              </div>
            </article>
          );
        })}
      </div>
      {processCaches.length ? (
        <div className="runtime-process-grid">
          {processCaches.map(([name, cache]) => (
            <article className="runtime-process-card" key={name}>
              <div className="mini-title">{name}</div>
              <div className="mini-grid">
                <div>
                  <div className="mini-title">hits</div>
                  <div className="mini-item">{cache.hits ?? 0}</div>
                </div>
                <div>
                  <div className="mini-title">misses</div>
                  <div className="mini-item">{cache.misses ?? 0}</div>
                </div>
                <div>
                  <div className="mini-title">size</div>
                  <div className="mini-item">
                    {cache.currsize ?? 0}/{cache.maxsize ?? 0}
                  </div>
                </div>
              </div>
            </article>
          ))}
        </div>
      ) : null}
    </section>
  );
}

export default function App() {
  const [currentProfile, setCurrentProfile] = useState(() => readStoredProfile());
  const [hoveredRole, setHoveredRole] = useState(() => readStoredProfile()?.role || "student");

  const [retrievalMode, setRetrievalMode] = useState("hybrid");
  const [rerank, setRerank] = useState(false);
  const [question, setQuestion] = useState(DEFAULT_QUESTION);
  const [answer, setAnswer] = useState(DEFAULT_ANSWER);
  const [query, setQuery] = useState(DEFAULT_QUERY);
  const [weakPoint, setWeakPoint] = useState(DEFAULT_WEAK_POINT);
  const [mapSearch, setMapSearch] = useState("");

  const [stats, setStats] = useState(null);
  const [runtimeProfile, setRuntimeProfile] = useState(null);
  const [runtimeStatus, setRuntimeStatus] = useState(null);
  const [masterySnapshot, setMasterySnapshot] = useState(null);
  const [knowledgeMap, setKnowledgeMap] = useState(null);
  const [selectedNodeId, setSelectedNodeId] = useState("");

  const [searchData, setSearchData] = useState(null);
  const [diagnosisData, setDiagnosisData] = useState(null);
  const [workflowData, setWorkflowData] = useState(null);
  const [recommendations, setRecommendations] = useState(null);
  const [remedyData, setRemedyData] = useState(null);
  const [evidenceSource, setEvidenceSource] = useState("diagnosis");

  const [loading, setLoading] = useState({
    overview: false,
    search: false,
    diagnose: false,
    remedy: false,
    mastery: false,
    runtime: false,
  });
  const [errors, setErrors] = useState({
    overview: "",
    search: "",
    diagnose: "",
    remedy: "",
  });
  const [cacheActionMessage, setCacheActionMessage] = useState("");

  const activeProfile = currentProfile || ROLE_PRESETS[hoveredRole] || ROLE_PRESETS.student;
  const gateRole = hoveredRole || "student";
  const evidencePages =
    evidenceSource === "remedy" ? remedyData?.evidence_pages || [] : diagnosisData?.evidence_pages || [];

  const refreshOverview = useCallback(async () => {
    setLoading((prev) => ({ ...prev, overview: true }));
    setErrors((prev) => ({ ...prev, overview: "" }));

    const [statsResult, runtimeResult, masteryResult, knowledgeMapResult] = await Promise.allSettled([
      requestJson("/api/stats"),
      requestJson("/api/runtime-stack-status"),
      requestJson("/api/mastery?limit=8"),
      requestJson("/api/knowledge-map?limit=12"),
    ]);

    if (statsResult.status === "fulfilled") {
      setStats(statsResult.value);
      if (statsResult.value.runtime_profile) {
        setRuntimeProfile(statsResult.value.runtime_profile);
      }
    }
    if (runtimeResult.status === "fulfilled") {
      setRuntimeStatus(runtimeResult.value);
    }
    if (masteryResult.status === "fulfilled") {
      setMasterySnapshot(masteryResult.value);
    }
    if (knowledgeMapResult.status === "fulfilled") {
      setKnowledgeMap(knowledgeMapResult.value);
    }

    const failed = [statsResult, runtimeResult, masteryResult, knowledgeMapResult]
      .filter((item) => item.status === "rejected")
      .map((item) => item.reason?.message || "未知错误");

    if (failed.length) {
      setErrors((prev) => ({ ...prev, overview: failed[0] }));
    }

    setLoading((prev) => ({ ...prev, overview: false }));
  }, []);

  useEffect(() => {
    setErrors((prev) => ({ ...prev, overview: "" }));
  }, []);

  useEffect(() => {
    if (!knowledgeMap?.nodes?.length) {
      setSelectedNodeId("");
      return;
    }
    const nodeExists = knowledgeMap.nodes.some((node) => node.id === selectedNodeId);
    if (nodeExists) return;
    const fallbackId =
      knowledgeMap.selected_node_id ||
      knowledgeMap.top_weak_points?.[0]?.point_id ||
      knowledgeMap.nodes?.[0]?.id ||
      "";
    setSelectedNodeId(fallbackId);
  }, [knowledgeMap, selectedNodeId]);

  const filteredMapNodes = useMemo(() => {
    const term = normalizeText(mapSearch);
    const nodes = knowledgeMap?.nodes || [];
    if (!term) return nodes;
    return nodes.filter((node) => [node.label, node.subject, node.chapter].some((item) => normalizeText(item).includes(term)));
  }, [knowledgeMap, mapSearch]);

  useEffect(() => {
    if (!mapSearch || !filteredMapNodes.length) return;
    if (filteredMapNodes.some((node) => node.id === selectedNodeId)) return;
    setSelectedNodeId(filteredMapNodes[0].id);
  }, [filteredMapNodes, mapSearch, selectedNodeId]);

  const handleRoleSelect = useCallback((role) => {
    const preset = ROLE_PRESETS[role] || ROLE_PRESETS.student;
    const profile = {
      ...preset,
      created_at: new Date().toISOString(),
    };
    writeStoredProfile(profile);
    setCurrentProfile(profile);
    setHoveredRole(role);
  }, []);

  const handleResetRole = useCallback(() => {
    removeStoredProfile();
    setCurrentProfile(null);
    setHoveredRole("student");
  }, []);

  const handleQuickAction = useCallback(() => {
    document.querySelector("#knowledge-graph-explorer")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  const handleSearch = useCallback(async () => {
    const trimmedQuery = query.trim();
    if (!trimmedQuery) {
      setErrors((prev) => ({ ...prev, search: "请先输入检索关键词。" }));
      return;
    }

    setLoading((prev) => ({ ...prev, search: true }));
    setErrors((prev) => ({ ...prev, search: "" }));

    try {
      const payload = await requestJson(
        `/api/search${buildQuery({
          q: trimmedQuery,
          limit: 6,
          retrieval_mode: retrievalMode,
          rerank,
        })}`,
      );
      setSearchData(payload);
    } catch (error) {
      setErrors((prev) => ({ ...prev, search: error.message || "检索失败。" }));
    } finally {
      setLoading((prev) => ({ ...prev, search: false }));
    }
  }, [query, rerank, retrievalMode]);

  const handleDiagnose = useCallback(async () => {
    const trimmedQuestion = question.trim();
    const trimmedAnswer = answer.trim();
    if (!trimmedQuestion || !trimmedAnswer) {
      setErrors((prev) => ({ ...prev, diagnose: "题目和学生回答都需要填写。" }));
      return;
    }

    setLoading((prev) => ({ ...prev, diagnose: true }));
    setErrors((prev) => ({ ...prev, diagnose: "" }));

    try {
      const payload = await requestJson(
        `/api/agent-workflow${buildQuery({
          question: trimmedQuestion,
          student_answer: trimmedAnswer,
          weak_point: weakPoint.trim(),
          retrieval_mode: retrievalMode,
          rerank,
          track: true,
        })}`,
      );

      const diagnosis = payload.diagnosis || null;
      const planner = payload.planner || null;
      const resolvedWeakPoint = diagnosis?.primary_weak_point?.knowledge_point || payload.system_summary?.resolved_weak_point || weakPoint;

      if (resolvedWeakPoint) {
        setWeakPoint(resolvedWeakPoint);
      }

      setWorkflowData(payload);
      setDiagnosisData(diagnosis);
      setRecommendations(payload.recommendations || null);
      setRemedyData(planner);
      setEvidenceSource("diagnosis");
      if (diagnosis?.mastery_snapshot) {
        setMasterySnapshot(diagnosis.mastery_snapshot);
      }
      await refreshOverview();
    } catch (error) {
      setErrors((prev) => ({ ...prev, diagnose: error.message || "诊断失败。" }));
    } finally {
      setLoading((prev) => ({ ...prev, diagnose: false }));
    }
  }, [answer, question, refreshOverview, rerank, retrievalMode, weakPoint]);

  const handleRemedy = useCallback(async () => {
    const trimmedWeakPoint = weakPoint.trim();
    if (!trimmedWeakPoint) {
      setErrors((prev) => ({ ...prev, remedy: "请先输入薄弱点名称。" }));
      return;
    }

    setLoading((prev) => ({ ...prev, remedy: true }));
    setErrors((prev) => ({ ...prev, remedy: "" }));

    try {
      const payload = await requestJson(`/api/remedy${buildQuery({ weak_point: trimmedWeakPoint, limit: 1 })}`);
      setRemedyData(payload);
      setEvidenceSource("remedy");
    } catch (error) {
      setErrors((prev) => ({ ...prev, remedy: error.message || "补救路径生成失败。" }));
    } finally {
      setLoading((prev) => ({ ...prev, remedy: false }));
    }
  }, [weakPoint]);

  const handleResetMastery = useCallback(async () => {
    setLoading((prev) => ({ ...prev, mastery: true }));
    try {
      const payload = await requestJson("/api/mastery/reset", { method: "POST" });
      setMasterySnapshot(payload);
      setDiagnosisData(null);
      setWorkflowData(null);
      setRecommendations(null);
      setRemedyData(null);
      setEvidenceSource("diagnosis");
      await refreshOverview();
    } finally {
      setLoading((prev) => ({ ...prev, mastery: false }));
    }
  }, [refreshOverview]);

  const handleRefreshRuntime = useCallback(async () => {
    setLoading((prev) => ({ ...prev, runtime: true }));
    setCacheActionMessage("");
    try {
      const [profilePayload, statusPayload] = await Promise.all([
        requestJson("/api/runtime-profile"),
        requestJson("/api/runtime-stack-status"),
      ]);
      setRuntimeProfile(profilePayload);
      setRuntimeStatus(statusPayload);
    } finally {
      setLoading((prev) => ({ ...prev, runtime: false }));
    }
  }, []);

  const handleClearRuntimeCache = useCallback(async () => {
    setLoading((prev) => ({ ...prev, runtime: true }));
    try {
      const result = await requestJson("/api/runtime-cache/clear", { method: "POST" });
      setCacheActionMessage(
        result?.redis_cache?.cleared
          ? "进程缓存和 Redis 命名空间缓存已清空。"
          : "进程缓存已清空；当前 Redis 侧没有额外可清理状态。",
      );
      await handleRefreshRuntime();
    } catch (error) {
      setCacheActionMessage(error.message || "缓存清理失败。");
    } finally {
      setLoading((prev) => ({ ...prev, runtime: false }));
    }
  }, [handleRefreshRuntime]);

  const statsMessage = useMemo(() => {
    if (errors.overview) return `加载状态存在部分失败：${errors.overview}`;
    if (!stats) return "正在读取知识库...";

    return `已加载 ${stats.book_count || 0} 本书，${stats.chunk_count || 0} 个检索文本块，${stats.layout_page_count || 0} 个页级版面索引，${stats.point_profile_count || 0} 个知识点画像，已生成 ${stats.pagerank_node_count || 0} 个 PageRank 节点、${stats.community_count || 0} 个社区簇，当前会话已记录 ${stats.tracked_diagnosis_event_count || 0} 次诊断。`;
  }, [errors.overview, stats]);

  return (
    <>
      {!currentProfile ? (
        <section className="profile-gate" id="profileGate">
          <div className="profile-gate-shell">
            <p className="profile-gate-kicker">角色选择</p>
            <div className="profile-gate-head">
              <span className="profile-gate-line" aria-hidden="true"></span>
              <h1>请选择您的身份角色</h1>
              <span className="profile-gate-line" aria-hidden="true"></span>
            </div>
            <div className="profile-role-grid" id="profileRoleGrid">
              {Object.entries(ROLE_PRESETS).map(([role, preset]) => (
                <button
                  className={`profile-role-card ${gateRole === role ? "is-active" : ""}`}
                  type="button"
                  data-role={role}
                  aria-label={`进入${preset.label}`}
                  key={role}
                  onClick={() => handleRoleSelect(role)}
                  onPointerOver={() => setHoveredRole(role)}
                >
                  <span className="profile-role-frame" aria-hidden="true"></span>
                  <span className="profile-role-mark">{role === "student" ? "学" : role === "teacher" ? "教" : "管"}</span>
                  <span className="profile-role-label">{preset.label}</span>
                  <strong>
                    {role === "student" ? "学习闭环入口" : role === "teacher" ? "课程建设工作台" : "系统治理工作台"}
                  </strong>
                </button>
              ))}
            </div>
          </div>
        </section>
      ) : null}

      <div className={`app-shell ${currentProfile ? "is-ready" : ""}`}>
        <aside className="app-sidebar">
          <a className="app-brand" href="/" aria-label="知学云卷首页">
            <span className="app-brand-seal">Edu</span>
            <span className="app-brand-text">知学云卷</span>
          </a>

          <nav className="app-nav" aria-label="主导航">
            <a className="app-nav-item is-active" href="#overview">
              总览
            </a>
            <a className="app-nav-item" href="#knowledge-graph-explorer">
              知识图谱
            </a>
          </nav>

          <div className="app-sidebar-note">
            <span>今日重点</span>
            <strong>先把薄弱链路补齐，再把运行态说清楚。</strong>
          </div>
        </aside>

        <main className="app-main">
          <header className="app-header" id="overview">
            <div>
              <p className="app-kicker">{activeProfile.headerKicker}</p>
              <h1>{activeProfile.headerTitle}</h1>
            </div>
            <div className="app-header-actions">
              <button className="app-ghost-action" type="button" onClick={handleResetRole}>
                切换角色
              </button>
              <a className="app-text-link" href="/login.html">
                退出
              </a>
              <button className="app-primary-action" type="button" onClick={handleQuickAction}>
                {activeProfile.primaryAction}
              </button>
            </div>
          </header>

          <section className="app-status-grid is-hidden" aria-label="学习状态概览">
            <article className="app-status-card is-wide" id="stats">
              {statsMessage}
            </article>
            <article className="app-status-card">
              <span>当前目标</span>
              <strong>{activeProfile.goal}</strong>
            </article>
            <article className="app-status-card">
              <span>当前阶段</span>
              <strong>{activeProfile.stage}</strong>
            </article>
          </section>

          <KnowledgeGraphExplorer />

          <section className="app-grid app-grid-primary is-hidden" id="knowledge-map">
            <section className="app-panel app-panel-map">
              <KnowledgeMapPanel
                data={knowledgeMap}
                selectedNodeId={selectedNodeId}
                onSelectNode={setSelectedNodeId}
                mapSearch={mapSearch}
                onMapSearchChange={setMapSearch}
              />
            </section>

            <aside className="app-panel app-panel-side">
              <div className="app-panel-head">
                <div>
                  <p className="app-section-label">Weakness</p>
                  <h2>当前掌握不足画像</h2>
                </div>
                <button className="app-ghost-action" type="button" onClick={handleResetMastery} disabled={loading.mastery}>
                  {loading.mastery ? "重置中..." : "清空"}
                </button>
              </div>
              <MasteryPanel snapshot={masterySnapshot} loading={loading.overview || loading.mastery} />
            </aside>
          </section>

          <section className="app-grid app-grid-tools is-hidden" id="diagnosis-workbench">
            <section className="app-panel">
              <div className="app-panel-head">
                <div>
                  <p className="app-section-label">Diagnosis</p>
                  <h2>学情诊断</h2>
                </div>
              </div>
              <div className="mode-row">
                <label className="mode-field">
                  <span>检索模式</span>
                  <select value={retrievalMode} onChange={(event) => setRetrievalMode(event.target.value)}>
                    <option value="hybrid">Hybrid（推荐）</option>
                    <option value="sparse">Sparse BM25</option>
                  </select>
                </label>
                <label className="mode-field mode-check">
                  <input checked={rerank} type="checkbox" onChange={(event) => setRerank(event.target.checked)} />
                  <span>启用重排</span>
                </label>
              </div>
              <label htmlFor="question">题目 / 问题</label>
              <textarea id="question" value={question} onChange={(event) => setQuestion(event.target.value)} />
              <label htmlFor="answer">学生回答</label>
              <textarea id="answer" value={answer} onChange={(event) => setAnswer(event.target.value)} />
              <button type="button" onClick={handleDiagnose} disabled={loading.diagnose}>
                {loading.diagnose ? "诊断中..." : "诊断并生成追问"}
              </button>
              <div className={`diagnosis-card ${diagnosisData ? "" : "empty"}`}>
                {loading.diagnose ? (
                  <div>正在进行结构化诊断与路径规划...</div>
                ) : errors.diagnose ? (
                  <div>诊断失败：{errors.diagnose}</div>
                ) : diagnosisData ? (
                  <>
                    <ConfidenceSummaryCard summary={diagnosisData.confidence_summary} />
                    <DiagnosisQualityCard quality={diagnosisData.diagnosis_quality} />
                    <WeakPointSummaryCard
                      primary={diagnosisData.primary_weak_point}
                      candidates={diagnosisData.weak_point_candidates}
                    />
                    <LearnerProfileCard memory={diagnosisData.learner_profile_memory || workflowData?.learner_profile_memory} />
                    <WorkflowCard workflow={workflowData} />
                    <HypergraphSummaryCard
                      effectiveMode={diagnosisData.effective_mode}
                      fallbackReason={diagnosisData.fallback_reason}
                      subgraph={diagnosisData.evidence_pack}
                      queryRoute={diagnosisData.query_route}
                      llmMode={diagnosisData.llm_participation_mode}
                      criticVerdict={diagnosisData.critic?.critic_verdict || workflowData?.critic?.critic_verdict}
                    />
                    <JudgeEvidenceCard diagnosis={diagnosisData} />
                    <CriticCard critic={diagnosisData.critic || workflowData?.critic} />
                    <article className="focus-card">
                      <div className="section-head">
                        <div>
                          <div className="eyebrow-inline">Diagnosis</div>
                          <h3>{diagnosisData.possible_weakness || "未识别"}</h3>
                        </div>
                        <div className="badge-row">
                          <Badge label={diagnosisData.effective_mode || "unknown"} tone="ok" />
                          <Badge label={diagnosisData.llm_participation_mode || "structured_fallback"} tone="neutral" />
                          <Badge label={diagnosisData.query_route ? `route ${diagnosisData.query_route}` : ""} tone="mid" />
                          <Badge label={diagnosisData.llm_used ? "LLM 已参与" : "LLM 未参与"} tone={diagnosisData.llm_used ? "ok" : "warn"} />
                          <Badge label={diagnosisData.fallback_reason} tone="warn" />
                          <Badge label={diagnosisData.status} tone={diagnosisData.diagnosis_ready ? "ok" : "warn"} />
                        </div>
                      </div>
                      <p className="summary">{diagnosisData.followup_question || ""}</p>
                      <div className="mini-grid confidence-grid">
                        <div>
                          <div className="mini-title">主弱点类型</div>
                          <div className="mini-item">{diagnosisData.structured_diagnosis?.weakness_type || "unknown"}</div>
                        </div>
                        <div>
                          <div className="mini-title">诊断置信度</div>
                          <div className="mini-item">{percent(diagnosisData.structured_diagnosis?.confidence)}</div>
                        </div>
                        <div>
                          <div className="mini-title">证据引用</div>
                          <div className="mini-item">{(diagnosisData.structured_diagnosis?.evidence_refs || []).length}</div>
                        </div>
                        <div>
                          <div className="mini-title">开放回答判断</div>
                          <div className="mini-item">{diagnosisData.kt_observation?.correctness_label || "unknown"}</div>
                        </div>
                        <div>
                          <div className="mini-title">画像更新</div>
                          <div className="mini-item">{(diagnosisData.profile_patch?.field_updates || []).length}</div>
                        </div>
                      </div>
                      <div className="hint-list">
                        {diagnosisData.dialogue_evidence?.misconception ? (
                          <div className="hint-item">{diagnosisData.dialogue_evidence.misconception}</div>
                        ) : null}
                        {diagnosisData.route_source ? (
                          <div className="hint-item">
                            route {diagnosisData.query_route || "concept"} / {diagnosisData.route_source}
                            {diagnosisData.requested_route ? ` / requested ${diagnosisData.requested_route}` : ""}
                            {diagnosisData.inferred_route ? ` / inferred ${diagnosisData.inferred_route}` : ""}
                          </div>
                        ) : null}
                        {diagnosisData.evidence_chain?.chain_type ? (
                          <div className="hint-item">
                            {diagnosisData.evidence_chain.chain_type} / coherence {diagnosisData.evidence_chain.chain_coherence_score ?? 0}
                          </div>
                        ) : null}
                        {diagnosisData.route_fusion?.fusion_mode ? (
                          <div className="hint-item">
                            {diagnosisData.route_fusion.fusion_mode} / page units {diagnosisData.route_fusion.page_unit_count ?? 0}
                          </div>
                        ) : null}
                        {(diagnosisData.structured_diagnosis?.evidence_refs || []).slice(0, 4).map((item) => (
                          <div className="hint-item" key={item}>
                            {item}
                          </div>
                        ))}
                        {diagnosisData.diagnosis_trace?.llm_raw_excerpt ? (
                          <div className="hint-item">{shortText(diagnosisData.diagnosis_trace.llm_raw_excerpt, 180)}</div>
                        ) : null}
                        <div className="badge-row">
                          <Badge
                            label={
                              diagnosisData.planner_summary?.prerequisite_coverage == null
                                ? ""
                                : `coverage ${percent(diagnosisData.planner_summary.prerequisite_coverage)}`
                            }
                            tone="mid"
                          />
                          <Badge label={diagnosisData.planner_summary?.prerequisite_coverage_label || ""} tone="neutral" />
                        </div>
                      </div>
                      <div className="hint-list">
                        {(diagnosisData.planner_summary?.shared_prerequisites || []).slice(0, 3).map((item, index) => (
                          <div className="hint-item" key={`${item}-${index}`}>
                            {item}
                          </div>
                        ))}
                      </div>
                      <div className="action-list">
                        {(diagnosisData.next_action || []).map((item) => (
                          <div className="action-item" key={item}>
                            {item}
                          </div>
                        ))}
                      </div>
                    </article>
                    <article className="focus-card">
                      <div className="section-head">
                        <div>
                          <div className="eyebrow-inline">Planner</div>
                          <h3>{diagnosisData.planner_summary?.target_point || "未稳定目标点"}</h3>
                        </div>
                      </div>
                      <div className="action-list">
                        {(diagnosisData.planner_summary?.learning_order || []).length ? (
                          diagnosisData.planner_summary.learning_order.map((item, index) => (
                            <div className="action-item" key={`${item}-${index}`}>
                              {item}
                            </div>
                          ))
                        ) : (
                          <div className="action-item">暂无补救路径摘要。</div>
                        )}
                      </div>
                    </article>
                    <ResourcePanel
                      resource={diagnosisData.multimodal_learning_resource || workflowData?.multimodal_learning_resource}
                    />
                    <RecommendationPanelV2 data={recommendations} />
                    <div className="profile-list">
                      {(diagnosisData.matched_profiles || []).length ? (
                        diagnosisData.matched_profiles.map((profile) => <ProfileCard key={profile.point_id || profile.knowledge_point} profile={profile} />)
                      ) : (
                        <div className="muted">没有匹配到知识点画像。</div>
                      )}
                    </div>
                  </>
                ) : (
                  <div>等待诊断结果...</div>
                )}
              </div>
            </section>

            <section className="app-panel">
              <div className="app-panel-head">
                <div>
                  <p className="app-section-label">Remedy</p>
                  <h2>薄弱点补救路径</h2>
                </div>
              </div>
              <div className="search-row">
                <input value={weakPoint} onChange={(event) => setWeakPoint(event.target.value)} />
                <button type="button" onClick={handleRemedy} disabled={loading.remedy}>
                  {loading.remedy ? "生成中..." : "生成路径"}
                </button>
              </div>
              <div className={`remedy-card ${remedyData ? "" : "empty"}`}>
                {loading.remedy ? (
                  <div>正在规划补救路径...</div>
                ) : errors.remedy ? (
                  <div>补救路径生成失败：{errors.remedy}</div>
                ) : remedyData ? (
                  <>
                    <ConfidenceSummaryCard summary={remedyData.confidence_summary} />
                    <article className="focus-card">
                      <div className="section-head">
                        <div>
                          <div className="eyebrow-inline">Recovery Path</div>
                          <h3>{remedyData.message || "已生成补救路径"}</h3>
                        </div>
                        <div className="badge-row">
                          <Badge label={remedyData.remedy_mode || "profile_reference"} tone="ok" />
                          <Badge label={`步骤 ${(remedyData.recovery_path || []).length}`} tone="mid" />
                        </div>
                      </div>
                    </article>
                    {remedyData.matched_profiles?.[0] ? <ProfileCard profile={remedyData.matched_profiles[0]} /> : null}
                    <div className="step-list">
                      {(remedyData.recovery_path || []).length ? (
                        remedyData.recovery_path.map((step, index) => (
                          <article className="step-card" key={`${step.step_type || "step"}-${index}`}>
                            <div className="step-index">{index + 1}</div>
                            <div>
                              <div className="step-type">{step.step_type || "step"}</div>
                              <h4>{step.title || ""}</h4>
                              <p className="summary">{step.reason || ""}</p>
                              {(step.evidence_pages || []).length ? (
                                <div className="step-evidence">
                                  <div className="mini-title">教材证据</div>
                                  <div className="concept-evidence-list">
                                    {(step.evidence_pages || []).map((page, pageIndex) => (
                                      <div className="concept-evidence-item" key={`${step.title}-${pageIndex}`}>
                                        <span>{page.book_title || page.book_id || "教材"}</span>
                                        <span>第 {page.pdf_page || "-"} 页</span>
                                      </div>
                                    ))}
                                  </div>
                                </div>
                              ) : null}
                            </div>
                          </article>
                        ))
                      ) : (
                        <div className="muted">暂时没有补救路径。</div>
                      )}
                    </div>
                    {(remedyData.topological_order || []).length ? (
                      <article className="focus-card">
                        <div className="section-head">
                          <div>
                            <div className="eyebrow-inline">Topological Order</div>
                            <h3>从基础到目标的学习顺序</h3>
                          </div>
                        </div>
                        <div className="action-list">
                          {remedyData.topological_order.slice(0, 8).map((item, index) => (
                            <div className="action-item" key={`${item.point_id || item.knowledge_point}-${index}`}>
                              {index + 1}. {item.knowledge_point || item.point_id}
                            </div>
                          ))}
                        </div>
                      </article>
                    ) : null}
                  </>
                ) : (
                  <div>等待补救路径...</div>
                )}
              </div>
            </section>
          </section>

          <section className="app-grid app-grid-tools is-hidden" id="evidence-workbench">
            <section className="app-panel">
              <div className="app-panel-head">
                <div>
                  <p className="app-section-label">Evidence</p>
                  <h2>教材证据检索</h2>
                </div>
              </div>
              <div className="search-row">
                <input value={query} onChange={(event) => setQuery(event.target.value)} />
                <button type="button" onClick={handleSearch} disabled={loading.search}>
                  {loading.search ? "检索中..." : "检索"}
                </button>
              </div>
              <div className="mode-hint">检索、诊断和工作流编排会复用上方的检索模式与重排开关。</div>
              <SearchResults data={searchData} loading={loading.search} error={errors.search} />
            </section>

            <section className="app-panel">
              <div className="app-panel-head">
                <div>
                  <p className="app-section-label">Page Trace</p>
                  <h2>诊断证据页</h2>
                </div>
                <div className="badge-row">
                  <Badge label={evidenceSource === "remedy" ? "当前显示补救证据" : "当前显示诊断证据"} tone="neutral" />
                </div>
              </div>
              <EvidencePagesPanel pages={evidencePages} />
            </section>
          </section>
        </main>
      </div>
    </>
  );
}
