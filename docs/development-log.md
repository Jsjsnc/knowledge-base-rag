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

## 2026-07-20：M1.3 带引用的RAG回答MVP

### 本板块目标

- 打通向量检索、上下文组装、LLM回答、引用校验和结果持久化闭环。
- 对证据不足和引用不可靠的回答执行可统计的结构化拒答。
- 保存会话、消息、引用快照及模型调用成本数据。

### 已完成

- 新增`conversations`、`messages`、`message_citations`和`model_call_logs`表及第四个迁移。
- 实现百炼可用的OpenAI兼容LLM Provider，支持Bearer鉴权、超时、Token和请求ID解析。
- 按可配置字符预算组装检索上下文，为来源分配稳定的`[S1]`编号。
- 在系统提示词中将文档声明为不可信数据，降低文档提示注入风险。
- 在调用LLM前执行最低相关度阈值拒答，证据不足不产生模型费用。
- 校验模型回答中的来源编号；无引用或越界引用会降级为拒答。
- 保存实际引用的来源快照及模型、Token、耗时、估算成本和币种。
- 实现问答API和会话消息、引用及模型调用查询API。
- 自动化测试强制使用本地Hash Embedding、HTTP Mock和Stub LLM，不消耗真实模型额度。

### 实际测试结果

- 默认离线测试：`25 passed, 2 skipped, 1 warning in 1.63s`。
- 完整测试（含真实PostgreSQL端到端链路）：`27 passed, 1 warning in 1.79s`。
- PostgreSQL集成链路：文档上传、分块向量写入、pgvector检索、带引用回答、
  引用和Token日志持久化、会话消息查询及测试数据清理全部通过。
- OpenAI兼容LLM接口契约通过HTTP Mock验证，没有调用真实百炼服务。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 42 source files`。
- Alembic当前版本：`20260720_0004 (head)`。
- 第四个迁移回退到`0003`并恢复到`0004`：通过。
- Alembic模型差异：`No new upgrade operations detected.`。

以上结果是工程链路测试，不是RAG效果评测指标；真实百炼回答质量和检索效果尚未形成数据。

### 关键设计

- 先检索后决定是否调用LLM，避免知识库无证据时仍让模型自由生成。
- 模型调用成功不等于答案可信；引用协议校验失败时仍保存调用日志，但回答对外降级为拒答。
- 引用保存生成时证据快照，原文档删除后仍能审计历史回答。
- 模型价格从环境变量读取，默认0；项目不硬编码可能变化的厂商价格。
- 基础多轮会话会携带最近消息，但本阶段尚未进行查询改写。
- 消息使用显式轮次号和会话行锁分配轮次，不依赖同一秒内不稳定的时间戳排序。

### 已知问题

- 默认相关度阈值`0.35`尚未使用评测集校准，可能产生误拒答或错误放行。
- 仍为纯向量检索，尚未加入关键词检索、混合检索和Rerank。
- 多轮检索直接使用当前问题，含“它、这个规定”等指代的问题可能召回失败。
- 当前回答接口为非流式，远程模型调用期间请求会等待。
- 真实百炼人工验收尚未完成，当前不能声明回答质量、耗时或成本指标。

### 下一步

- 使用百炼Embedding和LLM完成一次公开合成文档的人工验收。
- 实现PostgreSQL关键词检索、RRF混合检索和可替换Rerank。
- 在增强检索稳定后加入查询改写和流式输出。

## 2026-07-20：M1.4 混合检索与Rerank

### 本板块目标

- 用关键词召回补充向量检索对数字、制度名和精确表达的不足。
- 使用RRF融合不可直接比较的两路排名，并用可替换Rerank完成第二阶段精排。
- 返回并保存检索过程的分解分数，为后续评测提供可解释数据。

### 已完成

- 新增确定性的英文/数字词元和中文字符二元分词，不引入独立搜索服务。
- 新增`search_tokens`及`tsvector(simple)` GIN表达式索引，第五个迁移自动回填旧分块。
- 实现PostgreSQL关键词检索，使用归一化`ts_rank_cd`排序。
- 实现`vector`、`keyword`、`hybrid`和`hybrid_rerank`四种检索模式。
- 实现按`chunk_id`去重的RRF排名融合，保留两路原始分数和排名。
- 实现统一Rerank Provider、本地离线实现及百炼DashScope适配器。
- 检索API返回候选数量、各阶段分数、Rerank模型、Token、耗时和请求ID。
- 问答链路默认接入混合检索和Rerank，引用快照保存完整排名解释数据。
- 自动化测试替换Embedding、Rerank和LLM，不访问真实百炼服务。

### 实际测试结果

- 默认离线测试：`29 passed, 2 skipped, 1 warning in 1.42s`。
- 完整测试（含真实PostgreSQL全文检索与pgvector）：`31 passed, 1 warning in 1.81s`。
- PostgreSQL集成测试验证四种检索模式、中文数字查询、RRF、Rerank、问答引用及数据清理。
- 查询“超过20000元由谁审批”通过关键词模式命中包含“总经理审批”的合成制度分块。
- 百炼Rerank接口契约通过HTTP Mock验证，没有消耗外部模型额度。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 45 source files`。
- Alembic当前版本：`20260720_0005 (head)`。
- 第五个迁移回退到`0004`并恢复到`0005`：通过。
- Alembic模型差异：`No new upgrade operations detected.`。

