# 数据库设计

本文档随Alembic迁移持续更新，描述已经实现的数据库结构，不提前记录尚未落地的表。

## knowledge_bases

知识库是文档、索引和问答会话的逻辑边界。用户必须通过`knowledge_base_members`加入知识库，
创建者在同一事务中成为首个OWNER。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | UUID | 主键 | 知识库唯一标识 |
| `name` | VARCHAR(100) | 非空、唯一索引 | 知识库名称 |
| `description` | TEXT | 可空 | 知识库描述 |
| `embedding_model` | VARCHAR(200) | 可空 | 当前索引使用的Embedding模型 |
| `embedding_dimension` | INTEGER | 可空 | 当前索引向量维度 |
| `created_at` | TIMESTAMPTZ | 非空 | 创建时间 |
| `updated_at` | TIMESTAMPTZ | 非空 | 最近更新时间 |

## 迁移策略

- 所有数据库结构变更必须通过Alembic迁移提交。
- 初始迁移自动启用pgvector扩展。
- 回退知识库表时不删除pgvector扩展，避免影响未来可能共享该扩展的表。
- Embedding模型维度发生变化时必须重建对应知识库索引，不能混用不同维度的向量。

## users与knowledge_base_members

`users`保存本地账号，密码只保存Argon2哈希；`knowledge_base_members`使用复合主键表达用户在某个
知识库内的唯一角色。

| 表/字段 | 类型 | 说明 |
|---|---|---|
| `users.id` | UUID | 用户主键 |
| `users.username` | VARCHAR(50) | 规范化小写后的唯一用户名 |
| `users.password_hash` | VARCHAR(255) | Argon2密码哈希，不保存明文 |
| `users.is_active` | BOOLEAN | 停用账号不能登录或通过Token访问 |
| `knowledge_base_members.knowledge_base_id` | UUID | 知识库外键，删除知识库时级联删除 |
| `knowledge_base_members.user_id` | UUID | 用户外键，删除用户时级联删除 |
| `knowledge_base_members.role` | VARCHAR(20) | `OWNER/EDITOR/VIEWER` |

系统禁止删除或降级知识库的最后一个OWNER，避免产生无法管理的知识库。

## document_permissions

`documents.visibility`为`KNOWLEDGE_BASE`时全部知识库成员可读；为`RESTRICTED`时OWNER和EDITOR
仍可管理，VIEWER必须存在显式授权。`document_permissions`以`document_id + user_id`作为复合主键，
授权只允许指向同一知识库中的活跃成员。权限变化会递增知识库Redis缓存版本。

## documents

表示一个逻辑文档。原文件发生更新时新增`document_versions`记录，不覆盖历史版本。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | UUID | 主键 | 文档唯一标识 |
| `knowledge_base_id` | UUID | 外键、索引 | 所属知识库 |
| `display_name` | VARCHAR(255) | 非空 | 安全处理后的展示文件名 |
| `status` | VARCHAR(20) | 非空、索引 | `UPLOADED/PROCESSING/READY/FAILED` |
| `visibility` | VARCHAR(30) | 非空、索引 | `KNOWLEDGE_BASE/RESTRICTED` |
| `created_at` | TIMESTAMPTZ | 非空 | 创建时间 |
| `updated_at` | TIMESTAMPTZ | 非空 | 状态更新时间 |

## document_versions

保存不可变原文件和解析结果。`document_id + version_number`具有唯一约束。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | UUID | 版本唯一标识 |
| `document_id` | UUID | 所属逻辑文档 |
| `version_number` | INTEGER | 从1开始的版本号 |
| `original_filename` | VARCHAR(255) | 上传时的安全展示名称 |
| `storage_path` | VARCHAR(1000) | 相对于存储根目录的生成路径 |
| `content_type` | VARCHAR(255) | 上传声明的媒体类型 |
| `file_extension` | VARCHAR(20) | 经过校验的扩展名 |
| `size_bytes` | BIGINT | 文件字节数 |
| `sha256` | VARCHAR(64) | 文件内容哈希 |
| `extracted_text` | TEXT | 解析后的原始文本 |
| `parser_name` | VARCHAR(100) | 实际使用的解析器 |
| `page_count` | INTEGER | PDF页数，其他格式可空 |
| `character_count` | INTEGER | 解析文本字符数 |
| `source_map` | JSONB | 解析文本字符范围到页码、工作表、行号或标题路径的映射 |
| `source_url` | VARCHAR(2048) | 网页摄取的最终公开URL；普通文件为空 |
| `source_fetched_at` | TIMESTAMPTZ | 网页HTML快照的抓取时间；普通文件为空 |
| `created_at` | TIMESTAMPTZ | 版本创建时间 |

## ingestion_jobs

记录异步文档解析和索引的执行现场。API只创建任务并投递，Celery Worker负责更新进度和最终状态。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | UUID | 任务唯一标识 |
| `document_version_id` | UUID | 一对一关联文档版本 |
| `status` | VARCHAR(20) | `PENDING/RUNNING/COMPLETED/FAILED` |
| `error_code` | VARCHAR(100) | 稳定的结构化错误代码 |
| `error_message` | VARCHAR(1000) | 不包含密钥的错误说明 |
| `celery_task_id` | VARCHAR(255) | Broker任务ID，用于关联异步执行 |
| `stage` | VARCHAR(50) | `QUEUED/PARSING/INDEXING/RETRYING/COMPLETED/FAILED` |
| `progress_percent` | INTEGER | 0到100的粗粒度阶段进度 |
| `attempt_count` | INTEGER | Worker实际开始处理的次数 |
| `retryable` | BOOLEAN | 最近错误是否属于可自动重试类型 |
| `started_at` | TIMESTAMPTZ | 解析开始时间 |
| `completed_at` | TIMESTAMPTZ | 完成或失败时间 |
| `created_at` | TIMESTAMPTZ | 任务创建时间 |
| `updated_at` | TIMESTAMPTZ | 状态更新时间 |

