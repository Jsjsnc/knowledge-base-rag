# 开发记录

## 2026-07-17：M0.1 项目启动

### 已完成

- 明确项目只包含 Knowledge Base RAG，不包含 FinAgent 代码。
- 确认 Python 3.11.9、Node.js、npm、Git、Docker 和 Docker Compose 已安装。
- 初始化 Git 仓库，默认分支为 `main`。
- 创建环境变量示例、忽略规则和后端最小工程骨架。

### 实际检查结果

- Python：3.11.9
- Node.js：24.13.0
- npm：11.6.2
- Git：2.47.1.windows.2
- Docker CLI：29.5.3
- Docker Compose：5.1.4

### 当前问题

- Docker Engine 尚未启动。
- Docker CLI 读取用户目录配置时出现权限警告，待启动容器前继续检查。
- Python依赖尚未安装。

### 下一步

- 创建虚拟环境并安装后端开发依赖。
- 运行健康检查接口的自动化测试。
- 启动本地 FastAPI 服务进行冒烟验证。

## 2026-07-19：M0.2 后端骨架与基础设施验证

### 已完成

- 创建Python 3.11虚拟环境并安装FastAPI及开发依赖。
- 实现`GET /api/v1/health`健康检查接口。
- 使用Swagger UI完成接口调用验证。
- 运行pytest、Ruff和mypy质量检查。
- 使用Docker Compose启动PostgreSQL 16、pgvector和Redis 7.4。
- 为PostgreSQL和Redis配置命名数据卷及健康检查。
- 验证Redis命令执行和PostgreSQL向量扩展。

### 实际测试结果

- 健康检查接口：HTTP 200，响应内容符合预期。
- pytest：`1 passed, 1 warning in 0.36s`。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 8 source files`。
- PostgreSQL容器健康检查：通过。
- Redis容器健康检查：通过。
- Redis命令测试：`PONG`。
- pgvector版本：`0.8.5`。
- PostgreSQL本地端口：`5432`。
- Redis本地端口：`6380`。

### 遇到的问题及处理

- 首次安装依赖时，`pyproject.toml`引用了包目录外的README，导致editable安装失败；
  改为内嵌包说明后安装成功。
- FastAPI测试产生一条Starlette测试客户端弃用警告；当前不影响测试，后续确认兼容迁移方案。
- Windows端口`6379`已被FinAgent的Redis占用；Knowledge Base RAG改用主机端口`6380`，
  容器内部仍使用标准端口`6379`，两个项目不共享数据。
- 当前pgvector通过手动SQL启用；后续将由Alembic迁移执行
  `CREATE EXTENSION IF NOT EXISTS vector`，保证新环境可重复部署。

### 下一步

- 修正`.env.example`中的本机与容器连接地址。
- 为FastAPI添加SQLAlchemy、asyncpg、Alembic和Redis客户端。
- 实现数据库及Redis连接管理。
- 将健康检查扩展为应用、数据库和Redis三项检查。

## 2026-07-20：M0.3 数据库迁移与知识库管理API

### 本板块目标

- 建立可重复执行的PostgreSQL数据库迁移流程。
- 创建第一张业务表`knowledge_bases`。
- 实现知识库CRUD API并通过真实数据库验证。

### 已完成

- 使用SQLAlchemy 2异步引擎和`async_sessionmaker`管理请求会话。
- 使用FastAPI lifespan统一创建和关闭PostgreSQL连接池及Redis客户端。
- 增加应用Liveness及PostgreSQL、Redis Readiness检查。
- 配置异步Alembic环境和初始迁移。
- 通过迁移自动启用pgvector并创建`knowledge_bases`表和唯一名称索引。
- 实现知识库创建、列表、详情、修改和删除接口。
- 使用Pydantic校验名称、描述、Embedding模型和向量维度。
- 增加SQLite服务层测试和PostgreSQL API集成测试。

### 实际测试结果

- 默认pytest：`4 passed, 1 skipped, 1 warning in 0.76s`。
- PostgreSQL集成测试：`1 passed, 4 deselected, 1 warning in 0.76s`。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 19 source files`。
- Alembic当前版本：`20260720_0001 (head)`。
- Alembic模型差异检查：`No new upgrade operations detected.`。
- Alembic回退及恢复：`downgrade base`和`upgrade head`均通过。

### 关键设计

- Liveness只判断应用是否存活；Readiness会检查PostgreSQL和Redis，依赖异常时返回HTTP 503。
- 一个应用生命周期只创建一个数据库连接池，请求之间复用连接池，每个请求使用独立会话。
- pgvector扩展由迁移自动启用，避免新环境依赖手动SQL操作。
- 默认测试使用SQLite提高执行速度；带`integration`标记的测试验证真实PostgreSQL链路。
- 知识库名称当前设置为全局唯一，加入用户和组织权限后将调整为作用域唯一约束。

### 已知问题

- FastAPI TestClient仍产生Starlette关于`httpx`迁移的第三方弃用警告，不影响当前功能。
- 当前仅有知识库实体，尚未实现文档、文档版本和文档分块。

### 下一步

