# EduForge408 Stack-1 交付说明

## 1. 本轮交付目标

这轮工作的目标不是把 `PostgreSQL / pgvector / Redis / MinIO / LangGraph` 一次性全部接完，而是先完成下面三件事：

1. 把主框架对齐到 `React + Vite + FastAPI`
2. 把默认在线链路固定为“性能优先”
3. 把 stack-1 后续接入所需的工程骨架补齐

## 2. 当前交付内容

### 代码层

- `server/runtime_config.py`
  - 统一描述当前运行时对 stack-1 的对齐状态
- `server/app.py`
  - 新增 `GET /api/runtime-profile`
  - `GET /api/stats` 中附带 `runtime_profile`
- `server/kb.py`
  - LLM 主线改回显式开关模式
  - 默认保持快速 fallback

### 工程脚手架

- `requirements.txt`
- `.env.stack1.example`
- `docker-compose.stack1.yml`

### 文档层

- `README.md`
- `docs/development-stack.md`
- `docs/stack1-delivery.md`

## 3. 默认运行逻辑

当前默认逻辑是：

- 启动时不强制构建重型超图主线
- 诊断时不强制走远程 LLM 主线
- 优先返回 `profile_structured_fallback`

这样做的原因很简单：当前比赛原型最需要的是稳定、快、口径真实，而不是为了“看起来高级”把慢链路硬塞进默认路径。

## 4. 如何查看当前真实状态

启动后访问：

- [http://127.0.0.1:8866/api/runtime-profile](http://127.0.0.1:8866/api/runtime-profile)

可以直接看到：

- 当前目标栈
- 已实现部分
- 已脚手架部分
- 尚未接入部分
- 前端是否仍依赖旧 `web/app.js` 作为主工作台运行时
- LLM 主线是否已显式开启

## 5. 后续接入建议顺序

建议按下面顺序继续推进：

1. `pgvector`
   - 先接文档块和知识点画像的持久化索引
2. `Redis`
   - 先接搜索缓存、诊断缓存、短期会话态
3. `MinIO`
   - 再接教材页图、导出报告、证据快照
4. `web/` 历史资源整理
   - 主工作台已由 React 接管，后续整理登录页、静态回退和历史资源
5. `LangGraph`
   - 在轻量自编排接口稳定后再升级

## 6. 交付口径

本轮之后，对外最准确的话术应当是：

- 前端已经不是纯 HTML 了，而是 `React + Vite`
- 主工作台已经不再桥接 `web/app.js`，由 React 直接渲染
- 后端已经迁到 `FastAPI`
- stack-1 的基础设施入口已经补齐
- 但 `pgvector / Redis / MinIO / LangGraph` 还处在“脚手架已建、主链路未完全接入”的阶段
