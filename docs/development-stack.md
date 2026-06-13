# EduForge408 技术栈对齐说明

## 1. 对齐基准

截至 2026-06-10，EduForge408 采用的“技术栈1”基准来自：

- `PageIndexTutor/docs/开发变更记录.md`

已确认条目为：

`React + Vite + FastAPI + PostgreSQL/pgvector + Redis + MinIO + LangGraph（或轻量自编排）`

## 2. 当前已对齐部分

### 前端

- 已从静态页面升级为 `React + Vite`
- 当前工程入口位于：
  - `frontend/package.json`
  - `frontend/vite.config.js`
  - `frontend/src/main.jsx`
  - `frontend/src/App.jsx`

当前真实结论：

- 前端已经不是“只有 HTML”
- 核心工作台已经由 `frontend/src/App.jsx` 直接驱动
- `frontend/src/main.jsx` 只负责挂载 React 应用和引入样式，不再运行时桥接 `web/app.js`
- `web/` 目录仍保留为静态回退、登录页和历史资源，不再是主工作台运行时

### 后端

- 已迁移到 `FastAPI`
- 当前主入口：
  - `server/app.py`
- 当前启动方式：
  - `python -m server.app`
  - 或 `.\start.ps1`

### 编排层

- 当前使用轻量自编排
- 已具备：
  - `RetrieverAgent`
  - `DiagnosisAgent`
  - `PlannerAgent`
  - `EvaluatorAgent`
  - `orchestrate_learning_cycle`

这一点与开发文档中“LangGraph（或轻量自编排）”是对齐的。

### 检索、图谱、掌握度

- 已完成 `jieba + BM25` 稀疏检索基线
- 已完成图谱拓扑排序、最短补救路径、PageRank、社区标签
- 已完成时间衰减 + BKT 风格掌握度更新
- 已提供 hybrid / rerank 入口，但本地模型未就绪时会诚实降级

## 3. 当前新增的 stack-1 脚手架

这一轮补齐了最小可运行的 stack-1 工程骨架：

- `requirements.txt`
- `.env.stack1.example`
- `docker-compose.stack1.yml`
- `server/runtime_config.py`
- `GET /api/runtime-profile`

它们的作用不是宣称“已经全部接完”，而是把后续需要接入的基础设施统一收口到同一套配置和运行时状态描述上。

## 4. 当前仍未完整接入部分

以下能力还没有真正进入 EduForge408 的在线主链路：

- `PostgreSQL / pgvector`
- `Redis`
- `MinIO`
- 登录页、静态回退和历史资源的后续 React 化整理
- 真正的 `LangGraph` 状态机编排

当前状态更准确地说是：

- 主骨架已对齐
- 基础设施已脚手架
- 持久化与生产级链路尚未接线

## 5. 性能优先的运行原则

当前版本优先保证本地响应速度和演示稳定性：

1. 先把前后端主框架切换到文档目标栈
2. 先把启动速度和接口响应做快
3. 再补数据库、缓存、对象存储等基础设施

当前已确认收益：

- `BookKnowledgeBase` 冷启动从大约 `61s` 压到约 `9~10s`
- 默认诊断路径不会因为超图构建或远程 LLM 主线拖慢启动
- 默认诊断模式保持 `profile_structured_fallback`

## 6. LLM 主线真实行为

当前 LLM 主线是显式开关模式。

只有设置：

```powershell
$env:EDUFORGE_ENABLE_LLM_MAINLINE = "true"
```

并且 LLM runtime 本身已正确配置时，系统才会进入更重的超图 + LLM 诊断主线。

否则默认保持：

- 快速结构化 fallback
- `diagnosis_ready = true`
- `effective_mode = profile_structured_fallback`

## 7. 运行建议

### 后端

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408
pip install -r requirements.txt
.\start.ps1
```

### 前端开发

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408\frontend
npm install
npm run dev
```

### 基础设施脚手架

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408
docker compose -f docker-compose.stack1.yml up -d
```

## 8. 最准确的结论

### 是否已经按开发文档的技术栈做了？

答案是：**已经完成主骨架对齐，并补齐了 stack-1 的基础设施脚手架，但还没有完成全部持久化接入。**

### 前端现在是不是还只是 HTML？

答案是：**不是。**

更准确地说：

- 前端已经升级为 `React + Vite`
- 主工作台已经由 React 直接渲染，不再桥接复用 `web/app.js`
- `web/` 目前只作为静态回退、登录页和历史资源保留
