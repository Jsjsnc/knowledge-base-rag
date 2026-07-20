# Knowledge Base RAG

Knowledge Base RAG 是一个面向企业文档的智能知识库与问答系统。项目将实现多格式文档摄取、混合检索、Rerank、带原文引用的回答、无答案拒答、多轮会话、权限管理和可量化评测。

> 当前状态：M1 基础RAG检索阶段。知识库CRUD、版本化文档摄取、来源感知分块、
> Embedding、pgvector HNSW索引和向量检索已完成，下一步进入上下文组装与回答生成。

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
- `GET /api/v1/health/ready`：PostgreSQL和Redis就绪检查
- `POST /api/v1/knowledge-bases`：创建知识库
- `GET /api/v1/knowledge-bases`：查询知识库列表
- `GET /api/v1/knowledge-bases/{id}`：查询知识库详情
- `PATCH /api/v1/knowledge-bases/{id}`：更新知识库
- `DELETE /api/v1/knowledge-bases/{id}`：删除知识库
- `POST /api/v1/knowledge-bases/{id}/documents`：上传并解析文档
- `GET /api/v1/knowledge-bases/{id}/documents`：查询知识库文档列表
- `GET /api/v1/documents/{id}`：查询文档及版本信息
- `GET /api/v1/document-versions/{id}/content`：查看解析文本
- `GET /api/v1/ingestion-jobs/{id}`：查询摄取任务状态
- `POST /api/v1/knowledge-bases/{id}/search`：执行基础向量检索
- `GET /docs`：Swagger UI
- `GET /redoc`：ReDoc

## 本地开发

### 1. 准备环境变量

复制环境变量模板，并修改其中的本地开发密码：

```powershell
Copy-Item .env.example .env
```

`.env`包含本地密码和后续使用的模型密钥，已通过`.gitignore`排除，不能提交到仓库。

### 2. 启动基础设施

确保Docker Desktop已经启动，然后运行：

```powershell
docker compose up -d postgres redis
docker compose ps
```

当前本地端口：

- PostgreSQL：`localhost:5432`
- Redis：`localhost:6380`（避免与本机其他项目的Redis冲突）

停止基础设施：

```powershell
docker compose down
```

`docker compose down`不会删除命名数据卷。不要随意添加`-v`，否则会同时删除本地数据库和Redis数据。

### 3. 启动后端

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m alembic -c alembic.ini upgrade head
python -m pytest
python -m ruff check .
python -m mypy app
python -m uvicorn app.main:app --reload
```

启动后可访问：

- 健康检查：<http://127.0.0.1:8000/api/v1/health>
- Swagger UI：<http://127.0.0.1:8000/docs>
- ReDoc：<http://127.0.0.1:8000/redoc>

### 4. 运行真实数据库集成测试

默认测试不会依赖正在运行的PostgreSQL。需要验证完整知识库CRUD链路时运行：

```powershell
$env:RUN_INTEGRATION_TESTS="1"
python -m pytest -m integration
Remove-Item Env:RUN_INTEGRATION_TESTS
```

集成测试会创建一条名称随机的知识库记录，并在结束时自动删除。

## 数据库迁移

```powershell
cd backend
python -m alembic -c alembic.ini current
python -m alembic -c alembic.ini upgrade head
```

初始迁移会自动执行`CREATE EXTENSION IF NOT EXISTS vector`，无需手动启用pgvector。
当前数据库设计见[数据库设计](docs/database-design.md)。

## 文档摄取

当前支持：

- PDF：使用PyMuPDF提取每页文本，暂不支持扫描件OCR。
- DOCX：使用python-docx提取段落和表格。
- Markdown：支持UTF-8及UTF-8 BOM编码的`.md`和`.markdown`文件。

上传限制和安全策略：

- 默认最大文件大小为20 MB，可通过`MAX_UPLOAD_SIZE_MB`调整。
- PDF和DOCX会检查文件签名及内部结构，不能只伪造扩展名。
- 原始文件名只用于展示，磁盘路径由知识库ID、文档ID和版本号生成。
- 每次上传保存SHA-256，不覆盖原始文件。
- 解析失败时保留原始文件、任务状态、错误代码和错误信息。

详细流程见[文档摄取设计](docs/document-ingestion.md)。

可直接用于上传测试的合成资料见
[差旅与费用报销制度示例](data/samples/synthetic-expense-policy.md)。

## 分块、Embedding与向量检索

上传文档成功后，系统会自动执行：

```text
解析文本
→ 保存页码、标题路径和字符范围
→ 按自然边界分块并添加重叠
→ 批量生成1024维Embedding
→ 写入pgvector
→ 使用HNSW余弦索引检索
```

默认参数：

- 分块长度：800字符
- 分块重叠：120字符
- 向量维度：1024
- 默认返回：Top 5

本地开发默认使用`local_hash` Provider。它是可重复的词法特征哈希，只用于跑通离线工程流程和自动化测试，不具备真实语义理解能力，禁止用于项目评测或简历指标。

接入支持1024维输出的OpenAI兼容Embedding服务时，在本地`.env`配置：

```dotenv
EMBEDDING_PROVIDER=openai_compatible
EMBEDDING_BASE_URL=https://your-provider.example/v1
EMBEDDING_API_KEY=your-local-secret
EMBEDDING_MODEL=your-embedding-model
EMBEDDING_DIMENSION=1024
```

切换Embedding模型后必须重新摄取或重建知识库索引，不能混用旧向量。实现细节见
[向量索引与检索设计](docs/rag-indexing.md)。

## 开发记录

阶段进展和实际测试结果见 [开发记录](docs/development-log.md)。