以上结果只证明工程链路和确定性测试场景通过，不代表混合检索或Rerank已经取得效果提升。

### 关键设计

- 不直接相加向量和关键词分数；RRF基于排名融合，避免错误比较不同量纲。
- 关键词检索使用可重复的应用层词元，数据库只负责稳定索引和排名。
- Rerank只处理有限候选集，不扫描全部分块。
- 本地Rerank是测试替身，严禁用于项目评测或简历指标。
- 回答引用保存各阶段分数，后续可以定位召回、融合或精排中的具体问题。

### 已知问题

- 中文字符二元分词不是语言学分词，长文本关键词排名仍需通过评测观察。
- 候选数量、RRF常数和拒答阈值尚未使用正式数据集校准。
- 真实百炼Rerank调用尚未人工验收，当前没有真实耗时、Token或成本结论。
- Rerank调用信息会返回给客户端，但尚未建立独立的检索运行日志表。

### 下一步

- 使用百炼Rerank完成一次公开合成文档的人工验收。
- 建立不少于50题的检索评测集和可重复实验运行器。
- 对比向量、关键词、混合和混合+Rerank的Hit@K、Recall@K、MRR和延迟。

## 2026-07-20：M1.5 检索评测系统V1

### 本板块目标

- 建立可人工审查、可重复运行的检索Ground Truth和实验工具。
- 用统一口径比较向量、关键词、混合和混合加Rerank四种检索模式。
- 保存配置、逐题原始结果和汇总报告，保证后续展示指标可追溯。

### 已完成

- 新增6份公开可用的合成制度资料，覆盖费用、请假、采购、信息安全、财务控制和培训场景。
- 建立50题JSONL检索集，其中45题可回答、5题无答案、9题需要组合多个来源。
- Ground Truth使用“文档名加原文证据”定位，不绑定重新分块后会变化的chunk UUID。
- 增加题目结构、重复ID、答案完整性和来源证据存在性校验。
- 增加人工审核门禁：默认拒绝运行未全部审批的题集，显式使用`--allow-unreviewed`时仅生成草稿。
- 实现评测知识库自动创建和合成文档上传，但不会在自动化测试中调用真实模型。
- 实现四种检索模式的黑盒运行器以及Hit@K、Recall@K、MRR、成功率、平均/P95延迟和Rerank Token统计。
- 请求失败的可回答题按0计入检索指标，避免只统计成功请求造成结果虚高。
- 每次运行写入`config.json`、`raw_results.jsonl`、`summary.json`和`report.md`，配置包含题集SHA-256。
- 日常评测结果默认不提交Git；正式实验完成后再有选择地提交原始结果和报告。

### 实际测试结果

