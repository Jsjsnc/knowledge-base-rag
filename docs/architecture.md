# 系统架构与关键流程

本文给出 Knowledge Base RAG 当前可运行版本的工程视图。图中的组件、数据表和流程均对应仓库中的
实际实现，不表示尚未落地的规划功能。

## 总体架构

```mermaid
flowchart LR
    user["用户浏览器"]

    subgraph edge["展示与接入层"]
        nginx["Nginx<br/>静态资源 · 同源反向代理 · SSE"]
        vue["Vue 3 + TypeScript<br/>知识库 · 检索 · 问答 · 评测工作台"]
    end

    subgraph application["Python 应用层"]
        api["FastAPI<br/>JWT · RBAC · REST · SSE"]
        worker["Celery Worker<br/>解析 · 分块 · Embedding · 索引"]
        providers["统一 Provider 接口<br/>LLM · Embedding · Rerank"]
    end

    subgraph data["数据与任务层"]
        postgres[("PostgreSQL 16<br/>业务数据 · 全文检索")]
        vector[("pgvector<br/>HNSW 向量索引")]
        redis[("Redis<br/>检索缓存 · Broker · Result Backend")]
        storage[("共享上传卷<br/>不可变原文件")]
        reports[("只读评测产物<br/>配置 · 原始结果 · 报告")]
    end

    subgraph external["可替换模型服务"]
        modelApi["百炼或其他兼容服务<br/>不绑定单一模型厂商"]
    end

    user --> nginx
    nginx --> vue
    vue -->|"/api/v1 · SSE"| nginx
    nginx --> api
    api --> postgres
    postgres --- vector
    api --> redis
    api --> storage
    api --> reports
    api -->|"投递摄取任务"| redis
    redis -->|"Celery 消费"| worker
    worker --> postgres
    worker --> storage
    api --> providers
    worker --> providers
    providers --> modelApi
```

边界说明：Nginx是唯一公开入口；PostgreSQL和Redis默认只绑定本机回环地址。API负责鉴权、权限过滤、
查询与回答，耗时摄取交给Worker。模型接入通过Provider协议隔离，本地确定性Provider只用于测试与
离线演示，正式效果数据使用真实模型并保留原始运行证据。

## RAG 数据流

```mermaid
flowchart TB
    subgraph ingest["文档摄取与索引构建"]
        upload["上传 PDF · DOCX · XLSX · Markdown · HTML<br/>或抓取公开网页"]
        validate["文件类型、签名、大小与网页安全校验"]
        immutable["保存不可变原文件、SHA-256与版本记录"]
        enqueue["创建可审计摄取任务并投递 Celery"]
        parse["结构化解析与文本清洗<br/>保留页码、标题路径和字符区间"]
        chunk["自然边界分块<br/>正式默认 300 字符 + 45 字符重叠"]
        embed["生成 1024 维 Embedding 与关键词词元"]
        index["写入 pgvector HNSW 与 PostgreSQL GIN 索引"]

        upload --> validate --> immutable --> enqueue --> parse --> chunk --> embed --> index
    end

    subgraph answer["权限感知的检索与回答"]
        question["原问题 + 当前用户 + 会话历史"]
        rewrite{"是否为后续轮次？"}
        rewritten["查询改写为独立问题<br/>失败时回退原问题并留痕"]
        access["按知识库角色与文档可见性过滤"]
        recall["向量 Top N + 关键词 Top N 并行召回"]
        rrf["RRF 融合"]
        rerank{"请求是否启用 Rerank？"}
        ranked["可选二阶段重排"]
        threshold{"候选是否达到相关度阈值？"}
        refusal["拒答，不调用回答模型"]
        context["上下文组装并编号为 S1…Sn"]
        generate["LLM 流式生成带 [Sx] 引用的回答"]
        citation{"引用编号有效且证据可追踪？"}
        repair["仅对满足严格条件的单引用错位<br/>执行确定性对齐并保留原答案"]
        persist["保存消息、引用快照、Token、耗时、成本与审计记录"]

        question --> rewrite
        rewrite -->|"是"| rewritten --> access
        rewrite -->|"否"| access
        access --> recall --> rrf --> rerank
        rerank -->|"是"| ranked --> threshold
        rerank -->|"否"| threshold
        threshold -->|"否"| refusal --> persist
        threshold -->|"是"| context --> generate --> citation
        citation -->|"无效"| refusal
        citation -->|"有效"| repair --> persist
    end

    index -. "索引就绪" .-> recall
```