- 设计并迁移`documents`、`document_versions`和`ingestion_jobs`表。
- 实现文件上传、安全校验和本地版本化存储。
- 完成PDF、Word和Markdown文本解析。
- 实现清洗、分块和文档摄取状态追踪。

## 2026-07-20：M1.1 文档摄取基础闭环

### 本板块目标

- 完成知识库文档上传、版本化存储、文本解析和任务状态追踪。
- 支持PDF、DOCX和Markdown，为分块和向量索引提供可靠输入。

### 已完成

- 新增`documents`、`document_versions`和`ingestion_jobs`表及第二个Alembic迁移。
- 实现20 MB默认上传限制和分块流式写盘。
- 使用生成路径隔离原始文件名，防止路径穿越和同名覆盖。
- 上传过程中计算SHA-256并保存文件大小、媒体类型和扩展名。
- 校验PDF文件签名和DOCX ZIP内部关键文件。
- 使用PyMuPDF、python-docx和UTF-8解析器提取PDF、DOCX及Markdown文本。
- 解析在工作线程中执行，避免阻塞FastAPI事件循环。
- 实现文档列表、详情、解析内容预览和摄取任务查询API。
- 解析失败时保留原始文件、结构化错误代码和执行状态。

### 实际测试结果

- 完整测试（包含真实PostgreSQL集成测试）：`13 passed, 1 warning in 1.19s`。
- 文档解析与存储单元测试覆盖Markdown、PDF、DOCX、路径穿越、超限文件、
  不支持格式和伪造PDF。
- PostgreSQL集成测试：知识库创建、Markdown上传、落盘、解析、任务查询、
  内容预览及测试数据清理全部通过。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 27 source files`。
- Alembic当前版本：`20260720_0002 (head)`。
- 第二个迁移回退与恢复：通过。
- Alembic模型差异：`No new upgrade operations detected.`。

### 关键设计

- `documents`表示逻辑文档，`document_versions`保存不可变文件版本，避免覆盖历史原件。
- 原文件路径只由UUID和版本号生成，用户文件名不参与磁盘路径计算。
- 普通详情接口不返回大段解析文本，内容通过独立预览接口按需获取。
- 当前同步处理沿用显式任务状态，后续迁移Celery时无需修改数据状态模型。

### 已知问题

- 当前上传请求需要等待解析完成，尚未接入Celery异步任务。
- 删除知识库时数据库记录会级联删除，但磁盘文件清理尚未实现。
- 扫描PDF、旧版`.doc`、Excel和网页暂不支持。
- TestClient仍有一条第三方弃用警告。

### 下一步

- 实现文本清洗和可配置的递归分块策略。
- 创建`document_chunks`表并保存页码、标题路径及字符位置。
- 接入统一Embedding Provider接口。
- 将分块向量写入pgvector并实现基础向量检索。

## 2026-07-20：M1.2 分块、Embedding与基础向量检索

### 本板块目标

- 将解析文本转换为来源可追踪的向量分块。
- 建立可替换Embedding接口并实现真实pgvector Top K检索。

### 已完成

- 解析器新增PDF页码、Markdown/DOCX标题路径和稳定字符范围映射。
- 实现边界感知分块器，支持可配置分块长度和重叠。
- 新增`document_chunks`表、1024维vector列和HNSW余弦索引。
- 实现本地Hash Embedding Provider用于离线开发和测试。
- 实现OpenAI兼容Embedding Provider，支持批量请求、Bearer鉴权、超时、结果排序和维度校验。
- 文档上传成功后自动完成分块、Embedding和pgvector写入。
- 知识库记录当前Embedding模型和维度，阻止使用不同模型直接查询旧索引。
- 新增知识库向量检索API，返回分数、分块正文、文档版本、页码、标题路径和字符范围。

### 实际测试结果

- 完整测试（含真实PostgreSQL向量检索）：`17 passed, 1 warning in 1.30s`。
- 默认单元测试：`14 passed, 2 skipped, 1 warning`。
- PostgreSQL集成测试：文档上传、自动分块、1024维向量写入、查询向量生成、
  pgvector检索及来源命中全部通过。
- OpenAI兼容Provider使用HTTP Mock完成接口契约测试，不消耗外部模型额度。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 35 source files`。
- Alembic当前版本：`20260720_0003 (head)`。
- 第三个迁移回退及恢复：通过。
- Alembic模型差异：`No new upgrade operations detected.`。

### 关键设计

- 数据库固定1024维以获得简单、可索引且可复现的向量模式；模型可替换但维度必须一致。
- 分块直接保存原始字符偏移，引用位置不依赖模糊文本匹配。
- HNSW使用`vector_cosine_ops`，查询分数为`1 - cosine_distance`。
- 本地Hash Provider明确只作为工程测试替身，不能产生项目评测或简历指标。

### 已知问题

- 尚未使用真实语义Embedding模型测量召回效果。
- 只有向量检索，尚未实现关键词检索、混合检索和Rerank。
- 分块长度以字符计算，Token数量暂时只是估算值。
- Embedding仍在上传请求中同步执行。

### 下一步

- 配置真实1024维Embedding服务并重建示例知识库。
- 实现查询改写接口和基础上下文组装。
- 接入统一LLM Provider，生成带来源引用的回答。
- 增加相似度阈值和无答案拒答策略。