- 题集校验：`50`题，`45`题可回答，`5`题无答案，`9`题为多来源题；所有证据均存在于指定合成文档。
- 当前人工审核状态：`0 approved`、`50 pending`，因此尚无正式评测结果。
- 默认离线测试：`33 passed, 2 skipped, 1 warning in 1.83s`。
- 完整测试（含真实PostgreSQL全文检索与pgvector）：`35 passed, 1 warning in 2.12s`。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 51 source files`。
- 测试通过HTTP Mock验证知识库准备、检索请求和四类评测产物，不消耗百炼额度。

以上结果只证明评测工具和数据一致性校验可运行，不代表任何检索模式已经获得真实效果提升。

### 关键设计

- 检索评测通过现有Search API执行，避免绕过接口直接调用内部函数而掩盖序列化或服务层问题。
- 多来源题按来源证据覆盖率计算Recall@K，只命中一个来源不能获得满分。
- 无答案题暂不参与Hit@K、Recall@K和MRR；它们保留给后续回答拒答专项评测。
- 自动生成报告区分`OFFICIAL`与`DRAFT - UNREVIEWED DATASET`，防止把草稿结果误当正式指标。
- 真实模型密钥仍只从本地环境变量读取，题集和合成文档不含隐私或企业内部数据。

### 已知问题

- 50道题尚未完成人工审核，不能生成正式报告，也不能引用任何效果指标。
- 尚未运行真实百炼Embedding和Rerank实验，没有真实延迟、Token或成本结论。
- 当前证据匹配要求原文证据完整出现在返回分块中；正式实验前需确认所有证据长度适合当前分块参数。
- 本阶段只评测检索，回答正确率、忠实度、引用准确率和拒答率需要独立评测模块。
- FastAPI测试客户端仍产生一条第三方弃用警告，不影响当前测试结果。

### 下一步

- 人工逐题审核50道Ground Truth，将确认无误的题目改为`approved`。
- 使用真实百炼配置创建全新的评测知识库，先生成草稿报告检查数据，再执行正式四模式对比。
- 根据正式结果分析失败案例，之后再决定调整分块长度、候选数、RRF参数或Rerank策略。

## 2026-07-20：M1.6 真实检索基线与结果审计

### 本板块目标

- 使用真实百炼Embedding和Rerank运行已经人工审批的50题评测集。
- 保存四种检索模式的逐题结果和正式报告。
- 审计高分是否来自真实检索能力，避免只展示好看的汇总数字。

### 已完成

- 人工审核门禁通过：`50 approved`、`0 pending`。
- 确认真实Provider为百炼`text-embedding-v4`和`gte-rerank-v2`，密钥只从本地环境读取。
- 创建独立评测知识库`e3f0b54c-298f-465b-a7bd-db27859855e1`并完成6份合成制度摄取。
- 串行执行50题乘4模式，共200次Search API请求并生成`OFFICIAL`报告。
- 保留约2.9 MB逐题原始结果，逐条包含分块、命中证据、排名、分数和耗时。
- 对Top 1未命中、跨文档Recall和Rerank排序变化进行专项分析。
- 扩展评测运行器：后续配置会记录分块参数、Embedding/Rerank模型、候选数和RRF参数；逐题结果会保留实际模型、候选数、Rerank耗时和请求ID。

### 实际评测结果

| 模式 | 成功率 | Hit@1 | Recall@1 | MRR | 平均延迟 | P95延迟 |
|---|---:|---:|---:|---:|---:|---:|
| vector | 100% | 93.33% | 91.11% | 0.9630 | 824.60 ms | 1305 ms |
| keyword | 100% | 97.78% | 96.67% | 0.9889 | 13.32 ms | 20 ms |
| hybrid | 100% | 100.00% | 97.78% | 1.0000 | 741.66 ms | 811 ms |
| hybrid_rerank | 100% | 100.00% | 97.78% | 1.0000 | 1419.08 ms | 1594 ms |

- 四种模式的Hit@3、Recall@3、Hit@5、Recall@5、Hit@10和Recall@10均为100%。
- Vector的Top 1未命中题为`expense-008`、`security-004`和`security-006`。
- Keyword的Top 1未命中题为`finance-005`；Hybrid通过两路融合将其提升到第一位。
- `finance-005`和`training-003`需要两个不同文档，单个Top 1结果最多只能覆盖其中一个，因此Hybrid的Recall@1为97.78%而非100%。
- Rerank没有改变任何可回答题的Top 1结果，只改变4道无答案题的首位文档。
- Rerank共消耗`131162` Token，平均端到端延迟比Hybrid高约677 ms，但没有提升本数据集的检索指标。

### 结果审计结论

- 数据和请求是真实的，但当前6份文档长度均不超过800字符，因此每份文档只有一个分块，候选空间总计只有6个分块。
- 完美的Top 3结果主要说明系统能从6份主题明显不同的制度中定位文档，不足以证明长文档中的段落级检索能力。
- 当前题目多数直接复用制度关键词，困难同义改写、相似数字干扰、跨分块证据和难负例不足。
- 四个模式按固定顺序串行运行且只测一次，延迟会受到公网波动和预热影响，不能把毫秒差异解释为稳定性能结论。
- `OFFICIAL`只表示题集已经审批、产物未伪造，不表示基准本身已经足够困难。

因此，这次运行保留为“小规模端到端基线”，不直接作为最终简历效果指标。详细分析见
`evaluation-results/20260720T120738_290045Z/analysis.md`。

### 工程验证

- 默认离线测试：`33 passed, 2 skipped, 1 warning in 2.03s`。
- 完整测试（含真实PostgreSQL全文检索与pgvector）：`35 passed, 1 warning in 1.83s`。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 51 source files`。
- 真实评测原始结果行数：`200`。
- Search API成功请求：`200/200`。

