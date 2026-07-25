# Knowledge Base RAG

一个面向企业文档的可部署、可解释、可评测RAG系统：从多格式摄取、异步索引和权限感知混合检索，
到SSE流式引用回答、无答案拒答、会话审计和真实实验报告，形成完整工程闭环。

> 当前状态：`v0.1.0`发布候选。六服务Docker Compose、Vue工作台、真实评测证据、架构图和完整演示视频、
> 依赖约束、CI、安全策略和源码可见许可均已落地；桌面与移动端业务文字不再使用低于14px
> 的字号。5题PILOT、`local_demo`输出及页面单次耗时只用于验证链路，不作为正式评测或简历指标。

[系统架构](docs/architecture.md) · [部署说明](docs/deployment.md) ·
[评测证据](evaluation-results/README.md) · [开发记录](docs/development-log.md)

**完整演示：** [在Bilibili观看Knowledge Base RAG操作视频（13分52秒）](https://www.bilibili.com/video/BV1S13G6JEDu/)

## 核心亮点

- **完整RAG链路**：文档校验、不可变版本、解析、分块、Embedding、向量/关键词召回、RRF、可选Rerank、
  阈值拒答、上下文组装、生成与引用校验均有明确实现和测试。
- **可解释且可审计**：页面展示Vector、Keyword、Fusion和Rerank阶段分数；消息保存检索问题、引用快照、
  Token、耗时、成本状态和失败现场。
- **企业权限边界**：JWT认证、Owner/Editor/Viewer角色、受限文档显式授权，以及权限感知的检索和缓存键。
- **异步工程能力**：Celery通过Redis Broker执行文档摄取，数据库记录阶段、进度、重试次数和结构化错误；
  Redis缓存故障时检索fail-open回数据库。
- **真实效果评测**：10份合成长制度、50道人工审批问题、3种分块和4种检索模式，保留配置、逐题原始结果、
  汇总与人工分析，不预先编造指标。
- **可替换模型接口**：LLM、Embedding和Rerank通过小型Provider协议接入；测试使用确定性替身，不绑定单一厂商。

## 真实评测结果

以下是V2正式检索实验，可追溯到[模式对比原始证据](evaluation-results/v2-mode-comparison/20260720T125634_241951Z/analysis.md)：

| Hybrid Hit@1 | MRR | Top 3 Recall | Hybrid平均延迟 |
|---:|---:|---:|---:|
| **93.33%** | **0.9630** | **100.00%** | **760 ms** |

- 300/45分块在同一题集上的Hit@1与MRR最高，因此成为当前语料默认值。
- Rerank使Hit@1下降`2.22`个百分点，平均延迟增加约`678 ms`并消耗`252336` Token，因此保留能力但不默认启用。
- 回答质量目前只有`5/50`题PILOT，虽然试跑样本全部通过，也不能外推或写入简历；模型单价未配置时
  成本为“未估算”，不表示免费。

## 产品界面

### 工作台概览

![Knowledge Base RAG工作台概览](docs/assets/screenshots/dashboard.png)

工作台集中展示知识域、默认检索链路、权限角色和完整RAG工程流程，作为项目的整体入口。

| 知识库与文档摄取 | 可解释的混合检索 |
|---|---|
| ![知识库与文档摄取](docs/assets/screenshots/knowledge-base.png) | ![混合检索实验室](docs/assets/screenshots/retrieval.png) |
| 版本化原文件、摄取状态和索引任务 | Vector、Keyword、RRF排名与原文证据 |

| 带引用的流式问答 | 可追溯的真实评测 |
|---|---|
| ![带引用的流式问答](docs/assets/screenshots/assistant.png) | ![真实检索评测](docs/assets/screenshots/evaluations.png) |
| SSE、多轮会话和可展开引用快照 | 50题正式指标、模式对比与证据边界 |

工作台、摄取、检索和问答截图使用公开合成制度及`local_hash/local_demo`确定性Provider生成，只用于展示
工程闭环，不代表真实模型效果；评测页读取仓库中已经提交的百炼正式实验产物，不会因打开页面而调用模型。

## 系统架构

```mermaid
flowchart LR
    browser["Browser"] --> web["Vue 3 + Nginx"]
    web --> api["FastAPI · JWT · REST · SSE"]
    api --> db[("PostgreSQL + pgvector")]
    api --> redis[("Redis · Cache · Broker")]
    redis --> worker["Celery Worker"]
    worker --> db
    api --> providers["LLM · Embedding · Rerank Providers"]
    worker --> providers
```

完整的总体架构、摄取与问答数据流、核心ER图和Compose启动时序见
[系统架构与关键流程](docs/architecture.md)。

## 一键运行

复制配置并替换数据库密码、JWT Secret和需要使用的模型密钥：

```powershell
Copy-Item .env.example .env
docker compose up -d --build
docker compose ps -a
```

浏览器访问<http://127.0.0.1:8080>，Swagger访问<http://127.0.0.1:8080/docs>。`migrate`容器
`Exited (0)`表示迁移已成功，其余5个常驻服务应达到健康状态。完整的环境变量、端口、健康检查和
常见排错方式见[Docker Compose部署说明](docs/deployment.md)。

## 技术栈

- 后端：Python 3.11、FastAPI、SQLAlchemy 2、Alembic、Pydantic
- RAG：显式服务层、可替换Provider、PostgreSQL全文检索、pgvector、RRF、可选Rerank
- 前端：Vue 3、TypeScript、Vite、Pinia、Vue Router
- 数据与任务：PostgreSQL 16、pgvector、Redis 7、Celery
- 测试：pytest、PostgreSQL/pgvector集成测试、Vitest、Ruff、mypy
- 部署：Docker Compose、Nginx、非root应用容器、健康检查与命名卷

## 当前可用接口

后端依赖安装完成后，可访问：

- `GET /api/v1/health`：应用健康检查
- `GET /api/v1/health/ready`：PostgreSQL和Redis就绪检查
- `POST /api/v1/auth/register`：注册本地账号
- `POST /api/v1/auth/login`：使用表单账号密码换取JWT
- `GET /api/v1/auth/me`：查询当前账号
- `POST /api/v1/knowledge-bases`：创建知识库
- `GET /api/v1/knowledge-bases`：查询知识库列表
- `GET /api/v1/knowledge-bases/{id}`：查询知识库详情
- `PATCH /api/v1/knowledge-bases/{id}`：更新知识库
- `DELETE /api/v1/knowledge-bases/{id}`：删除知识库
- `POST /api/v1/knowledge-bases/{id}/documents`：上传并解析文档
- `POST /api/v1/knowledge-bases/{id}/web-pages`：抓取、保存并解析公开静态网页
- `GET /api/v1/knowledge-bases/{id}/documents`：查询知识库文档列表
- `GET /api/v1/documents/{id}`：查询文档及版本信息
- `GET /api/v1/document-versions/{id}/content`：查看解析文本
- `GET /api/v1/ingestion-jobs/{id}`：查询摄取任务状态
- `POST /api/v1/ingestion-jobs/{id}/retry`：重新投递失败的摄取任务
- `POST /api/v1/knowledge-bases/{id}/search`：执行向量、关键词、混合或Rerank检索
- `POST /api/v1/knowledge-bases/{id}/chat`：生成带来源引用的RAG回答
- `POST /api/v1/knowledge-bases/{id}/chat/stream`：以SSE事件流生成回答、引用和完成信息
- `GET /api/v1/knowledge-bases/{id}/conversations`：查询当前账号在知识库中的会话
- `GET /api/v1/conversations/{id}/messages`：查询会话消息、引用和模型调用记录
- `DELETE /api/v1/conversations/{id}`：删除当前账号的会话
- `GET /api/v1/knowledge-bases/{id}/members`：查询知识库成员
- `PUT /api/v1/knowledge-bases/{id}/members`：添加成员或修改角色
- `DELETE /api/v1/knowledge-bases/{id}/members/{user_id}`：移除成员
- `GET /api/v1/documents/{id}/access`：查询文档可见性和显式授权
- `PUT /api/v1/documents/{id}/access`：替换文档可见性和显式授权
- `GET /api/v1/evaluations/overview`：读取经过白名单发布的真实评测概览
- `GET /docs`：Swagger UI
- `GET /redoc`：ReDoc

## 当前前端功能

- 注册、登录、JWT会话恢复、鉴权路由和安全退出。
- 知识库目录、搜索、创建、编辑、删除和详情页。
- PDF、DOCX、XLSX、Markdown、HTML上传，以及公开静态网页抓取。
- 文档最新版本、格式、大小、可见性和摄取状态展示。
- `PENDING/RUNNING`任务轮询、阶段进度、失败原因与手动重新投递。
- 检索知识库、问题、Top K及`vector/keyword/hybrid/hybrid_rerank`策略选择。
- 最近四次实验对比、客户端总耗时、候选数量、Redis命中和Embedding/Rerank模型展示。
- Vector、Keyword、RRF与Rerank分数及排名、标题路径、页码或字符区间和原文证据展示。
- SSE流式问答、知识库与Top K选择、会话列表/恢复/删除和多轮继续提问。
- 拒答原因、引用原文展开、检索问题、检索模式、模型耗时与Token审计信息展示。
- 50题正式检索评测、四模式指标切换、分块消融、回答质量PILOT和工程决策展示。
- 数据集哈希、实验参数、样本边界、Rerank净效果和未配置模型单价等证据边界提示。
- 后端就绪状态、加载/空数据/失败状态及桌面与移动端响应式布局。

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
docker compose up -d --build postgres redis worker
docker compose ps
```

当前本地端口：

- PostgreSQL：`localhost:5432`
- Redis：`localhost:16380`（避免与本机其他项目及Windows保留端口冲突）

`worker`在容器内使用Windows兼容的`solo`执行池，API仍在VS Code终端运行，因此无需再打开一个
终端手动启动Celery。Redis DB 0用于应用数据和检索缓存，DB 1作为Broker，DB 2保存任务结果。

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
python -m pip install -c requirements.lock -e ".[dev]"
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

除健康检查和注册/登录外，业务接口都要求`Authorization: Bearer <JWT>`。可直接在Swagger中先调用
`/auth/register`，再点击右上角Authorize输入账号密码；也可以在PowerShell中获取Token：

```powershell
$login = Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/auth/login `
  -ContentType "application/x-www-form-urlencoded" `
  -Body @{ username = "demo"; password = "replace-with-your-password" }
$env:EVALUATION_API_TOKEN = $login.access_token
```

共享或生产部署必须将`.env`中的`JWT_SECRET`替换为足够长的随机值。修改Secret会使已签发Token失效，
这是预期行为。角色与文档可见性规则见[认证与权限设计](docs/access-control.md)。

默认`INGESTION_ASYNC_ENABLED=true`。上传接口返回HTTP 201时，`ingestion_job.status`通常为
`PENDING`，前端应轮询`GET /api/v1/ingestion-jobs/{id}`，直到`COMPLETED`或`FAILED`。
本地调试或自动化测试可以临时设置`INGESTION_ASYNC_ENABLED=false`，在请求内同步完成处理。

### 4. 启动前端

在另一个VS Code终端中运行：

```powershell
cd frontend
Copy-Item .env.example .env
npm ci
npm run dev
```

前端默认访问<http://127.0.0.1:5173>，通过Vite代理调用`/api/v1`。登录页支持注册和登录，
登录成功后Token只保存在浏览器本地存储中，不保存密码。前端视觉与交互约定见
[前端设计说明](docs/frontend-design.md)。

前端质量检查：

```powershell
npm run type-check
npm test
npm run build
```

### 5. 运行真实数据库集成测试

默认测试不会依赖正在运行的PostgreSQL。需要验证完整知识库CRUD链路时运行：

```powershell
$env:RUN_INTEGRATION_TESTS="1"
python -m pytest -m integration
Remove-Item Env:RUN_INTEGRATION_TESTS
```

集成测试会创建随机命名的知识库和文档，并在结束时自动删除。Embedding、Rerank和LLM
均被替换为本地确定性Provider，运行自动化测试不会消耗百炼或其他外部服务额度。

## 数据库迁移

```powershell
cd backend
python -m alembic -c alembic.ini current
python -m alembic -c alembic.ini upgrade head
```

初始迁移会自动执行`CREATE EXTENSION IF NOT EXISTS vector`，无需手动启用pgvector。
当前数据库设计见[数据库设计](docs/database-design.md)。

## 文档摄取

异步主链路：

```text
API校验并保存不可变原文件 → 创建PENDING/QUEUED任务 → Redis Broker
→ Celery Worker解析 → 分块与Embedding → PostgreSQL/pgvector索引
→ 任务COMPLETED/100% → 递增知识库缓存版本
```

解析格式错误不会自动重试；Embedding或索引暂时性错误按指数退避有限重试。超过次数后保留
`error_code`、`error_message`、执行次数和原文件，可通过重试接口再次投递。队列不可用时API返回
HTTP 503及`job_id`，不会删除已经保存的文件和任务。

当前支持：

- PDF：使用BSD许可的pypdf提取每页文本，暂不支持扫描件OCR。
- DOCX：使用python-docx提取段落和表格。
- XLSX：使用openpyxl只读解析工作表，保留工作表、行号和单元格坐标；不执行公式。
- Markdown：支持UTF-8及UTF-8 BOM编码的`.md`和`.markdown`文件。
- HTML：使用BeautifulSoup清除脚本、样式、导航等噪声，保留标题、段落、列表和表格结构。
- 公开网页：后端抓取HTML快照并复用HTML解析链路，保存最终URL、抓取时间和原始快照哈希。

上传限制和安全策略：

- 默认最大文件大小为20 MB，可通过`MAX_UPLOAD_SIZE_MB`调整。
- PDF和DOCX会检查文件签名及内部结构，不能只伪造扩展名。
- DOCX和XLSX会检查OOXML内部结构、展开大小、文件数量和压缩比，降低压缩炸弹风险。
- 原始文件名只用于展示，磁盘路径由知识库ID、文档ID和版本号生成。
- 每次上传保存SHA-256，不覆盖原始文件。
- 解析失败时保留原始文件、任务状态、错误代码和错误信息。
- 网页只允许HTTP/HTTPS及80/443端口；请求前解析DNS并阻止内网、回环、链路本地、保留地址，
  每次重定向都会重新校验目标，同时限制超时、重定向次数、HTML类型和响应大小。

抓取公开静态网页示例：

```http
POST /api/v1/knowledge-bases/{knowledge_base_id}/web-pages
Content-Type: application/json

{
  "url": "https://example.com/public-policy.html"
}
```

网页抓取不会执行JavaScript，不适用于必须登录、依赖浏览器渲染或需要验证码的页面。

摄取状态、不可变存储、网页安全策略和能力边界见
[系统架构中的文档摄取说明](docs/architecture.md)。

可直接用于上传测试的合成资料见
[差旅与费用报销制度示例](data/samples/synthetic-expense-policy.md)。

## 分块、Embedding与混合检索

上传文档成功后，系统会自动执行：

```text
解析文本
→ 保存页码、标题路径和字符范围
→ 按自然边界分块并添加重叠
→ 生成关键词词元及1024维Embedding
→ 写入PostgreSQL全文检索索引和pgvector
→ 向量/关键词两路召回
→ RRF融合并可选Rerank
```

默认参数：

- 分块长度：300字符
- 分块重叠：45字符
- 向量维度：1024
- 默认返回：Top 5
- 每路候选：Top 20
- RRF常数：60

300/45来自V2正式消融结果，是当前合成制度语料上的工程默认值，不应解释为适合所有文档的通用最优参数。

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

检索接口的`mode`支持：

- `vector`：只使用pgvector语义召回。
- `keyword`：只使用中英文词元和PostgreSQL全文检索。
- `hybrid`：两路召回后通过RRF融合。
- `hybrid_rerank`：对RRF候选执行第二阶段精排。

本地默认Rerank只用于离线测试。使用百炼时在`.env`中配置：

```dotenv
RERANK_PROVIDER=dashscope
RERANK_BASE_URL=https://dashscope.aliyuncs.com/api/v1
RERANK_API_KEY=your-local-secret
RERANK_MODEL=gte-rerank-v2
RETRIEVAL_MODE=hybrid
```

系统仍支持显式请求`hybrid_rerank`，但V2正式评测显示当前语料下Rerank使Hit@1从93.33%下降到91.11%，
并增加约678 ms平均端到端延迟，因此默认问答链路使用`hybrid`。

## 带引用的RAG回答

当前回答链路为：

```text
原问题 + 会话历史 → 可选独立查询改写 → 向量与关键词候选 → RRF融合 → 可选Rerank → 相关度阈值
→ 上下文组装与[S1]来源编号 → LLM生成 → 引用编号校验
→ 保存消息、引用快照、Token、耗时和估算成本
```

安全和可追踪策略：

- 最终候选未达到对应的向量、关键词或Rerank阈值时，在调用LLM前直接拒答。
- LLM回答没有有效`[Sx]`引用或引用不存在的来源时，降级为拒答。
- 对只有一个引用且存在显著更强直接证据的回答执行确定性引用对齐；原始模型答案和是否修正均留痕，
  多引用回答不会自动修改。
- 文档内容在提示词中被标记为不可信数据，不能覆盖系统指令。
- 引用保存文档位置、正文及向量、关键词、RRF、Rerank分数和排名快照。
- 价格不硬编码；只有配置当前模型的输入、输出Token单价后才估算成本。
- 首轮问题直接检索；后续问题默认先改写为独立问题，原问题仍用于最终回答。
- `messages.content`保存原问题，`messages.retrieval_query`保存实际检索问题，两类模型调用分别审计。
- 查询改写失败时记录失败调用并回退原问题，不因辅助步骤故障中断整个问答。
- SSE接口输出`status`、`delta`、`citation`、`done`和结构化`error`事件；引用校验失败或最终引用
  发生确定性对齐时额外输出`answer_reset`，要求客户端以最终可审计答案替换已展示文本。
- 流式回答完整结束并通过引用校验后才保存助手消息；中途失败不会写入半截回答。

百炼OpenAI兼容配置示例已写入`.env.example`。真实模型首次验收必须新建知识库并重新上传
示例文档；使用`local_hash`创建的旧索引不能直接切换到`text-embedding-v4`查询。
本地UI与自动化验收可显式设置`LLM_PROVIDER=local_demo`，该Provider只从已检索文本中确定性抽取
带引用句子，不访问外网，也不具备真实语义推理能力，禁止用于回答质量或简历指标。
详细设计、SSE事件协议、拒答原因和验收步骤见
[带引用的RAG回答设计](docs/rag-answering.md)。

## 检索评测

项目内置6份合成企业制度和50道检索题，支持黑盒比较`vector`、`keyword`、`hybrid`和
`hybrid_rerank`。运行器记录Hit@K、Recall@K、MRR、请求成功率、平均/P95延迟和Rerank Token，
并生成配置、逐题原始结果、汇总JSON和Markdown报告。

```powershell
cd backend
python -m app.evaluation.cli validate

# 启动API并配置真实Embedding/Rerank后执行，会产生真实模型调用
python -m app.evaluation.cli prepare --base-url http://127.0.0.1:8000
python -m app.evaluation.cli run `
  --knowledge-base-id <prepare命令返回的UUID> `
  --allow-unreviewed
```

当前50题已逐题人工审核并全部标记为`approved`。`--allow-unreviewed`仍只用于新题集的草稿调试；任何新增或
修改后的题目都必须重新审核，才能生成正式报告或在简历中引用指标。详细口径和审核清单见
[检索评测设计](docs/retrieval-evaluation.md)。

2026-07-20已使用百炼`text-embedding-v4`和`gte-rerank-v2`完成第一轮正式小规模基线：

| 模式 | Hit@1 | Recall@1 | MRR | 平均延迟 |
|---|---:|---:|---:|---:|
| vector | 93.33% | 91.11% | 0.9630 | 824.60 ms |
| keyword | 97.78% | 96.67% | 0.9889 | 13.32 ms |
| hybrid | 100.00% | 97.78% | 1.0000 | 741.66 ms |
| hybrid_rerank | 100.00% | 97.78% | 1.0000 | 1419.08 ms |

这组数字来自真实请求，但6份短文档在800字符配置下只有6个分块，难度不足。Rerank没有改善可回答题排名，
却消耗`131162` Token，因此本次结果只作为链路基线，不作为最终简历效果结论。原始结果和限制分析见
[2026-07-20小规模基线](evaluation-results/20260720T120738_290045Z/analysis.md)。

为修正上述问题，V2已扩充为10份长文档和相似干扰制度。同一语料在300、500、800字符方案下分别产生
73、42和26个分块；50道新题覆盖改写问法、数字边界、多条件、跨文档证据和难拒答。56条证据已通过三种
分块方案的完整覆盖校验，题集已全部人工审批，详情见
[Retrieval Evaluation V2](data/evaluation/v2/README.md)。

V2正式实验最终结果：

- 分块消融选择300字符加45字符重叠：Hybrid Hit@1为93.33%，MRR为0.9630。
- Hybrid优于Vector和Keyword，Top 3的Hit与Recall均为100%。
- Rerank使Hit@1从93.33%下降到91.11%，并消耗252336 Token，因此不作为默认链路。
- 完整分析见[V2分块消融](evaluation-results/v2-chunk-ablation/analysis.md)和
  [V2模式对比](evaluation-results/v2-mode-comparison/20260720T125634_241951Z/analysis.md)。

如果本地`.env`仍使用旧参数，请改为`CHUNK_SIZE=300`、`CHUNK_OVERLAP=45`和`RETRIEVAL_MODE=hybrid`。
改变分块参数只影响之后摄取的新文档；已有索引需要重新上传或执行后续重建功能。

前端“效果评测”页面通过鉴权接口`GET /api/v1/evaluations/overview`读取这些已提交产物。后端只加载
`evaluation-results/showcase.json`显式选中的运行，并验证路径、JSON和响应Schema；不会扫描任意本地
目录，也不会向浏览器暴露知识库UUID、绝对路径或账号信息。当前展示的正式检索指标来自50题V2运行；
回答质量卡明确标记为5题`PILOT · 非正式`。页面读取已有文件，不会触发新的百炼调用。

## 回答质量评测

回答评测复用已审批V2题集，通过Chat API记录原始答案、拒答、引用、端到端延迟、Token和成本。
程序确定性计算引用准确率、引用召回率和拒答率；结构化LLM Judge对照人工参考答案和实际引用，
输出回答正确性与忠实度分数及理由。Judge失败不会被填充为默认高分。

为了避免误消耗百炼额度，运行命令必须显式添加`--confirm-paid-run`。推荐先执行包含4道可回答题和
1道无答案题的单终端试跑：

```powershell
.\scripts\run-answer-pilot.ps1 `
  -KnowledgeBaseId <V2知识库UUID> `
  -ApiToken $env:EVALUATION_API_TOKEN `
  -ConfirmPaidRun
```

`prepare`、`run`和`run-answers`均支持`--api-token`，也会读取`EVALUATION_API_TOKEN`。Token只用于
HTTP请求头，不会写入评测配置、原始结果或报告。

5题子集报告固定标记为`PILOT`；只有完整50题、题集全部通过人工审批时才能生成`OFFICIAL`报告。

2026-07-21真实PILOT使用4道可回答题和1道无答案题完成链路验收：请求与Judge调用全部成功，当前
5题上的回答正确率、平均忠实度、引用准确率、引用召回率、拒答准确率和无答案拒答率均为100%，
平均/P95响应时间为3838.8/5513 ms。回答模型使用7557 Token，Judge使用2800 Token。由于本次未配置
模型单价，报告中的货币成本为0只表示“未估算”，不能解释为免费。`expense-001`的原始答案错误引用
`[S3]`，系统通过有阈值的确定性单引用对齐修正为`[S1]`并保存原始输出，因此这组满分不能理解为模型
5题原生零错误，也不能作为正式或简历指标。详见[人工分析](evaluation-results/answer-quality/20260721T082201_447782Z/analysis.md)
和[回答质量评测设计](docs/answer-evaluation.md)。

## 开发记录

阶段进展和实际测试结果见 [开发记录](docs/development-log.md)。

## 发布、安全与许可

- 本地发布预检：`.\scripts\release-check.ps1`，检查常见密钥格式、私有绝对路径、Markdown链接、
  PowerShell语法、依赖一致性、Compose配置和全部默认质量任务；不会调用外部模型。
- Python依赖通过`backend/requirements.lock`约束到已验收版本，前端继续使用`package-lock.json`和`npm ci`。
- GitHub Actions在Push和Pull Request上运行后端、前端与Compose检查；Dependabot每周检查Python、npm、
  Docker与Actions依赖更新。
- 安全问题处理见[安全策略](SECURITY.md)，贡献要求见[贡献指南](CONTRIBUTING.md)。
- 直接依赖与容器许可清单见[第三方声明](THIRD_PARTY_NOTICES.md)；发布前已将AGPL/商业双许可的
  PyMuPDF替换为BSD许可的pypdf。
- 本项目采用自定义[作品集许可](LICENSE)，属于源码可见项目而非OSI开源软件。未经书面许可，不得商用，
  也不得作为他人的求职、课程、论文、竞赛或认证项目提交。