级联关系：

```text
knowledge_bases
├── knowledge_base_members ── users
├── documents
│   └── document_versions
│       ├── ingestion_jobs
│       └── document_chunks
│   └── document_permissions ── users
└── conversations ── users
    └── messages
        ├── message_citations
        └── model_call_logs
```

## document_chunks

保存来源可追踪的文本分块和固定1024维Embedding，是基础向量检索的核心表。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | UUID | 分块唯一标识 |
| `document_version_id` | UUID | 所属不可变文档版本 |
| `chunk_index` | INTEGER | 版本内部顺序，从0开始 |
| `content` | TEXT | 分块文本 |
| `search_tokens` | TEXT | 中英文确定性词元，用于PostgreSQL全文检索 |
| `start_char` / `end_char` | INTEGER | 在完整解析文本中的半开字符范围 |
| `character_count` | INTEGER | 字符数 |
| `estimated_token_count` | INTEGER | 按字符估算的Token数量，不用于计费 |
| `page_start` / `page_end` | INTEGER | PDF来源页码范围 |
| `heading_path` | JSONB | Markdown或DOCX标题层级 |
| `embedding` | VECTOR(1024) | 分块向量 |
| `embedding_model` | VARCHAR(200) | 生成向量的模型标识 |
| `created_at` | TIMESTAMPTZ | 索引创建时间 |

索引：

- `document_version_id`使用B-tree索引。
- `embedding`使用HNSW和`vector_cosine_ops`索引。
- `to_tsvector('simple', search_tokens)`使用GIN表达式索引。
- `document_version_id + chunk_index`使用唯一约束，保证幂等重建。

## conversations与messages

`conversations`将一组连续问答限制在同一个知识库内；`messages`保存不可变的用户问题和
助手回答。拒答不是异常，而是一条带`is_refusal`及结构化`refusal_reason`的助手消息。

| 表/字段 | 类型 | 说明 |
|---|---|---|
| `conversations.id` | UUID | 会话主键 |
| `conversations.knowledge_base_id` | UUID | 所属知识库，删除知识库时级联删除 |
| `conversations.user_id` | UUID | 会话所有者；用户删除后置空，旧会话不自动转交 |
| `conversations.title` | VARCHAR(200) | 默认取首个问题的前200字符 |
| `messages.conversation_id` | UUID | 所属会话 |
| `messages.role` | VARCHAR(20) | `USER`或`ASSISTANT` |
| `messages.turn_index` | INTEGER | 会话内轮次号，同轮用户消息和助手消息共享 |
| `messages.content` | TEXT | 问题、回答或拒答文案 |
| `messages.raw_model_content` | TEXT | 可空；最终回答被拒答或确定性引用对齐修改时，保存原始模型正文供审计 |
| `messages.citation_alignment_applied` | BOOLEAN | 是否对单引用执行过确定性证据对齐 |
| `messages.retrieval_query` | TEXT | 用户原问题改写后实际用于检索的查询；助手消息为空 |
| `messages.is_refusal` | BOOLEAN | 是否为系统拒答 |
| `messages.refusal_reason` | VARCHAR(100) | 可统计的拒答原因代码 |
| `messages.retrieval_mode` | VARCHAR(30) | 助手回答实际使用的检索模式 |
| `messages.rerank_model` | VARCHAR(200) | 可空的Rerank模型快照 |

`conversation_id + turn_index + role`具有唯一约束。继续已有会话时先锁定会话行再分配轮次，
避免并发问题获得相同轮次；查询时按轮次及角色排序，不依赖数据库时间戳精度。
`raw_model_content`不会替代对外答案：`content`始终保存最终生效内容；当两者不同时，API同时返回
原始答案和`citation_alignment_applied`，使评测与人工复核可以区分模型原生输出和系统后处理结果。
新会话必须记录当前用户ID；继续会话和查询历史都同时校验知识库与用户，其他成员只能得到404。

## message_citations

每条有效助手回答只保存实际引用的来源。除可空的`document_chunk_id`外，其余来源信息均为
生成时快照；原文档删除后外键置空，历史答案仍保留当时看到的证据，便于审计。

核心字段包括`source_index`、文档及版本ID、文档名、引用正文、页码、标题路径和字符范围，
以及向量分数/排名、关键词分数/排名、RRF分数和Rerank分数。
`message_id + source_index`唯一，避免同一回答重复保存来源编号。

## model_call_logs

记录一次LLM请求的Provider、模型、用途、成功/失败状态、输入/输出/总Token、耗时、请求ID、
估算成本及币种。`purpose`区分`QUERY_REWRITE`和`ANSWER_GENERATION`：成功的查询改写调用关联
用户消息，成功的回答生成调用关联助手消息。回答生成在落库前失败时还没有助手消息，因此失败日志
只关联会话。失败调用保留结构化错误，但不保存远程服务的内部响应正文或密钥。检索阈值提前拒答
不会调用回答模型，因此对应助手消息没有`ANSWER_GENERATION`日志。