### 下一步

- 扩充每份合成制度，使每份文档产生多个分块，并加入主题相似但结论不同的干扰条款。
- 增加同义改写、数字边界、跨分块和难负例问题，再进行一次人工审核。
- 使用300、500和800字符等分块方案进行消融实验，再比较四种检索模式。
- 只有在更困难语料上的指标稳定后，才选择可写入简历的最终结果。

## 2026-07-20：M1.7 困难检索集与分块消融准备

### 本板块目标

- 建立独立V2语料，修复首轮只有6个分块、候选空间过小的问题。
- 加入相似干扰条款和更自然的问题改写，提高评测区分度。
- 在产生真实模型费用前验证分块规模、证据覆盖和实验脚本安全门禁。

### 已完成

- 创建10份V2合成制度：6份核心长制度和4份相似主题干扰制度。
- 文档主题从首轮简单分类扩展到费用/财务/采购、信息安全/客户数据/IT运维等相近领域。
- 创建独立的50题V2数据集：45题可回答、5题无答案、9题多证据、2题跨文档。
- 增加11道自然语言改写题、11道金额或期限边界题，以及主题存在但具体答案缺失的难拒答题。
- 新增离线语料检查器，在不调用模型的情况下统计不同参数的实际分块数量。
- 新增分块证据覆盖校验，防止Ground Truth证据被边界截断后造成不公平的0分。
- 新增受保护的单终端PowerShell消融脚本，自动依次启动服务、创建知识库、运行Hybrid并关闭服务。
- 脚本要求显式`-ConfirmPaidRun`，检查真实Embedding配置，并在API端口已占用时拒绝执行。
- 实验设计改为先比较三种分块，再在最佳方案上比较四种模式，避免直接执行12组全组合。

### 实际数据检查

| 分块长度 | 重叠 | 总分块数 | 平均每文档分块 |
|---:|---:|---:|---:|
| 300 | 45 | 73 | 7.3 |
| 500 | 75 | 42 | 4.2 |
| 800 | 120 | 26 | 2.6 |

