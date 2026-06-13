# EduForge408

EduForge408 是一个面向 408 备考场景的个性化学习智能体原型。当前主链路是：

```text
教材检索 -> 学情诊断 -> 薄弱点补救路径 -> 诊断质量评估 -> 下一题推荐
```

## 当前真实技术栈

截至 2026-06-10，项目与开发文档中“技术栈1”的对齐情况如下：

- 前端：`React + Vite`
- 后端：`FastAPI`
- 编排：轻量自编排
- 检索与诊断：`jieba + BM25`、图谱分析、BKT 风格掌握度更新
- 运行基础：本地文件 + 进程内内存索引

这意味着：

- 前端已经不是纯 HTML 了
- 核心工作台已经由 `frontend/src/App.jsx` 直接驱动，不再运行时桥接旧的 `web/app.js`
- `web/` 目录仍保留为静态回退、登录页和历史资源，不再是主工作台运行时
- `PostgreSQL / pgvector`、`Redis`、`MinIO`、完整 `LangGraph` 目前还没有真正接入在线主链路

更详细的对齐说明见：

- [development-stack.md](/D:/xiangmu/2026/中国软件杯/EduForge408/docs/development-stack.md)
- [stack1-delivery.md](/D:/xiangmu/2026/中国软件杯/EduForge408/docs/stack1-delivery.md)

## 技术栈1目标

项目对齐的目标栈来自 `PageIndexTutor/docs/开发变更记录.md` 中已确认的主技术栈：

`React + Vite + FastAPI + PostgreSQL/pgvector + Redis + MinIO + LangGraph（或轻量自编排）`

## 当前完成度

### 已实现

- `React + Vite` 前端工程已建立
- 核心 React 工作台已接管主运行界面
- `FastAPI` 后端入口已建立
- `jieba + BM25` 稀疏检索基线已落地
- 图谱拓扑排序、最短补救路径、PageRank、社区标签已落地
- 时间衰减 + BKT 风格掌握度更新已落地
- `RetrieverAgent / DiagnosisAgent / PlannerAgent / EvaluatorAgent` 轻量编排已落地
- 默认诊断路径已切回性能优先的 `profile_structured_fallback`

### 已脚手架但未接入主链路

- `requirements.txt`
- `.env.stack1.example`
- `docker-compose.stack1.yml`
- `server/runtime_config.py`
- `GET /api/runtime-profile`

### 仍未完成

- `pgvector` 持久化向量检索
- `Redis` 生产缓存和会话态
- `MinIO` 真实对象存储链路
- 登录页、静态回退和历史资源的后续 React 化整理
- 真正的 `LangGraph` 状态机编排

## 性能优先说明

当前默认运行模式是“快响应优先”：

- 不默认构建重型超图主线
- 不默认强制走远程 LLM 诊断主线
- 只有显式设置 `EDUFORGE_ENABLE_LLM_MAINLINE=true` 时，才允许进入更重的超图 + LLM 主线

这保证了当前版本更适合比赛演示和本地开发联调。

## 安装与运行

### 1. Python 依赖

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408
pip install -r requirements.txt
```

### 2. 前端依赖

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408\frontend
npm install
```

### 3. 可选：启动 stack-1 基础设施脚手架

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408
docker compose -f docker-compose.stack1.yml up -d
```

### 4. 启动后端

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408
.\start.ps1
```

默认地址：

- [http://127.0.0.1:8866](http://127.0.0.1:8866)

### 5. 前端开发模式

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408\frontend
npm run dev
```

### 6. 前端生产构建

```powershell
cd D:\xiangmu\2026\中国软件杯\EduForge408\frontend
npm run build
```

构建后 `FastAPI` 会优先服务 `frontend/dist`；若没有构建产物，则回退到旧 `web/` 页面。

## 关键接口

- `GET /api/stats`
- `GET /api/runtime-profile`
- `GET /api/search`
- `POST /api/diagnose`
- `GET /api/mastery`
- `POST /api/mastery/reset`
- `GET /api/knowledge-map`
- `GET /api/remedy`
- `GET /api/question-pool`
- `GET /api/recommend-questions`
- `GET /api/agent-workflow`
- `GET /api/hypergraph/stats`
- `GET /api/hypergraph/search`
- `GET /api/hypergraph/subgraph`

## 一句话结论

如果问题是：

“现在是不是已经按开发文档的技术栈做了，前端不是 HTML 了吧？”

当前最准确的回答是：

- 前端已经不是纯 HTML 了，已经迁到 `React + Vite`
- 主工作台已经不再桥接 `web/app.js`，由 React 直接渲染
- 后端已经迁到 `FastAPI`
- 但整个技术栈1还只完成了主骨架和基础脚手架，对象存储、缓存、向量库和完整状态机编排还没完全接完
## Repository Notes

- This repository excludes runtime data, caches, and build artifacts by default.
- The `data/` directory is treated as local runtime output and is not included in the initial public upload.
- Rebuild frontend assets locally with `npm install` and `npm run build` inside `frontend/`.
