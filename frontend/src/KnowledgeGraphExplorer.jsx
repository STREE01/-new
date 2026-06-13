import { useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";

const TYPE_LABELS = {
  book: "书籍",
  chapter: "章节",
  knowledge_point: "知识点",
};

const STATUS_LABELS = {
  full_graph: "完整图谱",
  profile_graph: "知识点画像",
  kb_only: "仅书籍 KB",
  missing_kb: "未完成 KB",
};

const CATEGORY_COLORS = {
  book: "#2d5a4a",
  chapter: "#8a6b36",
  knowledge_point: "#b54f35",
};

function normalizeText(text) {
  return String(text || "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "");
}

function statusTone(status) {
  if (status === "full_graph") return "ok";
  if (status === "profile_graph") return "mid";
  if (status === "kb_only") return "warn";
  return "neutral";
}

function shortText(text, size = 96) {
  const value = String(text || "").trim();
  return value.length > size ? `${value.slice(0, size)}...` : value;
}

async function requestJson(path) {
  const response = await fetch(path);
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload?.detail?.message || payload?.message || `Request failed: ${response.status}`);
  }
  return payload;
}

function GraphStatCard({ label, value }) {
  return (
    <div className="kg-stat-card">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function TypeToggle({ type, checked, count, onChange }) {
  return (
    <label className={`kg-type-toggle ${checked ? "is-on" : ""}`}>
      <input checked={checked} type="checkbox" onChange={(event) => onChange(type, event.target.checked)} />
      <span className="kg-type-dot" style={{ "--kg-dot-color": CATEGORY_COLORS[type] || "#6f6a5f" }}></span>
      <span>{TYPE_LABELS[type] || type}</span>
      <strong>{count || 0}</strong>
    </label>
  );
}

function BookCoverageTable({ books = [], onPickBook }) {
  return (
    <div className="kg-book-table" aria-label="书籍知识图谱覆盖状态">
      {books.map((book) => (
        <button className="kg-book-row" key={book.book_id} type="button" onClick={() => onPickBook(book)}>
          <span>
            <strong>{book.title || book.book_id}</strong>
            <em>{book.counts?.chunks || 0} chunks / {book.counts?.page_index || 0} pages</em>
          </span>
          <span className={`kg-status-pill is-${statusTone(book.kg_status)}`}>
            {STATUS_LABELS[book.kg_status] || book.coverage_label}
          </span>
        </button>
      ))}
    </div>
  );
}

export default function KnowledgeGraphExplorer() {
  const chartRef = useRef(null);
  const chartInstanceRef = useRef(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [layoutMode, setLayoutMode] = useState("force");
  const [search, setSearch] = useState("");
  const [activeTypes, setActiveTypes] = useState({
    book: true,
    chapter: true,
    knowledge_point: true,
  });
  const [selectedNode, setSelectedNode] = useState(null);

  useEffect(() => {
    let cancelled = false;
    async function loadGraph() {
      setLoading(true);
      setError("");
      try {
        const payload = await requestJson("/api/knowledge-graph/visualization?limit=900");
        if (!cancelled) {
          setData(payload);
          setSelectedNode(payload.nodes?.[0] || null);
        }
      } catch (err) {
        if (!cancelled) setError(err.message || "知识图谱加载失败。");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    loadGraph();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!chartRef.current || chartInstanceRef.current) return;
    chartInstanceRef.current = echarts.init(chartRef.current, null, { renderer: "canvas" });
    const resize = () => chartInstanceRef.current?.resize();
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("resize", resize);
      chartInstanceRef.current?.dispose();
      chartInstanceRef.current = null;
    };
  }, []);

  const filteredGraph = useMemo(() => {
    const nodes = data?.nodes || [];
    const term = normalizeText(search);
    const visibleNodes = nodes.filter((node) => {
      if (!activeTypes[node.node_type]) return false;
      if (!term) return true;
      return [node.label, node.subject, node.chapter, node.book_id, node.coverage_label]
        .some((value) => normalizeText(value).includes(term));
    });
    const visibleIds = new Set(visibleNodes.map((node) => node.id));
    const visibleEdges = (data?.edges || []).filter((edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target));
    return { nodes: visibleNodes, edges: visibleEdges };
  }, [activeTypes, data, search]);

  const selectedEdges = useMemo(() => {
    if (!selectedNode) return [];
    return filteredGraph.edges
      .filter((edge) => edge.source === selectedNode.id || edge.target === selectedNode.id)
      .slice(0, 8);
  }, [filteredGraph.edges, selectedNode]);

  useEffect(() => {
    const chart = chartInstanceRef.current;
    if (!chart || !data) return;

    const categories = (data.categories || []).map((category) => ({
      name: category.name,
      itemStyle: { color: CATEGORY_COLORS[category.name] || "#6f6a5f" },
    }));
    const categoryIndexByName = new Map(categories.map((category, index) => [category.name, index]));
    const nodes = filteredGraph.nodes.map((node) => {
      const degree = Number(node.degree || 0);
      const baseSize = node.node_type === "book" ? 38 : node.node_type === "chapter" ? 28 : 18;
      return {
        id: node.id,
        name: node.label || node.name,
        value: node.value || degree || 1,
        category: categoryIndexByName.get(node.node_type) ?? 0,
        symbolSize: Math.min(58, baseSize + Math.sqrt(Math.max(degree, 1)) * 3),
        draggable: true,
        itemStyle: {
          color: CATEGORY_COLORS[node.node_type] || "#6f6a5f",
          borderColor: selectedNode?.id === node.id ? "#1f1d19" : "rgba(255,255,255,0.88)",
          borderWidth: selectedNode?.id === node.id ? 3 : 1,
        },
        label: {
          show: node.node_type !== "knowledge_point" || degree >= 4 || selectedNode?.id === node.id,
          formatter: "{b}",
        },
        raw: node,
      };
    });
    const edges = filteredGraph.edges.map((edge) => ({
      source: edge.source,
      target: edge.target,
      value: edge.value || 1,
      name: edge.label || edge.edge_type,
      lineStyle: {
        color: edge.edge_type === "point_confusable_with" ? "#c36a3d" : edge.edge_type === "point_requires_point" ? "#2d5a4a" : "#8a8171",
        width: edge.edge_type === "book_has_chapter_evidence" ? 1 : 1.6,
        opacity: edge.edge_type === "chapter_has_point" ? 0.36 : 0.58,
        curveness: edge.edge_type === "point_confusable_with" ? 0.18 : 0.04,
        type: edge.edge_type === "point_confusable_with" ? "dashed" : "solid",
      },
      label: { show: false },
      raw: edge,
    }));

    chart.setOption(
      {
        backgroundColor: "transparent",
        tooltip: {
          trigger: "item",
          confine: true,
          formatter(params) {
            if (params.dataType === "edge") {
              return `${params.data.name || "关系"}<br/>${params.data.source} -> ${params.data.target}`;
            }
            const node = params.data.raw || {};
            const label = TYPE_LABELS[node.node_type] || node.node_type;
            const status = node.coverage_label ? `<br/>${node.coverage_label}` : "";
            const chapter = node.chapter ? `<br/>${node.chapter}` : "";
            return `${label}<br/><strong>${node.label || node.name}</strong>${chapter}${status}`;
          },
        },
        legend: {
          top: 8,
          left: 8,
          data: categories.map((category) => category.name),
          formatter: (name) => TYPE_LABELS[name] || name,
          textStyle: { color: "#4f4a42" },
        },
        series: [
          {
            type: "graph",
            layout: layoutMode,
            categories,
            data: nodes,
            links: edges,
            roam: true,
            focusNodeAdjacency: true,
            edgeSymbol: ["none", "arrow"],
            edgeSymbolSize: 7,
            force: {
              repulsion: 210,
              gravity: 0.08,
              edgeLength: [48, 148],
              friction: 0.42,
              layoutAnimation: true,
            },
            circular: { rotateLabel: true },
            lineStyle: { cap: "round" },
            emphasis: {
              focus: "adjacency",
              lineStyle: { width: 3 },
            },
            label: {
              color: "#2b2924",
              fontSize: 11,
              width: 92,
              overflow: "truncate",
            },
          },
        ],
      },
      true,
    );
    chart.off("click");
    chart.on("click", (params) => {
      if (params.dataType === "node") {
        setSelectedNode(params.data.raw);
      }
    });
  }, [data, filteredGraph, layoutMode, selectedNode]);

  useEffect(() => {
    if (!filteredGraph.nodes.length) {
      setSelectedNode(null);
      return;
    }
    if (selectedNode && filteredGraph.nodes.some((node) => node.id === selectedNode.id)) return;
    setSelectedNode(filteredGraph.nodes[0]);
  }, [filteredGraph.nodes, selectedNode]);

  const toggleType = (type, checked) => {
    setActiveTypes((prev) => ({ ...prev, [type]: checked }));
  };

  const handlePickBook = (book) => {
    setSearch(book.title || book.book_id);
    setActiveTypes({ book: true, chapter: true, knowledge_point: true });
    const node = (data?.nodes || []).find((item) => item.id === `book::${book.book_id}`);
    if (node) setSelectedNode(node);
  };

  const summary = data?.summary || {};
  const coverage = data?.coverage || {};
  const books = coverage.books || [];
  const nodeCounts = summary.node_type_counts || {};

  return (
    <section className="app-panel kg-explorer-panel" id="knowledge-graph-explorer">
      <div className="app-panel-head kg-explorer-head">
        <div>
          <p className="app-section-label">Knowledge Graph</p>
          <h2>全书籍知识图谱可视化</h2>
          <p className="summary">
            {summary.all_books_have_kb
              ? "所有书籍 KB 已完成；完整知识图谱仍按覆盖状态分层展示。"
              : "仍有书籍 KB 尚未完整，需要先补齐检索与页级索引。"}
          </p>
        </div>
        <div className="kg-layout-switch" role="group" aria-label="图谱布局">
          <button className={`kg-layout-button ${layoutMode === "force" ? "is-active" : ""}`} type="button" onClick={() => setLayoutMode("force")}>
            力导向
          </button>
          <button className={`kg-layout-button ${layoutMode === "circular" ? "is-active" : ""}`} type="button" onClick={() => setLayoutMode("circular")}>
            环形
          </button>
        </div>
      </div>

      <div className="kg-status-banner">
        <GraphStatCard label="书籍总数" value={coverage.summary?.book_count || 0} />
        <GraphStatCard label="KB 已完成" value={coverage.summary?.kb_ready_count || 0} />
        <GraphStatCard label="完整图谱书籍" value={coverage.summary?.full_graph_book_count || 0} />
        <GraphStatCard label="画像待汇入" value={coverage.summary?.profile_graph_book_count || 0} />
        <GraphStatCard label="仅 KB" value={coverage.summary?.kb_only_book_count || 0} />
      </div>

      <div className="kg-toolbar">
        <label className="kg-search-field">
          <span>节点搜索</span>
          <input
            type="search"
            placeholder="搜索书名 / 章节 / 知识点"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        <div className="kg-type-filter" aria-label="节点类型过滤">
          {Object.keys(activeTypes).map((type) => (
            <TypeToggle
              checked={Boolean(activeTypes[type])}
              count={nodeCounts[type]}
              key={type}
              type={type}
              onChange={toggleType}
            />
          ))}
        </div>
      </div>

      {error ? <div className="kg-error">{error}</div> : null}
      <div className="kg-workspace">
        <div className="kg-chart-shell">
          {loading ? <div className="kg-loading">正在加载知识图谱...</div> : null}
          <div className="kg-chart" ref={chartRef} aria-label="ECharts 力导向知识图谱"></div>
          <div className="kg-chart-footer">
            <span>当前展示 {filteredGraph.nodes.length} 个节点 / {filteredGraph.edges.length} 条关系</span>
            <span>{summary.all_books_have_full_graph ? "所有书籍均已进入完整图谱" : "还有书籍尚未进入完整图谱"}</span>
          </div>
        </div>

        <aside className="kg-side-panel">
          <div className="kg-node-detail">
            <div className="mini-title">当前节点</div>
            {selectedNode ? (
              <>
                <h3>{selectedNode.label || selectedNode.name}</h3>
                <div className="badge-row">
                  <span className="badge badge-neutral">{TYPE_LABELS[selectedNode.node_type] || selectedNode.node_type}</span>
                  {selectedNode.coverage_label ? (
                    <span className={`badge badge-${statusTone(selectedNode.kg_status)}`}>{selectedNode.coverage_label}</span>
                  ) : null}
                </div>
                <p className="summary">
                  {selectedNode.diagnostic_summary ||
                    selectedNode.chapter ||
                    selectedNode.coverage_label ||
                    "点击图上的节点可以查看它的邻接关系和覆盖状态。"}
                </p>
                <div className="kg-node-metrics">
                  <GraphStatCard label="度数" value={selectedNode.degree || 0} />
                  <GraphStatCard label="证据页" value={selectedNode.evidence_page_count || 0} />
                </div>
                <div className="kg-edge-list">
                  <div className="mini-title">邻接关系</div>
                  {selectedEdges.length ? (
                    selectedEdges.map((edge, index) => (
                      <div className="kg-edge-item" key={`${edge.source}-${edge.target}-${edge.edge_type}-${index}`}>
                        <span>{edge.label || edge.edge_type}</span>
                        <em>{shortText(edge.source === selectedNode.id ? edge.target : edge.source, 54)}</em>
                      </div>
                    ))
                  ) : (
                    <div className="map-detail-empty">当前过滤条件下没有邻接关系。</div>
                  )}
                </div>
              </>
            ) : (
              <p className="summary">暂无可选节点。</p>
            )}
          </div>

          <div className="kg-book-coverage">
            <div className="mini-title">书籍覆盖状态</div>
            <BookCoverageTable books={books} onPickBook={handlePickBook} />
          </div>
        </aside>
      </div>
    </section>
  );
}