- V2文档数量：`10`。
- V2题目数量：`50`。
- 相关证据数量：`56`。
- 300字符证据覆盖：`56/56`。
- 500字符证据覆盖：`56/56`。
- 800字符证据覆盖：`56/56`。
- 人工审核状态：`0 approved`、`50 pending`。
- PowerShell脚本语法检查：通过。
- 未传`-ConfirmPaidRun`时脚本拒绝运行：通过。
- 默认离线测试：`35 passed, 2 skipped, 1 warning in 1.48s`。
- 完整测试（含真实PostgreSQL全文检索与pgvector）：`37 passed, 1 warning in 2.45s`。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 52 source files`。

### 关键设计

- V1数据和首轮正式结果保持冻结，V2使用独立目录和审批状态，避免修改语料后仍引用旧指标。
- 消融实验只改变分块长度和按比例计算的重叠，题集、模型、检索模式和Top K保持一致。
- 第一阶段不运行Rerank，避免在尚未确定最佳分块前产生大量不必要Token。
- 选择最佳分块不能只看Hit@1，还要结合Recall@K、多证据题、错误类型和上下文长度。
- `OFFICIAL`审批状态与“评测难度充分”继续分开表达。

### 当前边界

- V2题目由机器完成结构与证据检查，但尚未通过人工逻辑复核，不能运行正式付费实验。
- 语料仍是合成制度，不代表在大规模真实企业文档上的最终表现。
- 分块消融脚本只完成第一阶段Hybrid比较；最佳方案的四模式实验将在结果分析后执行。
- 当前成本统计仍以Rerank Token为主，Embedding请求的准确货币成本尚未自动计算。

### 下一步

- 人工逐题审核V2的50道问题、标准答案和证据，将确认无误的记录改为`approved`。
- 运行三种分块长度的Hybrid真实消融实验，分析指标和失败案例。
- 选定最佳分块后，再运行四种检索模式并决定是否保留Rerank。

## 2026-07-20：M1.8 V2分块消融与检索模式定型

### 本板块目标

- 在已审批V2题集上比较300、500和800字符分块，确定当前项目默认参数。
- 在最佳分块知识库上比较四种检索模式，验证Rerank的净收益和成本。
- 根据真实结果修改默认配置并保留逐题证据，而不是凭经验选择技术栈。

### 已完成

- V2审批门禁通过：`50 approved`、`0 pending`，三种分块的56条证据继续保持完整覆盖。
- 使用百炼`text-embedding-v4`建立300/45、500/75和800/120三个独立知识库。
- 固定Hybrid、题集、模型、候选数和RRF参数完成150次分块消融检索。
- 选择300/45知识库后，完成Vector、Keyword、Hybrid和Hybrid Rerank共200次模式比较。
- 对各方案Top 1错误、跨文档召回和Rerank排序变化进行逐题分析。
- 保存三组消融和一组模式比较的配置、原始结果、汇总、报告及人工分析。
- 将代码和`.env.example`的默认分块调整为300/45，默认检索模式调整为Hybrid。
- 保留`hybrid_rerank`接口和Provider，不删除可选能力。

### 分块消融结果

| 分块 | 分块数 | Hit@1 | Recall@1 | Hit@3 | Recall@3 | MRR | 平均延迟 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 300/45 | 73 | 93.33% | 91.11% | 100% | 100% | 0.9630 | 755.90 ms |
| 500/75 | 42 | 86.67% | 84.44% | 100% | 100% | 0.9333 | 761.78 ms |
| 800/120 | 26 | 88.89% | 86.67% | 100% | 100% | 0.9444 | 783.08 ms |

300字符方案在Hit@1、Recall@1和MRR上均为最高，因此成为当前数据集默认值。它需要维护73个向量，
高于另外两种方案，但单条上下文更短且Top 1定位更准确。

### 四模式结果

| 模式 | Hit@1 | Recall@1 | Hit@3 | Recall@3 | MRR | 平均延迟 | P95延迟 |
|---|---:|---:|---:|---:|---:|---:|---:|
| vector | 80.00% | 77.78% | 100.00% | 100.00% | 0.8889 | 757.78 ms | 932 ms |
| keyword | 73.33% | 71.11% | 97.78% | 96.67% | 0.8435 | 18.72 ms | 24 ms |
| hybrid | 93.33% | 91.11% | 100.00% | 100.00% | 0.9630 | 760.04 ms | 918 ms |
| hybrid_rerank | 91.11% | 88.89% | 100.00% | 100.00% | 0.9556 | 1437.62 ms | 1527 ms |

### Rerank专项分析

- 改善`expense-008`和`procurement-005`两题。
- 排坏`security-004`、`security-005`和`training-001`三题。
- 累计使用`252336` Token，平均每次`5046.72` Token。
- Provider平均耗时约687 ms，P95约784 ms。
- 端到端平均延迟增加约678 ms，Hit@1下降2.22个百分点。

因此默认模式调整为Hybrid。Rerank的局部收益真实存在，但在本数据集上净收益为负，不能仅因为它是高级组件就默认开启。

### 工程验证

- 真实分块消融请求：`150/150`成功。
- 真实四模式比较请求：`200/200`成功。
- 默认离线测试：`35 passed, 2 skipped, 1 warning in 1.68s`。
- 完整测试（含真实PostgreSQL全文检索与pgvector）：`37 passed, 1 warning in 1.93s`。
- Ruff：`All checks passed!`。
- mypy：`Success: no issues found in 52 source files`。
- 临时FastAPI服务在实验结束后已停止，未占用8000端口。

### 遇到的问题及处理

- 首次运行消融脚本时，PowerShell向Python配置预检传参丢失引号，脚本在任何模型调用前安全退出；
  改用不依赖嵌套引号的输出格式后通过检查并重新运行。
- 默认模式修改后，一条PostgreSQL集成测试仍断言旧的`hybrid_rerank`；API实际返回正确的新默认`hybrid`，
  同步更新测试对`fusion_score`和空`rerank_score`的断言后完整回归通过。

### 当前结论边界

- 以上数字来自合成企业制度和单次串行公网实验，不代表生产SLA。
- 300字符是当前数据集的最优值，不是所有文档类型的通用结论。
- Hit@3达到100%只证明检索证据覆盖，尚未证明最终回答正确、忠实或能够正确拒答。
- Rerank货币成本未声明，因为没有把易变化的厂商单价硬编码进仓库。

### 下一步

- 开发多轮查询改写，解决“它有什么限制”等指代型问题。
- 增加SSE流式回答接口，为Vue前端聊天体验提供基础。
- 在检索参数固定后建立回答正确率、忠实度、引用准确率和拒答率评测。