正式评测表明，当前合成制度语料上的`hybrid`优于单路召回；`hybrid_rerank`没有提升Hit@1且显著
增加延迟和Token，因此默认链路停在RRF融合，Rerank保留为可选实验能力。

## 文档摄取的工程约束

摄取链路既处理用户上传的文件，也处理公开网页的HTML快照。API完成输入校验、不可变存储和任务创建后
立即返回，Celery Worker负责解析、分块、Embedding和索引，避免长耗时工作占用HTTP请求。

```text
上传文件或提交公开网页URL
→ 校验类型、签名、大小及网页目标
→ 流式保存并计算SHA-256
→ 写入版本化路径，创建文档版本和摄取任务
→ Redis Broker投递Celery任务
→ Worker解析并保留来源位置
→ 分块、Embedding、全文索引与向量索引
→ 更新文档状态、任务进度和知识库缓存版本
```

原文件使用服务端生成的路径，不使用客户端文件名决定磁盘位置，也不会覆盖已有版本：

```text
storage/uploads/{knowledge_base_id}/{document_id}/v{version_number}/source.{extension}
```

摄取状态保持两条可审计的记录：

```text
Document: UPLOADED → PROCESSING → READY
Job:      PENDING  → RUNNING    → COMPLETED
Stage:    QUEUED/0% → PARSING/10% → INDEXING/40% → COMPLETED/100%
```

暂时性Embedding或索引错误最多自动重试2次并使用指数退避；格式损坏、空文档等确定性错误直接失败。
每次执行增加`attempt_count`，Worker通过数据库行锁防止并发重复处理。Redis不可用时，已经持久化的任务
会保存`TASK_QUEUE_UNAVAILABLE`错误，用户可以从原任务重新投递；失败不会删除原文件或执行现场。

当前格式与来源位置处理如下：

- PDF按页解析并保留页码，扫描件暂不支持OCR。
- DOCX提取段落和表格，并将标题样式转换为标题路径。
- Markdown按标题层级和段落保留字符区间。
- XLSX以只读模式保存工作表、行号和单元格坐标，不执行公式或外部链接。
- HTML清除脚本、样式和导航等噪声，保留正文、列表、代码块与表格。
- 公开网页先保存不可变HTML快照，再复用HTML解析链路并记录最终URL、抓取时间和哈希。

网页抓取只允许HTTP/HTTPS的80和443端口；每次请求与重定向都会重新解析DNS并拒绝内网、回环、链路
本地和保留地址，同时限制响应类型、大小、超时和重定向次数。这能阻止常见SSRF入口，但应用层检查不能
完全消除DNS重绑定，生产环境仍需要出站防火墙或代理白名单。

当前不支持扫描PDF OCR、旧版`.xls`、宏、图表、需要登录或JavaScript渲染的网页。文件系统存储还要求
API与Worker挂载同一个`storage`卷；这些限制在接口错误和部署文档中显式说明，而不是包装成已完成功能。

## 核心数据关系

