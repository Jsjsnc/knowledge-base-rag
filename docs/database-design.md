# 数据库设计

本文档随Alembic迁移持续更新，描述已经实现的数据库结构，不提前记录尚未落地的表。

## knowledge_bases

知识库是文档、索引和问答会话的逻辑边界。当前阶段先实现单用户模式，权限模型将在后续阶段加入。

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

## documents

表示一个逻辑文档。原文件发生更新时新增`document_versions`记录，不覆盖历史版本。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | UUID | 主键 | 文档唯一标识 |
| `knowledge_base_id` | UUID | 外键、索引 | 所属知识库 |
| `display_name` | VARCHAR(255) | 非空 | 安全处理后的展示文件名 |
| `status` | VARCHAR(20) | 非空、索引 | `UPLOADED/PROCESSING/READY/FAILED` |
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
| `created_at` | TIMESTAMPTZ | 版本创建时间 |

## ingestion_jobs

记录文档解析执行现场。当前MVP在上传请求中同步完成解析，后续切换到Celery时保持同一状态模型。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | UUID | 任务唯一标识 |
| `document_version_id` | UUID | 一对一关联文档版本 |
| `status` | VARCHAR(20) | `PENDING/RUNNING/COMPLETED/FAILED` |
| `error_code` | VARCHAR(100) | 稳定的结构化错误代码 |
| `error_message` | VARCHAR(1000) | 不包含密钥的错误说明 |
| `started_at` | TIMESTAMPTZ | 解析开始时间 |
| `completed_at` | TIMESTAMPTZ | 完成或失败时间 |
| `created_at` | TIMESTAMPTZ | 任务创建时间 |
| `updated_at` | TIMESTAMPTZ | 状态更新时间 |

级联关系：

```text
knowledge_bases
└── documents
    └── document_versions
        ├── ingestion_jobs
        └── document_chunks
```

## document_chunks

保存来源可追踪的文本分块和固定1024维Embedding，是基础向量检索的核心表。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | UUID | 分块唯一标识 |
| `document_version_id` | UUID | 所属不可变文档版本 |
| `chunk_index` | INTEGER | 版本内部顺序，从0开始 |
| `content` | TEXT | 分块文本 |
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
- `document_version_id + chunk_index`使用唯一约束，保证幂等重建。
