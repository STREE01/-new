const MAP_STAGE_WIDTH = 1400;
const MAP_STAGE_HEIGHT = 820;
const PROFILE_STORAGE_KEY = "eduforge408-profile";

let knowledgeMapData = null;
let selectedMapNodeId = null;
let mapSearchTerm = "";
let currentProfile = null;

const ROLE_PRESETS = {
  student: {
    role: "student",
    label: "学生端",
    major: "计算机类",
    course: "408统考",
    stage: "初次上手",
    goal: "定位薄弱点",
    headerTitle: "把不会的地方，落到一张可追溯的知识图上。",
    headerKicker: "408 学情诊断",
    primaryAction: "开始诊断",
    gateNote: "",
  },
  teacher: {
    role: "teacher",
    label: "教师/教研端",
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

async function getJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

function short(text, size = 360) {
  if (!text) return "";
  return text.length > size ? `${text.slice(0, size)}...` : text;
}

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderBadge(label, tone = "neutral") {
  return `<span class="badge badge-${tone}">${escapeHtml(label)}</span>`;
}

function selectedRetrievalMode() {
  return document.querySelector("#retrievalMode")?.value || "hybrid";
}

function selectedRerank() {
  return Boolean(document.querySelector("#rerankToggle")?.checked);
}

function confidenceTone(level) {
  if (level === "page_only") return "warn";
  if (level === "weak") return "mid";
  return "ok";
}

function percent(value) {
  return `${Math.round((Number(value) || 0) * 100)}%`;
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

function normalizeText(text) {
  return String(text ?? "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "");
}

function riskTone(level) {
  if (level === "high") return "warn";
  if (level === "medium") return "mid";
  return "ok";
}

function subjectColor(subject) {
  if (subject === "计算机网络") return "#bd6a32";
  if (subject === "数据结构") return "#2d5a4a";
  return "#6d6f66";
}

function mapStatusLabel(status) {
  if (status === "focus") return "当前薄弱焦点";
  if (status === "related") return "关联链路";
  if (status === "recent") return "最近命中";
  return "全量知识点";
}

function mapStatusTone(status) {
  if (status === "focus") return "warn";
  if (status === "related") return "ok";
  if (status === "recent") return "mid";
  return "neutral";
}

function loadProfile() {
  try {
    const raw = localStorage.getItem(PROFILE_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function saveProfile(profile) {
  currentProfile = profile;
  localStorage.setItem(PROFILE_STORAGE_KEY, JSON.stringify(profile));
}

function applyProfileToDashboard(profile) {
  currentProfile = profile;
  document.querySelector("#dashboardGoal").textContent = profile?.goal || "定位掌握不足";
  document.querySelector("#dashboardStage").textContent = profile?.stage || "初次上手";

  const headerKicker = document.querySelector(".app-header .app-kicker");
  const headerTitle = document.querySelector(".app-header h1");

  if (headerKicker) {
    headerKicker.textContent = profile?.headerKicker || "408 学情诊断";
  }

  if (headerTitle) {
    headerTitle.textContent = profile?.headerTitle || "把不会的地方，落到一张可追溯的知识图上。";
  }

  const primaryAction = document.querySelector("#dashboardQuickDiagnose");
  if (primaryAction) {
    primaryAction.textContent = profile?.primaryAction || "开始诊断";
  }
}

function updateProfileGate(role = "student") {
  const roleCards = document.querySelectorAll(".profile-role-card");
  const selectionNote = document.querySelector("#profileSelectionNote");

  roleCards.forEach((card) => {
    card.classList.toggle("is-active", card.dataset.role === role);
  });

  if (selectionNote) {
    selectionNote.textContent = ROLE_PRESETS[role]?.gateNote || "";
  }
}

function openDashboardWithProfile(profile) {
  document.querySelector("#profileGate")?.setAttribute("hidden", "hidden");
  document.querySelector(".app-shell")?.classList.add("is-ready");
  applyProfileToDashboard(profile);
}

function showProfileGate() {
  document.querySelector("#profileGate")?.removeAttribute("hidden");
  document.querySelector(".app-shell")?.classList.remove("is-ready");
}

function renderConfidenceSummary(summary) {
  if (!summary) return "";
  const notes = summary.notes || [];
  return `
    <article class="confidence-card">
      <div class="section-head">
        <div>
          <div class="eyebrow-inline">Evidence Mode</div>
          <h3>${escapeHtml(summary.label || "参考结论")}</h3>
        </div>
        <div class="badge-row">
          ${renderBadge(summary.review_status_label || "状态未知", "neutral")}
          ${renderBadge(`题目质量 ${percent(summary.question_quality_signal)}`, confidenceTone(summary.level))}
          ${renderBadge(`证据 ${summary.evidence_level || "unknown"}`, riskTone(summary.evidence_level))}
        </div>
      </div>
      <p class="summary">${escapeHtml(summary.description || "")}</p>
      <div class="mini-grid confidence-grid">
        <div>
          <div class="mini-title">映射题目</div>
          <div class="mini-item">${escapeHtml(String(summary.mapped_question_count ?? 0))}</div>
        </div>
        <div>
          <div class="mini-title">高质量题目</div>
          <div class="mini-item">${escapeHtml(String(summary.ready_question_count ?? 0))}</div>
        </div>
        <div>
          <div class="mini-title">使用建议</div>
          <div class="mini-item">${escapeHtml(summary.level === "page_only" ? "先看教材页" : summary.level === "weak" ? "先证据后关系" : "可作诊断参考")}</div>
        </div>
      </div>
      <div class="hint-list">
        ${notes.map((item) => `<div class="hint-item">${escapeHtml(item)}</div>`).join("")}
      </div>
    </article>
  `;
}

async function loadStats() {
  const [stats, hypergraphStats] = await Promise.all([getJson("/api/stats"), getJson("/api/hypergraph/stats")]);
  document.querySelector("#stats").textContent =
    `已加载 ${stats.book_count} 本书，${stats.chunk_count} 个检索文本块，${stats.layout_page_count} 个页级版面索引，${stats.point_profile_count} 个知识点画像，超图节点 ${hypergraphStats.node_count || 0} 个、超边 ${hypergraphStats.edge_count || 0} 条，当前会话已记录 ${stats.tracked_diagnosis_event_count || 0} 次诊断。`;
  return stats;
}

function renderResults(results) {
  const root = document.querySelector("#results");
  if (!results.length) {
    root.innerHTML = "<p>没有找到相关教材证据。</p>";
    return;
  }

  root.innerHTML = results
    .map(
      (item) => `
        <article class="result">
          ${item.page_image ? `<img src="${item.page_image}" alt="page ${item.pdf_page}" />` : ""}
          <div>
            <div class="meta">${escapeHtml(item.book_title)} · PDF 第 ${item.pdf_page} 页 · score ${item.score}</div>
            <p class="text">${escapeHtml(short(item.text))}</p>
            <div class="blocks">版面块：${item.layout_blocks.length} 个，可用于后续 bbox 高亮</div>
          </div>
        </article>
      `,
    )
    .join("");
}

function renderHypergraphSummary(data) {
  const subgraph = data?.subgraph || {};
  const visualSupports = subgraph.visual_supports || [];
  const edges = subgraph.edges || [];
  return `
    <article class="focus-card">
      <div class="section-head">
        <div>
          <div class="eyebrow-inline">Hypergraph Retrieval</div>
          <h3>${escapeHtml(subgraph.focus_point_label || "未稳定焦点")}</h3>
        </div>
        <div class="badge-row">
          ${renderBadge(data?.effective_mode || "hypergraph", "ok")}
          ${data?.fallback_reason ? renderBadge(data.fallback_reason, "warn") : ""}
          ${renderBadge(`节点 ${subgraph.node_count || 0}`, "neutral")}
          ${renderBadge(`超边 ${subgraph.edge_count || 0}`, "mid")}
        </div>
      </div>
      <div class="mini-grid confidence-grid">
        <div>
          <div class="mini-title">视觉证据</div>
          <div class="mini-item">${escapeHtml(String(visualSupports.length))}</div>
        </div>
        <div>
          <div class="mini-title">Page 证据</div>
          <div class="mini-item">${escapeHtml(String((subgraph.page_evidence || []).length))}</div>
        </div>
        <div>
          <div class="mini-title">命中超边</div>
          <div class="mini-item">${escapeHtml(String(edges.length))}</div>
        </div>
      </div>
      <div class="hint-list">
        ${edges.slice(0, 4).map((item) => `<div class="hint-item">${escapeHtml(item.edge_type || "Edge")} · ${escapeHtml(item.label || "")}</div>`).join("") || '<div class="hint-item">当前没有稳定超边摘要。</div>'}
      </div>
    </article>
  `;
}

function renderConceptEvidenceMini(page) {
  return `
    <div class="concept-evidence-item">
      <span>${escapeHtml(page.book_title || page.book_id || "教材")}</span>
      <span>第 ${escapeHtml(String(page.pdf_page || "-"))} 页</span>
    </div>
  `;
}

function renderUnresolvedConcept(item) {
  const pages = (item.evidence_pages || []).slice(0, 2);
  return `
    <div class="concept-card">
      <div class="concept-top">
        <div class="concept-name">${escapeHtml(item.concept_label || "未命名概念")}</div>
        <div class="badge-row">
          ${renderBadge(`证据页 ${item.evidence_page_count || 0}`, (item.evidence_page_count || 0) > 0 ? "ok" : "mid")}
        </div>
      </div>
      <div class="concept-note">
        ${
          pages.length
            ? "当前只能稳定到概念层，建议先回看教材中的概念定义与例子。"
            : "当前还没有命中稳定的概念页证据，先保留为概念层提示，不强行下沉到具体知识点。"
        }
      </div>
      ${
        pages.length
          ? `
            <div class="concept-evidence-list">
              ${pages.map(renderConceptEvidenceMini).join("")}
            </div>
          `
          : ""
      }
    </div>
  `;
}

function renderStepEvidence(step) {
  const pages = (step.evidence_pages || []).slice(0, 2);
  if (!pages.length) return "";
  return `
    <div class="step-evidence">
      <div class="mini-title">教材证据</div>
      <div class="concept-evidence-list">
        ${pages.map(renderConceptEvidenceMini).join("")}
      </div>
    </div>
  `;
}

function renderProfile(profile) {
  if (!profile) return "";
  const prereq = (profile.recommended_prerequisites || []).slice(0, 2);
  const confuse = (profile.likely_confused_with || []).slice(0, 2);
  const incoming = (profile.often_confused_from || []).slice(0, 2);
  const unresolved = (profile.unresolved_prerequisites || []).slice(0, 2);
  return `
    <article class="profile-card">
      <div class="profile-top">
        <div>
          <div class="meta">${escapeHtml(profile.subject)} · ${escapeHtml(profile.chapter)}</div>
          <h3>${escapeHtml(profile.knowledge_point)}</h3>
        </div>
        <div class="badge-row">
          ${renderBadge(`先修 ${profile.risk_levels?.prerequisite || "unknown"}`, riskTone(profile.risk_levels?.prerequisite))}
          ${renderBadge(`混淆 ${profile.risk_levels?.confusion || "unknown"}`, riskTone(profile.risk_levels?.confusion))}
          ${renderBadge(`证据 ${profile.risk_levels?.evidence || "unknown"}`, riskTone(profile.risk_levels?.evidence))}
        </div>
      </div>
      <p class="summary">${escapeHtml(profile.diagnostic_summary || "")}</p>
      <div class="mini-grid">
        <div>
          <div class="mini-title">前置点</div>
          ${prereq.length ? prereq.map((item) => `<div class="mini-item">${escapeHtml(item.knowledge_point)} · ${item.prerequisite_score}</div>`).join("") : '<div class="mini-item muted">暂无明确前置点</div>'}
        </div>
        <div>
          <div class="mini-title">易混点</div>
          ${confuse.length ? confuse.map((item) => `<div class="mini-item">${escapeHtml(item.knowledge_point)} · ${item.tendency_score}</div>`).join("") : '<div class="mini-item muted">暂无主要外向混淆</div>'}
        </div>
        <div>
          <div class="mini-title">被谁带偏</div>
          ${incoming.length ? incoming.map((item) => `<div class="mini-item">${escapeHtml(item.knowledge_point)} · ${item.tendency_score}</div>`).join("") : '<div class="mini-item muted">暂无主要内向混淆</div>'}
        </div>
      </div>
      <div class="fallback-row">
        ${
          unresolved.length
            ? `
              <div class="fallback-note">概念层前置仍未稳定落点，下面先展示概念级证据，不强行映射到具体知识点。</div>
              <div class="concept-grid">
                ${unresolved.map(renderUnresolvedConcept).join("")}
              </div>
            `
            : ""
        }
      </div>
    </article>
  `;
}

function renderWeakPointSummary(primary, candidates) {
  if (!primary) return "";
  return `
    <article class="focus-card">
      <div class="section-head">
        <div>
          <div class="eyebrow-inline">Primary Weak Point</div>
          <h3>${escapeHtml(primary.knowledge_point || "未识别")}</h3>
          <p class="summary">${escapeHtml(primary.reason_summary || "")}</p>
        </div>
        <div class="badge-row">
          ${renderBadge(primary.reason_label || "候选薄弱点", "neutral")}
          ${renderBadge(primary.confidence_label || "待确认", confidenceTone(primary.confidence_level))}
        </div>
      </div>
      <div class="focus-meta">
        <div class="mini-item">${escapeHtml(primary.subject || "")} · ${escapeHtml(primary.chapter || "")}</div>
        <div class="mini-item">${escapeHtml(primary.action_hint || "")}</div>
      </div>
      ${
        candidates?.length
          ? `
            <div class="focus-candidate-list">
              ${candidates
                .map(
                  (item, index) => `
                    <div class="focus-candidate-item ${index === 0 ? "is-primary" : ""}">
                      <div>
                        <div class="mini-title">候选 ${index + 1}</div>
                        <div class="focus-candidate-name">${escapeHtml(item.knowledge_point || "未命名知识点")}</div>
                      </div>
                      <div class="badge-row">
                        ${renderBadge(item.reason_label || "候选薄弱点", "neutral")}
                        ${item.recommended_prerequisite ? renderBadge(`先补 ${item.recommended_prerequisite}`, "mid") : ""}
                        ${item.confusion_target ? renderBadge(`易混 ${item.confusion_target}`, "warn") : ""}
                      </div>
                    </div>
                  `,
                )
                .join("")}
            </div>
          `
          : ""
      }
    </article>
  `;
}

function renderMastery(snapshot) {
  const root = document.querySelector("#masteryPanel");
  if (!root) return;

  const topWeakPoints = snapshot?.top_weak_points || [];
  const recentDiagnoses = snapshot?.recent_diagnoses || [];
  if (!topWeakPoints.length) {
    root.classList.add("empty");
    root.innerHTML = escapeHtml(snapshot?.message || "完成几次诊断后，这里会汇总你反复薄弱的知识点。");
    return;
  }

  root.classList.remove("empty");
  root.innerHTML = `
    <article class="mastery-card">
      <div class="section-head">
        <div>
          <div class="eyebrow-inline">Mastery Snapshot</div>
          <h3>${escapeHtml(snapshot.message || "当前会话弱点汇总")}</h3>
        </div>
        <div class="badge-row">
          ${renderBadge(`诊断 ${snapshot.tracked_event_count || 0} 次`, "neutral")}
          ${renderBadge(`薄弱点 ${snapshot.distinct_weak_point_count || 0} 个`, "mid")}
        </div>
      </div>
      <div class="mini-grid mastery-summary-grid">
        <div>
          <div class="mini-title">高频薄弱学科</div>
          <div class="mini-item">${escapeHtml(Object.keys(snapshot.subject_distribution || {}).join("、") || "暂无")}</div>
        </div>
        <div>
          <div class="mini-title">最常见薄弱类型</div>
          <div class="mini-item">${escapeHtml(Object.keys(snapshot.reason_distribution || {})[0] || "暂无")}</div>
        </div>
      </div>
    </article>
    <div class="mastery-list">
      ${topWeakPoints
        .map(
          (item, index) => `
            <article class="mastery-item">
              <div class="mastery-rank">${index + 1}</div>
              <div class="mastery-main">
                <div class="section-head">
                  <div>
                    <div class="meta">${escapeHtml(item.subject || "")} · ${escapeHtml(item.chapter || "")}</div>
                    <h3>${escapeHtml(item.knowledge_point || "未命名知识点")}</h3>
                  </div>
                  <div class="badge-row">
                    ${renderBadge(`命中 ${item.hit_count || 0} 次`, "warn")}
                    ${renderBadge(item.dominant_reason_label || "候选薄弱点", "mid")}
                  </div>
                </div>
                <p class="summary">${escapeHtml(item.latest_reason_summary || "")}</p>
                <div class="mastery-tag-row">
                  ${item.recommended_prerequisite ? `<div class="mini-item">先补前置：${escapeHtml(item.recommended_prerequisite)}</div>` : ""}
                  ${item.confusion_target ? `<div class="mini-item">重点区分：${escapeHtml(item.confusion_target)}</div>` : ""}
                  <div class="mini-item">最近题目：${escapeHtml(short(item.latest_question || "", 56))}</div>
                </div>
              </div>
            </article>
          `,
        )
        .join("")}
    </div>
    ${
      recentDiagnoses.length
        ? `
          <div class="mastery-recent">
            <div class="mini-title">最近诊断</div>
            ${recentDiagnoses
              .map(
                (item) => `
                  <div class="mastery-recent-item">
                    <span>${escapeHtml(item.knowledge_point || "未命中知识点")}</span>
                    <span>${escapeHtml(short(item.question || "", 44))}</span>
                  </div>
                `,
              )
              .join("")}
          </div>
        `
        : ""
    }
  `;
}

function renderDiagnosisQualityCard(quality) {
  if (!quality) return "";
  const overallTone = quality.overall >= 0.8 ? "ok" : quality.overall >= 0.65 ? "mid" : "warn";
  return `
    <article class="confidence-card">
      <div class="section-head">
        <div>
          <div class="eyebrow-inline">Evaluation</div>
          <h3>${escapeHtml(quality.framework || "CIDDP-lite")}</h3>
        </div>
        <div class="badge-row">
          ${renderBadge(`overall ${percent(quality.overall || 0)}`, overallTone)}
          ${quality.overall_label ? renderBadge(quality.overall_label, overallTone) : ""}
        </div>
      </div>
      <div class="mini-grid confidence-grid">
        <div>
          <div class="mini-title">准确性</div>
          <div class="mini-item">${percent(quality.accuracy || 0)}</div>
        </div>
        <div>
          <div class="mini-title">可操作性</div>
          <div class="mini-item">${percent(quality.actionability || 0)}</div>
        </div>
        <div>
          <div class="mini-title">追问质量</div>
          <div class="mini-item">${percent(quality.followup_quality || 0)}</div>
        </div>
      </div>
      <div class="hint-list">
        ${(quality.notes || []).map((item) => `<div class="hint-item">${escapeHtml(item)}</div>`).join("")}
      </div>
    </article>
  `;
}

function renderRecommendationPanel(data) {
  const items = data?.items || [];
  return `
    <article class="focus-card recommendation-panel">
      <div class="section-head">
        <div>
          <div class="eyebrow-inline">Recommendation</div>
          <h3>下一组推荐练习</h3>
        </div>
        <div class="badge-row">
          ${renderBadge(data?.irt_mode || "bootstrap_1pl_heuristic", "neutral")}
          ${renderBadge(`题目 ${items.length}`, items.length ? "ok" : "mid")}
        </div>
      </div>
      <p class="summary">${escapeHtml(data?.note || "")}</p>
      <div class="recommendation-list">
        ${items.length ? items.map((item, index) => `
          <article class="recommendation-item">
            <div class="recommendation-rank">${index + 1}</div>
            <div class="recommendation-main">
              <div class="badge-row">
                ${renderBadge(item.subject || "408", "neutral")}
                ${renderBadge(`score ${item.recommendation_score ?? 0}`, "mid")}
                ${renderBadge(`I ${item.irt?.information_gain ?? 0}`, "ok")}
              </div>
              <p class="summary">${escapeHtml(short(item.stem || "", 96))}</p>
              <div class="mini-grid recommendation-mini-grid">
                <div><div class="mini-title">目标命中</div><div class="mini-item">${escapeHtml(String(item.recommendation_reason?.target_overlap ?? 0))}</div></div>
                <div><div class="mini-title">先修命中</div><div class="mini-item">${escapeHtml(String(item.recommendation_reason?.prerequisite_overlap ?? 0))}</div></div>
                <div><div class="mini-title">预测正确率</div><div class="mini-item">${percent(item.irt?.expected_correct ?? 0)}</div></div>
              </div>
            </div>
          </article>
        `).join("") : '<div class="muted">当前还没有稳定的薄弱点，推荐题暂未生成。</div>'}
      </div>
    </article>
  `;
}

function renderAgentWorkflowCard(workflow) {
  if (!workflow) return "";
  const summary = workflow.system_summary || {};
  return `
    <article class="focus-card workflow-card">
      <div class="section-head">
        <div>
          <div class="eyebrow-inline">Orchestrator</div>
          <h3>${escapeHtml(workflow.workflow_version || "openmaic-lite-v1")}</h3>
        </div>
        <div class="badge-row">
          ${(workflow.activated_agents || []).map((item) => renderBadge(item, "neutral")).join("")}
        </div>
      </div>
      <div class="mini-grid workflow-grid">
        <div><div class="mini-title">解析薄弱点</div><div class="mini-item">${escapeHtml(summary.resolved_weak_point || "未稳定识别")}</div></div>
        <div><div class="mini-title">检索模式</div><div class="mini-item">${escapeHtml(summary.retrieval_mode_effective || "sparse")}</div></div>
        <div><div class="mini-title">诊断模式</div><div class="mini-item">${escapeHtml(summary.diagnosis_mode || "unknown")}</div></div>
        <div><div class="mini-title">补救模式</div><div class="mini-item">${escapeHtml(summary.remedy_mode || "unknown")}</div></div>
        <div><div class="mini-title">评估框架</div><div class="mini-item">${escapeHtml(summary.evaluation_framework || "CIDDP-lite")}</div></div>
        <div><div class="mini-title">推荐模式</div><div class="mini-item">${escapeHtml(summary.recommendation_mode || "bootstrap_1pl_heuristic")}</div></div>
      </div>
    </article>
  `;
}

function renderEvidencePages(pages) {
  const root = document.querySelector("#evidencePanel");
  if (!pages?.length) {
    root.classList.add("empty");
    root.innerHTML = "暂时没有可展示的教材证据页。";
    return;
  }
  root.classList.remove("empty");
  root.innerHTML = pages
    .map(
      (page) => `
        <article class="evidence-card">
          ${
            page.page_image_url
              ? `
                <div class="page-preview">
                  <img src="${page.page_image_url}" alt="page ${page.pdf_page}" />
                  <div class="page-overlay">
                    ${(page.highlight_overlays || [])
                      .map(
                        (overlay) => `
                          <div
                            class="overlay-box"
                            title="${escapeHtml(overlay.block_id || "")}"
                            style="left:${overlay.left * 100}%;top:${overlay.top * 100}%;width:${overlay.width * 100}%;height:${overlay.height * 100}%"
                          >
                            <span>${escapeHtml(overlay.label || "")}</span>
                          </div>
                        `,
                      )
                      .join("")}
                  </div>
                </div>
              `
              : ""
          }
          <div>
            <div class="meta">${escapeHtml(page.book_title || page.book_id)} · PDF 第 ${page.pdf_page} 页</div>
            <div class="blocks">${escapeHtml(page.source_label || "教材证据页")} · 证据 chunk ${escapeHtml(String((page.chunk_ids || []).length))} 个 · 高亮块 ${escapeHtml(String(page.highlight_block_count || 0))} 个</div>
            ${
              (page.highlight_blocks || []).length
                ? `
                  <div class="highlight-list">
                    ${(page.highlight_blocks || [])
                      .map(
                        (block, index) => `
                          <div class="highlight-item">
                            <div class="highlight-meta">
                              <span>块 ${index + 1} · ${escapeHtml(block.block_id || "")}</span>
                              <span>match ${escapeHtml(String(block.match_score || 0))}</span>
                            </div>
                            <div class="highlight-text">${escapeHtml(short(block.text || "", 120))}</div>
                          </div>
                        `,
                      )
                      .join("")}
                  </div>
                `
                : '<div class="muted">当前页暂未定位到稳定的版面块，先按整页证据查看。</div>'
            }
          </div>
        </article>
      `,
    )
    .join("");
}

function renderDiagnosis(data, workflow = null, recommendations = null) {
  const root = document.querySelector("#diagnosis");
  const profiles = data.matched_profiles || [];
  const primaryWeakPoint = data.primary_weak_point || null;
  const weakPointCandidates = data.weak_point_candidates || [];
  const actions = data.next_action || [];
  const evidencePages = (data.evidence_pages || []).slice(0, 6);
  const diagnosisTrace = data.diagnosis_trace || {};
  const evidencePack = data.evidence_pack || {};

  root.classList.remove("empty");
  root.innerHTML = `
    ${renderConfidenceSummary(data.confidence_summary)}
    ${renderDiagnosisQualityCard(data.diagnosis_quality)}
    ${renderWeakPointSummary(primaryWeakPoint, weakPointCandidates)}
    ${renderAgentWorkflowCard(workflow)}
    ${renderHypergraphSummary({ effective_mode: data.effective_mode, fallback_reason: data.fallback_reason, subgraph: evidencePack })}
    <div class="section-head">
      <div>
        <div class="eyebrow-inline">Possible Weakness</div>
        <h3>${escapeHtml(data.possible_weakness || "未识别")}</h3>
      </div>
      <div class="badge-row">
        ${renderBadge(data.effective_mode || "unknown", "ok")}
        ${renderBadge(data.llm_used ? "LLM 已参与" : "LLM 未参与", data.llm_used ? "ok" : "warn")}
        ${data.fallback_reason ? renderBadge(data.fallback_reason, "warn") : ""}
      </div>
    </div>
    <p class="summary">${escapeHtml(data.followup_question || "")}</p>
    <div class="mini-grid confidence-grid">
      <div>
        <div class="mini-title">主弱点类型</div>
        <div class="mini-item">${escapeHtml(data?.structured_diagnosis?.weakness_type || "unknown")}</div>
      </div>
      <div>
        <div class="mini-title">诊断置信度</div>
        <div class="mini-item">${percent(data?.structured_diagnosis?.confidence || 0)}</div>
      </div>
      <div>
        <div class="mini-title">证据引用</div>
        <div class="mini-item">${escapeHtml(String((data?.structured_diagnosis?.evidence_refs || []).length))}</div>
      </div>
    </div>
    <div class="hint-list">
      ${(data?.structured_diagnosis?.evidence_refs || []).slice(0, 4).map((item) => `<div class="hint-item">${escapeHtml(item)}</div>`).join("")}
      ${diagnosisTrace?.llm_raw_excerpt ? `<div class="hint-item">${escapeHtml(short(diagnosisTrace.llm_raw_excerpt, 180))}</div>` : ""}
    </div>
    <div class="action-list">
      ${(actions || []).map((item) => `<div class="action-item">${escapeHtml(item)}</div>`).join("")}
    </div>
    <article class="focus-card">
      <div class="section-head">
        <div>
          <div class="eyebrow-inline">Planner</div>
          <h3>${escapeHtml(data?.planner_summary?.target_point || "未稳定目标点")}</h3>
        </div>
      </div>
      <div class="action-list">
        ${(data?.planner_summary?.learning_order || []).map((item) => `<div class="action-item">${escapeHtml(item)}</div>`).join("") || '<div class="action-item">暂无补救路径摘要。</div>'}
      </div>
    </article>
    ${renderRecommendationPanel(recommendations)}
    <div class="profile-list">
      ${profiles.map(renderProfile).join("") || '<div class="muted">没有匹配到知识点画像。</div>'}
    </div>
  `;
  renderEvidencePages(evidencePages);
}

function renderRemedy(data) {
  const root = document.querySelector("#remedy");
  const steps = data.recovery_path || [];
  const profile = (data.matched_profiles || [])[0];
  const evidencePages = (data.evidence_pages || []).slice(0, 6);

  root.classList.remove("empty");
  root.innerHTML = `
    ${renderConfidenceSummary(data.confidence_summary)}
    <div class="section-head">
      <div>
        <div class="eyebrow-inline">Recovery Path</div>
        <h3>${escapeHtml(data.message || "已生成补救路径")}</h3>
      </div>
    </div>
    ${profile ? renderProfile(profile) : ""}
    <div class="step-list">
      ${steps
        .map(
          (step, index) => `
            <article class="step-card">
              <div class="step-index">${index + 1}</div>
              <div>
                <div class="step-type">${escapeHtml(step.step_type || "step")}</div>
                <h4>${escapeHtml(step.title || "")}</h4>
                <p class="summary">${escapeHtml(step.reason || "")}</p>
                ${renderStepEvidence(step)}
              </div>
            </article>
          `,
        )
        .join("") || '<div class="muted">暂时没有补救路径。</div>'}
    </div>
  `;
  renderEvidencePages(evidencePages);
}

function buildGraphNeighbors(edges) {
  const neighbors = new Map();
  (edges || []).forEach((edge) => {
    if (!neighbors.has(edge.source)) neighbors.set(edge.source, new Set());
    if (!neighbors.has(edge.target)) neighbors.set(edge.target, new Set());
    neighbors.get(edge.source).add(edge.target);
    neighbors.get(edge.target).add(edge.source);
  });
  return neighbors;
}

function buildDefaultShowcaseIds(data) {
  const nodes = data?.nodes || [];
  const grouped = new Map();
  nodes.forEach((node) => {
    const key = node.chapter_key || `${node.subject}::${node.chapter}`;
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(node);
  });

  const showcase = [];
  [...grouped.entries()]
    .sort((a, b) => String(a[0]).localeCompare(String(b[0])))
    .forEach(([, chapterNodes]) => {
      const best = [...chapterNodes].sort((a, b) => {
        const degreeDiff = (b.degree || 0) - (a.degree || 0);
        if (degreeDiff) return degreeDiff;
        const qualityDiff = (b.question_quality_signal || 0) - (a.question_quality_signal || 0);
        if (qualityDiff) return qualityDiff;
        return String(a.label || "").localeCompare(String(b.label || ""));
      })[0];
      if (best) showcase.push(best.id);
    });

  return showcase.slice(0, 12);
}

function selectPeripheralNodeIds(data, contextCoreIds, selectedId, limit = 16) {
  const nodes = (data?.nodes || []).filter((node) => !contextCoreIds.has(node.id) && node.id !== selectedId);
  const grouped = new Map();

  nodes.forEach((node) => {
    const key = node.chapter_key || `${node.subject}::${node.chapter}`;
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(node);
  });

  const groups = [...grouped.values()]
    .map((items) =>
      [...items].sort((a, b) => {
        const degreeDiff = (b.degree || 0) - (a.degree || 0);
        if (degreeDiff) return degreeDiff;
        const qualityDiff = (b.question_quality_signal || 0) - (a.question_quality_signal || 0);
        if (qualityDiff) return qualityDiff;
        return String(a.label || "").localeCompare(String(b.label || ""));
      }),
    )
    .sort((a, b) => {
      const chapterDiff = (a[0]?.chapter_sequence || 0) - (b[0]?.chapter_sequence || 0);
      if (chapterDiff) return chapterDiff;
      return String(a[0]?.subject || "").localeCompare(String(b[0]?.subject || ""));
    });

  const picked = [];
  let round = 0;
  while (picked.length < limit && groups.some((items) => items[round])) {
    groups.forEach((items) => {
      if (picked.length >= limit) return;
      if (items[round]) picked.push(items[round].id);
    });
    round += 1;
  }
  return new Set(picked);
}

function buildKnowledgeMapContext(data, term, selectedId, neighborMap) {
  const nodes = data?.nodes || [];
  const focusIds = new Set(nodes.filter((node) => node.status === "focus").map((node) => node.id));
  const relatedIds = new Set(nodes.filter((node) => node.status === "related").map((node) => node.id));
  const recentIds = new Set(nodes.filter((node) => node.status === "recent").map((node) => node.id));
  const matchIds = new Set(nodes.filter((node) => mapNodeMatches(node, term)).map((node) => node.id));
  const coreIds = new Set([...focusIds, ...relatedIds, ...recentIds, ...matchIds]);

  if (selectedId) {
    coreIds.add(selectedId);
    (neighborMap.get(selectedId) || []).forEach((nodeId) => coreIds.add(nodeId));
  }

  if (!coreIds.size) {
    buildDefaultShowcaseIds(data).forEach((nodeId) => coreIds.add(nodeId));
  }

  const highlightedIds = new Set(coreIds);
  if (selectedId) {
    highlightedIds.add(selectedId);
    (neighborMap.get(selectedId) || []).forEach((nodeId) => highlightedIds.add(nodeId));
  }

  const peripheralIds = selectPeripheralNodeIds(data, coreIds, selectedId, coreIds.size ? 14 : 10);
  const visibleIds = new Set([...coreIds, ...peripheralIds]);
  if (selectedId) visibleIds.add(selectedId);

  return {
    focusIds,
    relatedIds,
    recentIds,
    matchIds,
    coreIds,
    peripheralIds,
    visibleIds,
    highlightedIds,
  };
}

function buildKnowledgeMapLayout(data, context) {
  const nodes = data?.nodes || [];
  const subjects = data?.subjects?.length ? data.subjects : [{ name: "知识体系", node_count: nodes.length }];
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const statusRank = { focus: 0, related: 1, recent: 2, idle: 3 };
  const subjectCount = Math.max(subjects.length, 1);
  const centerX = MAP_STAGE_WIDTH / 2;
  const centerY = MAP_STAGE_HEIGHT / 2 + 28;

  const positions = {};
  const subjectAnchors = subjects.map((subject, index) => {
    const x = subjectCount === 1 ? centerX : 310 + ((MAP_STAGE_WIDTH - 620) / Math.max(subjectCount - 1, 1)) * index;
    return {
      name: subject.name,
      x,
      y: 118,
      ...subject,
    };
  });

  const selectedNode = context.selectedId ? nodeById.get(context.selectedId) : null;
  if (selectedNode) {
    positions[selectedNode.id] = { x: centerX, y: centerY };
  }

  const coreNodes = nodes
    .filter((node) => context.coreIds.has(node.id) && node.id !== context.selectedId)
    .sort((a, b) => {
      const statusDiff = (statusRank[a.status] || 9) - (statusRank[b.status] || 9);
      if (statusDiff) return statusDiff;
      const degreeDiff = (b.degree || 0) - (a.degree || 0);
      if (degreeDiff) return degreeDiff;
      return String(a.label || "").localeCompare(String(b.label || ""));
    });

  const innerRingCount = Math.min(coreNodes.length, 8);
  const outerRingCount = Math.max(0, coreNodes.length - innerRingCount);
  coreNodes.forEach((node, index) => {
    const inOuterRing = index >= innerRingCount;
    const countOnRing = inOuterRing ? outerRingCount : innerRingCount;
    const indexOnRing = inOuterRing ? index - innerRingCount : index;
    const radiusX = inOuterRing ? 320 : 188;
    const radiusY = inOuterRing ? 176 : 122;
    const angleBase = selectedNode ? -Math.PI / 2 : -Math.PI / 2 + 0.22;
    const angle = angleBase + (2 * Math.PI * indexOnRing) / Math.max(countOnRing, 1) + (inOuterRing ? 0.16 : 0);
    const subjectOffset =
      subjects.findIndex((subject) => subject.name === node.subject) * 0.09 * (subjectCount > 1 ? 1 : 0);

    positions[node.id] = {
      x: clamp(centerX + Math.cos(angle + subjectOffset) * radiusX, 108, MAP_STAGE_WIDTH - 108),
      y: clamp(centerY + Math.sin(angle + subjectOffset) * radiusY, 156, MAP_STAGE_HEIGHT - 84),
    };
  });

  const backgroundNodes = nodes.filter((node) => context.peripheralIds.has(node.id));
  const backgroundBySubject = new Map();
  backgroundNodes.forEach((node) => {
    if (!backgroundBySubject.has(node.subject)) backgroundBySubject.set(node.subject, []);
    backgroundBySubject.get(node.subject).push(node);
  });

  const backgroundRanges =
    subjectCount === 1
      ? [[-Math.PI * 0.85, Math.PI * 0.85]]
      : subjects.map((_, index) => {
          if (subjectCount === 2) {
            return index === 0 ? [Math.PI * 0.72, Math.PI * 1.28] : [-Math.PI * 0.28, Math.PI * 0.28];
          }
          const slice = (2 * Math.PI) / subjectCount;
          const start = -Math.PI / 2 + slice * index;
          return [start, start + slice];
        });

  subjects.forEach((subject, subjectIndex) => {
    const pool = (backgroundBySubject.get(subject.name) || []).sort((a, b) => {
      const chapterDiff = (a.chapter_sequence || 0) - (b.chapter_sequence || 0);
      if (chapterDiff) return chapterDiff;
      const degreeDiff = (b.degree || 0) - (a.degree || 0);
      if (degreeDiff) return degreeDiff;
      return String(a.label || "").localeCompare(String(b.label || ""));
    });

    const [startAngle, endAngle] = backgroundRanges[subjectIndex] || backgroundRanges[0];
    pool.forEach((node, index) => {
      const angle =
        startAngle +
        ((endAngle - startAngle) * (index + 0.5)) / Math.max(pool.length, 1) +
        Math.sin(index * 0.77 + subjectIndex) * 0.018;
      const radiusX = 524 - (index % 4) * 26;
      const radiusY = 282 - (index % 5) * 18;
      positions[node.id] = {
        x: clamp(centerX + Math.cos(angle) * radiusX, 40, MAP_STAGE_WIDTH - 40),
        y: clamp(centerY + Math.sin(angle) * radiusY, 96, MAP_STAGE_HEIGHT - 48),
      };
    });
  });

  const chapterAnchors = [];
  const activeChapterKeys = new Set(
    nodes
      .filter((node) => context.coreIds.has(node.id) || node.id === context.selectedId)
      .map((node) => node.chapter_key),
  );

  activeChapterKeys.forEach((chapterKey) => {
    const chapterNodes = nodes.filter((node) => node.chapter_key === chapterKey && positions[node.id]);
    if (!chapterNodes.length) return;
    const sample = chapterNodes[0];
    const avgX = chapterNodes.reduce((sum, node) => sum + positions[node.id].x, 0) / chapterNodes.length;
    const minY = Math.min(...chapterNodes.map((node) => positions[node.id].y));
    chapterAnchors.push({
      key: chapterKey,
      label: sample.chapter,
      x: avgX,
      y: clamp(minY - 42, 148, MAP_STAGE_HEIGHT - 52),
      focusCount: chapterNodes.some((node) => node.status === "focus") ? 1 : 0,
    });
  });

  return { positions, chapterAnchors, subjectAnchors };
}

function buildEdgeGeometry(source, target, edgeType) {
  const dx = target.x - source.x;
  const dy = target.y - source.y;
  const distance = Math.hypot(dx, dy) || 1;
  const midX = (source.x + target.x) / 2;
  const midY = (source.y + target.y) / 2;
  const normalX = -dy / distance;
  const normalY = dx / distance;
  const curve = edgeType === "confusion" ? Math.min(92, distance * 0.18) : Math.min(54, distance * 0.11);
  const direction = edgeType === "confusion" ? 1 : -1;
  const controlX = midX + normalX * curve * direction;
  const controlY = midY + normalY * curve * direction;
  return {
    path: `M ${source.x} ${source.y} Q ${controlX} ${controlY} ${target.x} ${target.y}`,
    labelX: (midX + controlX) / 2,
    labelY: (midY + controlY) / 2,
  };
}

function mapNodeMatches(node, term) {
  if (!term) return true;
  return [node.label, node.subject, node.chapter].some((item) => normalizeText(item).includes(term));
}

function renderPointRelationList(items, emptyLabel) {
  if (!items?.length) return `<div class="muted">${escapeHtml(emptyLabel)}</div>`;
  return items
    .map(
      (item) => `
        <div class="relation-item">
          <span>${escapeHtml(item.knowledge_point || "未命名知识点")}</span>
          <span>${escapeHtml(item.score ? String(item.score) : "已关联")}</span>
        </div>
      `,
    )
    .join("");
}

function renderMapEvidenceList(pages) {
  if (!pages?.length) return '<div class="muted">当前没有挂到稳定的教材证据页。</div>';
  return pages
    .map(
      (page) => `
        <div class="map-evidence-item">
          <span>${escapeHtml(page.book_title || page.book_id || "教材")}</span>
          <span>第 ${escapeHtml(String(page.pdf_page || "-"))} 页</span>
        </div>
      `,
    )
    .join("");
}

function renderMapOverview(data) {
  const root = document.querySelector("#mapOverview");
  const overview = data?.overview || {};
  const stats = data?.stats || {};
  const topWeakPoints = data?.top_weak_points || [];
  const activeSubjects = (data?.subjects || []).filter((item) => item.focus_count || item.related_count).slice(0, 4);

  root.innerHTML = `
    <div class="map-overview-hero">
      <div>
        <div class="eyebrow-inline">Panorama</div>
        <h3>${escapeHtml(overview.focus_point_label ? `优先补强：${overview.focus_point_label}` : "用户知识图谱已就绪")}</h3>
        <p class="summary">${escapeHtml(overview.message || "先做几道诊断题，图上会逐渐点亮你的薄弱链路。")}</p>
      </div>
      <div class="badge-row">
        ${renderBadge(`${stats.node_count || 0} 个知识点`, "neutral")}
        ${renderBadge(`${stats.edge_count || 0} 条关系`, "neutral")}
        ${renderBadge(`${stats.focus_count || 0} 个当前焦点`, stats.focus_count ? "warn" : "neutral")}
        ${overview.weakest_subject ? renderBadge(`当前薄弱学科 ${overview.weakest_subject}`, "mid") : ""}
      </div>
    </div>
    ${
      activeSubjects.length
        ? `
          <div class="map-subject-strip">
            ${activeSubjects
              .map(
                (item) => `
                  <div class="map-subject-pill" style="--subject-color:${subjectColor(item.name)}">
                    <strong>${escapeHtml(item.name)}</strong>
                    <span>${item.focus_count ? `${item.focus_count} 个焦点点亮` : `${item.node_count} 个知识点`}</span>
                  </div>
                `,
              )
              .join("")}
          </div>
        `
        : ""
    }
    ${
      topWeakPoints.length
        ? `
          <div class="map-focus-strip">
            ${topWeakPoints
              .map(
                (item, index) => `
                  <button type="button" class="map-focus-chip" data-node-id="${escapeHtml(item.point_id || "")}">
                    <span class="map-focus-rank">${index + 1}</span>
                    <span>${escapeHtml(item.knowledge_point || "未命名知识点")}</span>
                  </button>
                `,
              )
              .join("")}
          </div>
        `
        : '<div class="map-focus-empty">还没有稳定聚焦的薄弱点，先从上面的学情诊断开始。</div>'
    }
  `;
}

function renderKnowledgeMapDetail(data) {
  const root = document.querySelector("#knowledgeMapDetail");
  const nodes = data?.nodes || [];
  const node = nodes.find((item) => item.id === selectedMapNodeId);

  if (!node) {
    const topWeakPoints = data?.top_weak_points || [];
    root.innerHTML = `
      <div class="map-detail-card map-detail-card-empty">
        <div class="eyebrow-inline">Node Detail</div>
        <h3>${escapeHtml(data?.overview?.focus_point_label ? "可以从右侧焦点开始看" : "从图上选一个知识点")}</h3>
        <p class="summary">${escapeHtml(data?.overview?.message || "先做几道诊断题，或者直接点击图上的知识点查看关系。")}</p>
        ${
          topWeakPoints.length
            ? `
              <div class="map-focus-strip compact">
                ${topWeakPoints
                  .map(
                    (item, index) => `
                      <button type="button" class="map-focus-chip" data-node-id="${escapeHtml(item.point_id || "")}">
                        <span class="map-focus-rank">${index + 1}</span>
                        <span>${escapeHtml(item.knowledge_point || "未命名知识点")}</span>
                      </button>
                    `,
                  )
                  .join("")}
              </div>
            `
            : ""
        }
      </div>
    `;
    return;
  }

  const relatedEdgeCount = (data?.edges || []).filter((edge) => edge.source === node.id || edge.target === node.id).length;
  root.innerHTML = `
    <div class="map-detail-card">
      <div class="map-detail-head">
        <div>
          <div class="eyebrow-inline">Knowledge Point</div>
          <h3>${escapeHtml(node.label || "未命名知识点")}</h3>
          <p class="summary">${escapeHtml(node.latest_reason_summary || node.diagnostic_summary || "这个知识点已经被纳入当前用户知识图谱。")}</p>
        </div>
        <div class="badge-row">
          ${renderBadge(node.subject || "未分类", "neutral")}
          ${renderBadge(mapStatusLabel(node.status), mapStatusTone(node.status))}
          ${renderBadge(`证据 ${node.risk_levels?.evidence || "unknown"}`, riskTone(node.risk_levels?.evidence))}
        </div>
      </div>
      <div class="map-detail-meta">${escapeHtml(node.chapter || "")}</div>
      <div class="map-metric-grid">
        <div>
          <div class="mini-title">命中次数</div>
          <div class="mini-item">${escapeHtml(String(node.hit_count || 0))}</div>
        </div>
        <div>
          <div class="mini-title">题目质量</div>
          <div class="mini-item">${escapeHtml(percent(node.question_quality_signal || 0))}</div>
        </div>
        <div>
          <div class="mini-title">关联关系</div>
          <div class="mini-item">${escapeHtml(String(relatedEdgeCount))}</div>
        </div>
      </div>
      ${
        node.latest_question
          ? `
            <div class="map-detail-section">
              <div class="mini-title">最近触发题目</div>
              <div class="map-note">${escapeHtml(short(node.latest_question, 88))}</div>
            </div>
          `
          : ""
      }
      ${
        node.latest_action_hint
          ? `
            <div class="map-detail-section">
              <div class="mini-title">当前建议</div>
              <div class="map-note">${escapeHtml(node.latest_action_hint)}</div>
            </div>
          `
          : ""
      }
      <div class="map-detail-section">
        <div class="mini-title">先修关系</div>
        <div class="relation-list">${renderPointRelationList(node.recommended_prerequisites, "当前没有明确的先修关系。")}</div>
      </div>
      <div class="map-detail-section">
        <div class="mini-title">易混关系</div>
        <div class="relation-list">${renderPointRelationList(node.likely_confused_with, "当前没有明显的外向易混点。")}</div>
      </div>
      <div class="map-detail-section">
        <div class="mini-title">容易被谁带偏</div>
        <div class="relation-list">${renderPointRelationList(node.often_confused_from, "当前没有明显的内向误带来源。")}</div>
      </div>
      <div class="map-detail-section">
        <div class="mini-title">教材证据页</div>
        <div class="map-evidence-list">${renderMapEvidenceList(node.evidence_pages)}</div>
      </div>
    </div>
  `;
}

function renderKnowledgeMap(data) {
  knowledgeMapData = data;
  renderMapOverview(data);

  const nodeLookup = new Map((data?.nodes || []).map((node) => [node.id, node]));
  const term = normalizeText(mapSearchTerm);
  const matches = (data?.nodes || []).filter((node) => mapNodeMatches(node, term));
  if (selectedMapNodeId && !nodeLookup.has(selectedMapNodeId)) {
    selectedMapNodeId = null;
  }
  if (!selectedMapNodeId) {
    selectedMapNodeId =
      data?.selected_node_id ||
      data?.top_weak_points?.[0]?.point_id ||
      matches[0]?.id ||
      buildDefaultShowcaseIds(data)[0] ||
      null;
  }
  if (term && matches.length && (!selectedMapNodeId || !matches.some((node) => node.id === selectedMapNodeId))) {
    selectedMapNodeId = matches[0].id;
  }

  const neighborMap = buildGraphNeighbors(data?.edges || []);
  const context = buildKnowledgeMapContext(data, term, selectedMapNodeId, neighborMap);
  context.selectedId = selectedMapNodeId;
  const layout = buildKnowledgeMapLayout(data, context);
  const highlightedNodeIds = new Set(context.highlightedIds);

  const chapterLayer = document.querySelector("#knowledgeMapChapters");
  const nodeLayer = document.querySelector("#knowledgeMapNodes");
  const edgeLayer = document.querySelector("#knowledgeMapEdges");

  chapterLayer.innerHTML = `
    ${layout.subjectAnchors
      .map(
        (subject) => `
          <div
            class="map-subject-label"
            style="left:${(subject.x / MAP_STAGE_WIDTH) * 100}%;top:${(subject.y / MAP_STAGE_HEIGHT) * 100}%;--subject-color:${subjectColor(subject.name)}"
          >
            ${escapeHtml(subject.name)}
          </div>
        `,
      )
      .join("")}
    ${layout.chapterAnchors
      .map(
        (chapter) => `
          <div
            class="map-chapter-chip ${chapter.focusCount ? "is-active" : ""}"
            style="left:${(chapter.x / MAP_STAGE_WIDTH) * 100}%;top:${(chapter.y / MAP_STAGE_HEIGHT) * 100}%"
          >
            ${escapeHtml(chapter.label)}
          </div>
        `,
      )
      .join("")}
  `;

  edgeLayer.innerHTML = (data?.edges || [])
    .map((edge) => {
      const source = layout.positions[edge.source];
      const target = layout.positions[edge.target];
      if (!source || !target) return "";
      const shouldRenderEdge = context.visibleIds.has(edge.source) && context.visibleIds.has(edge.target);
      if (!shouldRenderEdge) return "";

      const geometry = buildEdgeGeometry(source, target, edge.type);
      const isSelected = selectedMapNodeId && (edge.source === selectedMapNodeId || edge.target === selectedMapNodeId);
      const isHighlighted = highlightedNodeIds.has(edge.source) || highlightedNodeIds.has(edge.target);
      const isDimmed = Boolean(term) && !isHighlighted;

      return `
        <g class="map-edge is-${edge.type} ${edge.active ? "is-active" : ""} ${isSelected ? "is-selected" : ""} ${isDimmed ? "is-dimmed" : ""}">
          <path d="${geometry.path}"></path>
          ${
            isSelected
              ? `<text x="${geometry.labelX}" y="${geometry.labelY}" text-anchor="middle">${escapeHtml(edge.label || "")}</text>`
              : ""
          }
        </g>
      `;
    })
    .join("");

  nodeLayer.innerHTML = (data?.nodes || [])
    .map((node) => {
      const position = layout.positions[node.id];
      if (!position) return "";
      if (!context.visibleIds.has(node.id) && node.id !== selectedMapNodeId) return "";
      const isMatch = term ? mapNodeMatches(node, term) : false;
      const isHighlighted = highlightedNodeIds.has(node.id);
      const isDimmed = Boolean(term) && !isMatch && !isHighlighted;
      const isBackground = context.peripheralIds.has(node.id) && node.id !== selectedMapNodeId && !isMatch;
      const showLabel = !isBackground || isHighlighted;
      const shortChapter = String(node.chapter || "").replace(/^第\d+章\s*/, "");

      return `
        <button
          type="button"
          class="map-node is-${node.status} ${isBackground ? "is-background" : ""} ${node.id === selectedMapNodeId ? "is-selected" : ""} ${isMatch ? "is-match" : ""} ${isDimmed ? "is-dimmed" : ""}"
          data-node-id="${escapeHtml(node.id)}"
          aria-label="${escapeHtml(node.label || "未命名知识点")}"
          style="left:${(position.x / MAP_STAGE_WIDTH) * 100}%;top:${(position.y / MAP_STAGE_HEIGHT) * 100}%;--node-accent:${subjectColor(node.subject)};--node-glow:${Math.max(0.12, node.weakness_score || 0)}"
        >
          ${
            showLabel
              ? `
                <span class="map-node-title">${escapeHtml(node.label || "未命名知识点")}</span>
                <span class="map-node-meta">${escapeHtml(shortChapter || node.subject || "")}</span>
                ${node.hit_count ? `<span class="map-node-count">${escapeHtml(String(node.hit_count))}</span>` : ""}
              `
              : `<span class="visually-hidden">${escapeHtml(node.label || "未命名知识点")}</span>`
          }
        </button>
      `;
    })
    .join("");

  renderKnowledgeMapDetail(data);
}

async function search() {
  const q = document.querySelector("#query").value.trim();
  const retrievalMode = selectedRetrievalMode();
  const rerank = selectedRerank();
  const [data, hypergraph] = await Promise.all([
    getJson(`/api/search?q=${encodeURIComponent(q)}&limit=6&retrieval_mode=${encodeURIComponent(retrievalMode)}&rerank=${rerank}`),
    getJson(`/api/hypergraph/search?q=${encodeURIComponent(q)}&limit=6&rerank=${rerank}&expand=true`),
  ]);
  renderResults(data.results);
  document.querySelector("#results")?.insertAdjacentHTML("afterbegin", renderHypergraphSummary(hypergraph));
}

async function loadMastery() {
  const snapshot = await getJson("/api/mastery?limit=8");
  renderMastery(snapshot);
}

async function loadKnowledgeMap() {
  const data = await getJson("/api/knowledge-map?limit=10");
  renderKnowledgeMap(data);
}

async function diagnose(track = true) {
  const question = document.querySelector("#question").value.trim();
  const student_answer = document.querySelector("#answer").value.trim();
  const retrievalMode = selectedRetrievalMode();
  const rerank = selectedRerank();
  let data;
  try {
    data = await getJson("/api/diagnose", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, student_answer, track, retrieval_mode: retrievalMode, rerank }),
    });
  } catch (error) {
    document.querySelector("#diagnosis").classList.remove("empty");
    document.querySelector("#diagnosis").innerHTML = `
      <article class="focus-card">
        <div class="section-head">
          <div>
            <div class="eyebrow-inline">LLM Mainline</div>
            <h3>当前环境未就绪</h3>
          </div>
          <div class="badge-row">
            ${renderBadge("required_llm_not_ready", "warn")}
          </div>
        </div>
        <p class="summary">${escapeHtml(error.message || "LLM diagnosis mainline is not ready")}</p>
      </article>
    `;
    return;
  }
  const resolvedWeakPoint = data?.primary_weak_point?.knowledge_point || document.querySelector("#weakPoint")?.value?.trim() || "";
  if (resolvedWeakPoint) {
    document.querySelector("#weakPoint").value = resolvedWeakPoint;
  }
  const [workflow, recommendations] = await Promise.all([
    getJson(`/api/agent-workflow?question=${encodeURIComponent(question)}&student_answer=${encodeURIComponent(student_answer)}&weak_point=${encodeURIComponent(resolvedWeakPoint)}&retrieval_mode=${encodeURIComponent(retrievalMode)}&rerank=${rerank}&track=false`),
    getJson(`/api/recommend-questions?weak_point=${encodeURIComponent(resolvedWeakPoint)}&limit=5`),
  ]);
  renderDiagnosis(data, workflow, recommendations);
  renderMastery(data.mastery_snapshot);
  await Promise.all([loadStats(), loadKnowledgeMap()]);
}

async function remedy() {
  const weakPoint = document.querySelector("#weakPoint").value.trim();
  const data = await getJson(`/api/remedy?weak_point=${encodeURIComponent(weakPoint)}&limit=1`);
  renderRemedy(data);
}

async function resetMastery() {
  const snapshot = await getJson("/api/mastery/reset", { method: "POST" });
  renderMastery(snapshot);
  selectedMapNodeId = null;
  await Promise.all([loadStats(), loadKnowledgeMap()]);
}

if (!window.__eduforge408LegacyBootstrapped) {
  window.__eduforge408LegacyBootstrapped = true;

  document.querySelector("#profileRoleGrid")?.addEventListener("click", (event) => {
    const button = event.target.closest(".profile-role-card");
    if (!button) return;
    const role = button.dataset.role || "student";
    updateProfileGate(role);

    const preset = ROLE_PRESETS[role] || ROLE_PRESETS.student;
    const profile = {
      ...preset,
      created_at: new Date().toISOString(),
    };
    saveProfile(profile);
    openDashboardWithProfile(profile);
  });

  document.querySelector("#profileRoleGrid")?.addEventListener("pointerover", (event) => {
    const button = event.target.closest(".profile-role-card");
    if (!button) return;
    updateProfileGate(button.dataset.role || "student");
  });

  document.querySelector("#searchBtn")?.addEventListener("click", search);
  document.querySelector("#diagnoseBtn")?.addEventListener("click", diagnose);
  document.querySelector("#remedyBtn")?.addEventListener("click", remedy);
  document.querySelector("#resetMasteryBtn")?.addEventListener("click", resetMastery);
  document.querySelector("#mapSearch")?.addEventListener("input", (event) => {
    mapSearchTerm = event.target.value;
    if (knowledgeMapData) renderKnowledgeMap(knowledgeMapData);
  });

  document.querySelector("#mapOverview")?.addEventListener("click", (event) => {
    const target = event.target.closest("[data-node-id]");
    if (!target) return;
    selectedMapNodeId = target.dataset.nodeId;
    if (knowledgeMapData) renderKnowledgeMap(knowledgeMapData);
  });

  document.querySelector("#knowledgeMapNodes")?.addEventListener("click", (event) => {
    const target = event.target.closest("[data-node-id]");
    if (!target) return;
    selectedMapNodeId = target.dataset.nodeId;
    if (knowledgeMapData) renderKnowledgeMap(knowledgeMapData);
  });

  document.querySelector("#knowledgeMapDetail")?.addEventListener("click", (event) => {
    const target = event.target.closest("[data-node-id]");
    if (!target) return;
    selectedMapNodeId = target.dataset.nodeId;
    if (knowledgeMapData) renderKnowledgeMap(knowledgeMapData);
  });

  document.querySelector("#dashboardQuickDiagnose")?.addEventListener("click", () => {
    document.querySelector("#overview")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  const savedProfile = loadProfile();
  if (savedProfile) {
    currentProfile = savedProfile;
  }

  showProfileGate();
  updateProfileGate(savedProfile?.role || "student");

  const statsRoot = document.querySelector("#stats");
  if (statsRoot) {
    statsRoot.textContent = "";
  }
}
