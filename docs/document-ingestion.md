# 文档摄取设计

## 目标

把用户上传的不可变原文件转换为可追踪的解析文本，为后续清洗、分块、Embedding和索引构建提供输入。

## 当前数据流

```text
上传multipart文件，或提交公开网页URL
→ 校验知识库
→ 网页执行URL、DNS、重定向、类型、大小和超时安全检查并取得HTML快照
→ 清理展示文件名并校验扩展名
→ 流式写入临时文件，同时统计大小和SHA-256
→ 校验PDF签名、HTML标记或DOCX/XLSX内部结构及压缩安全
→ 原子移动到版本化存储路径
→ 创建文档、版本和PENDING/QUEUED摄取任务记录
→ API向Redis Broker投递Celery任务并立即返回
→ Worker在线程池执行格式解析器
→ 保存文本、解析器、页数、字符数和来源映射
→ 分块、Embedding并写入pgvector
→ 更新文档及任务状态并递增知识库缓存版本
```

## 存储路径

```text
storage/uploads/
└── {knowledge_base_id}/
    └── {document_id}/
        └── v{version_number}/
            └── source.{extension}
```

磁盘路径不包含用户提交的目录和文件名，因此`../../`等路径穿越内容无法决定实际写入位置。写入前还会验证最终绝对路径仍位于配置的存储根目录。

## 状态模型

正常流程：

```text
Document: UPLOADED → PROCESSING → READY
Job:      PENDING  → RUNNING    → COMPLETED
```

任务阶段和进度：

```text
QUEUED/0% → PARSING/10% → INDEXING/40% → COMPLETED/100%
```

只有Embedding和索引类暂时性错误会进入`RETRYING`，默认最多自动重试2次并使用指数退避。
格式损坏、空文档等确定性解析错误直接进入`FAILED`。每次执行都会增加`attempt_count`，完成任务
再次投递时直接返回已有结果；Worker通过数据库行锁避免并发重复处理同一任务。

解析失败：

```text
Document: UPLOADED → PROCESSING → FAILED
Job:      PENDING  → RUNNING    → FAILED
```

失败不会覆盖或删除原始文件，任务会保存结构化错误代码。队列不可用时已经保存的任务标记为
`TASK_QUEUE_UNAVAILABLE`并返回`job_id`，用户可以通过`POST /api/v1/ingestion-jobs/{id}/retry`
恢复。格式或大小在存储前校验失败时不会创建数据库任务。

## 格式解析与来源位置

- PDF按页提取，`source_map`保留页码。
- DOCX提取段落和表格，标题样式转换为标题路径。
- Markdown按标题层级和段落建立来源范围。
- XLSX以只读模式逐行解析，文本包含`工作表`、`单元格坐标=值`，标题路径保存工作表名和行号。
- HTML删除`script/style/nav/footer/aside/form`等噪声，提取标题、段落、列表、代码块和表格行。
- 网页HTML作为不可变文件快照进入相同解析链路，版本额外保存最终URL与抓取时间。

XLSX公式只作为文本保存，不会计算或执行；外部链接不会被加载。`.xls`旧二进制格式当前不支持。

## 网页安全策略

- 只允许`http`和`https`，且仅允许标准80/443端口；URL不能携带用户名或密码。
- 请求前解析全部DNS地址，只要包含非公网地址就拒绝。
- 不自动跟随重定向；每个`Location`先重新执行相同校验，默认最多3次。
- 只接受`text/html`和`application/xhtml+xml`，默认超时15秒、最大响应5 MB。
- 不读取远程错误正文，也不执行页面JavaScript。
- 当前校验可以阻止常见SSRF入口，但应用层DNS检查无法完全消除DNS重绑定；生产环境仍应配合
  出站防火墙或网络代理白名单。

## 当前边界

- 文件保存和网页HTML快照抓取仍发生在请求内；解析、Embedding和索引已由Celery Worker异步执行。
- 扫描PDF暂不执行OCR，无法提取文本时返回`EMPTY_DOCUMENT`。
- DOCX没有可靠页码信息，因此`page_count`为空。
- XLSX不处理图表、图片、宏和公式计算结果；扫描PDF仍需后续OCR。
- 网页只支持无需登录的服务端HTML，不支持SPA浏览器渲染、验证码或登录态页面。
- 新版本上传、对象存储和OCR尚未实现；当前文件系统存储要求API与Worker挂载同一个`storage`目录。