```mermaid
erDiagram
    USERS {
        uuid id PK
        varchar username UK
        varchar password_hash
        boolean is_active
    }
    KNOWLEDGE_BASES {
        uuid id PK
        varchar name UK
        varchar embedding_model
        int embedding_dimension
    }
    KNOWLEDGE_BASE_MEMBERS {
        uuid knowledge_base_id PK,FK
        uuid user_id PK,FK
        varchar role
    }
    DOCUMENTS {
        uuid id PK
        uuid knowledge_base_id FK
        varchar display_name
        varchar status
        varchar visibility
    }
    DOCUMENT_PERMISSIONS {
        uuid document_id PK,FK
        uuid user_id PK,FK
    }
    DOCUMENT_VERSIONS {
        uuid id PK
        uuid document_id FK
        int version_number
        varchar storage_path UK
        varchar sha256
        text extracted_text
    }
    INGESTION_JOBS {
        uuid id PK
        uuid document_version_id FK,UK
        varchar status
        varchar stage
        int progress_percent
        int attempt_count
    }
    DOCUMENT_CHUNKS {
        uuid id PK
        uuid document_version_id FK
        int chunk_index
        text content
        text search_tokens
        vector embedding
    }
    CONVERSATIONS {
        uuid id PK
        uuid knowledge_base_id FK
        uuid user_id FK
        varchar title
    }
    MESSAGES {
        uuid id PK
        uuid conversation_id FK
        varchar role
        int turn_index
        text content
        text retrieval_query
        boolean is_refusal
    }
    MESSAGE_CITATIONS {
        uuid id PK
        uuid message_id FK
        uuid document_chunk_id FK
        int source_index
        text content
        float score
    }
    MODEL_CALL_LOGS {
        uuid id PK
        uuid conversation_id FK
        uuid message_id FK
        varchar purpose
        varchar status
        int total_tokens
        int latency_ms
        decimal estimated_cost
    }

    USERS ||--o{ KNOWLEDGE_BASE_MEMBERS : joins
    KNOWLEDGE_BASES ||--o{ KNOWLEDGE_BASE_MEMBERS : grants
    KNOWLEDGE_BASES ||--o{ DOCUMENTS : contains
    USERS ||--o{ DOCUMENT_PERMISSIONS : receives
    DOCUMENTS ||--o{ DOCUMENT_PERMISSIONS : restricts
    DOCUMENTS ||--|{ DOCUMENT_VERSIONS : versions
    DOCUMENT_VERSIONS ||--|| INGESTION_JOBS : tracks
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : splits
    USERS o|--o{ CONVERSATIONS : owns
    KNOWLEDGE_BASES ||--o{ CONVERSATIONS : scopes
    CONVERSATIONS ||--|{ MESSAGES : contains
    MESSAGES ||--o{ MESSAGE_CITATIONS : cites
    DOCUMENT_CHUNKS o|--o{ MESSAGE_CITATIONS : snapshots
    CONVERSATIONS ||--o{ MODEL_CALL_LOGS : audits
    MESSAGES o|--o{ MODEL_CALL_LOGS : produces
```

`document_versions`与`message_citations`保留历史快照：重新上传不会覆盖旧文件；原文之后被删除时，已生成
回答仍保留当时使用的引用正文、位置、排名与分数，便于审计。

## Docker Compose 启动时序

```mermaid
sequenceDiagram
    actor Operator as 操作者
    participant Compose as Docker Compose
    participant PG as PostgreSQL
    participant Redis as Redis
    participant Migrate as Alembic migrate
    participant API as FastAPI
    participant Worker as Celery Worker
    participant Web as Vue + Nginx

    Operator->>Compose: docker compose up -d --build
    par 启动基础设施
        Compose->>PG: 启动并等待 pg_isready
    and
        Compose->>Redis: 启动并等待 PONG
    end
    PG-->>Compose: healthy
    Redis-->>Compose: healthy
    Compose->>Migrate: alembic upgrade head
    Migrate-->>Compose: Exited (0)
    par 启动应用服务
        Compose->>API: 启动并检查 /health/ready
    and
        Compose->>Worker: 启动并执行 celery inspect ping
    end
    API-->>Compose: healthy
    Worker-->>Compose: healthy
    Compose->>Web: 最后启动 Nginx
    Web-->>Compose: /healthz 返回成功
    Compose-->>Operator: 六服务达到预期状态
```

`migrate`正常退出不是故障；它是一次性任务。前端等待API健康后才启动，避免页面已开放但后端尚未完成
迁移。具体命令、端口、卷和排错方式见[Docker Compose部署说明](deployment.md)。
