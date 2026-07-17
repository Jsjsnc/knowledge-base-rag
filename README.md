# Knowledge Base RAG

Knowledge Base RAG 是一个面向企业文档的智能知识库与问答系统。项目将实现多格式文档摄取、混合检索、Rerank、带原文引用的回答、无答案拒答、多轮会话、权限管理和可量化评测。

> 当前状态：M0 工程初始化阶段，尚未实现 RAG 业务功能。

## 项目目标

- 构建完整、可解释的 RAG 工程流程，而不是简单封装模型 API。
- 使用公开或合成数据完成可复现评测，所有展示指标来自实际测试。
- 支持本地开发、Docker Compose 部署和 Linux 环境运行。
- 通过统一接口接入可替换的 LLM、Embedding 和 Rerank 服务。

## 计划技术栈

- 后端：Python 3.11、FastAPI、SQLAlchemy 2、Alembic
- 前端：Vue 3、TypeScript、Vite
- 数据：PostgreSQL、pgvector、Redis
- 异步任务：Celery
- 测试：pytest、Vitest
- 部署：Docker Compose、Nginx

## 当前可用接口

后端依赖安装完成后，可访问：

- `GET /api/v1/health`：应用健康检查
- `GET /docs`：Swagger UI
- `GET /redoc`：ReDoc

## 本地开发

当前阶段仅包含后端最小骨架。完整启动方式将在 M0 完成后补充。

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
pytest
uvicorn app.main:app --reload
```

## 开发记录

阶段进展和实际测试结果见 [开发记录](docs/development-log.md)。

