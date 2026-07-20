# 文档摄取设计

## 目标

把用户上传的不可变原文件转换为可追踪的解析文本，为后续清洗、分块、Embedding和索引构建提供输入。

## 当前数据流

```text
上传multipart文件
→ 校验知识库
→ 清理展示文件名并校验扩展名
→ 流式写入临时文件，同时统计大小和SHA-256
→ 校验PDF签名或DOCX内部结构
→ 原子移动到版本化存储路径
→ 创建文档、版本和摄取任务记录
→ 在线程池执行格式解析器
→ 保存文本、解析器、页数、字符数和来源映射
→ 分块、Embedding并写入pgvector
→ 更新文档及任务状态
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

解析失败：

```text
Document: UPLOADED → PROCESSING → FAILED
Job:      PENDING  → RUNNING    → FAILED
```

失败不会覆盖或删除原始文件，任务会保存结构化错误代码。格式或大小在存储前校验失败时不会创建数据库任务。

## 当前边界

- 解析在上传请求中完成，已使用线程池避免阻塞事件循环，但长文档仍会增加请求时间。
- 扫描PDF暂不执行OCR，无法提取文本时返回`EMPTY_DOCUMENT`。
- DOCX没有可靠页码信息，因此`page_count`为空。
- Excel和网页摄取将在后续增强阶段实现。
- 新版本上传、对象存储和Celery异步处理尚未实现。
