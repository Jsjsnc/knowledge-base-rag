# 向量索引与检索设计

## 当前目标

把已经解析的文档转换为带来源位置的向量分块，并提供可替换模型的基础Top K向量检索。当前阶段尚未包含关键词检索、Rerank或答案生成。

## 来源映射

解析器除了输出完整文本，还会保存不重复正文的来源范围：

```json
{
  "start_char": 0,
  "end_char": 120,
  "page_number": 1,
  "heading_path": ["住宿标准"]
}
```

PDF以页面为来源单元；Markdown和DOCX尽可能记录标题层级。分块与这些范围求交后得到页码和标题路径，为后续答案引用提供依据。

## 分块策略

`BoundaryAwareChunker`使用固定最大长度和重叠，但会优先在以下自然边界截断：

```text
空行 → 换行 → 中文句号/感叹号/问号 → 英文句点 → 空格
```

分块始终保存原文的`start_char`和`end_char`，没有通过重新搜索文本猜测位置。默认参数为800字符和120字符重叠，后续评测会比较不同配置。

## Embedding Provider

所有Provider实现统一协议：

```text
model_name
dimension
embed_documents(texts)
embed_query(text)
```

已实现：

- `local_hash`：本地词法特征哈希，用于无密钥测试，不代表语义效果。
- `openai_compatible`：调用`/embeddings`接口，支持批量输入、鉴权、超时、结果排序和维度校验。

数据库固定使用1024维向量。模型可以替换，但新模型必须输出1024维；改变维度需要数据库迁移并重建全部向量索引。

## 向量检索

查询流程：

```text
用户问题
→ 当前Provider生成查询向量
→ 过滤知识库及Embedding模型
→ pgvector余弦距离排序
→ HNSW近似最近邻索引
→ 返回Top K分块和来源信息
```

响应包含相似度、文档及版本ID、原始文件名、正文、字符范围、PDF页码和标题路径。当前分数计算为`1 - cosine_distance`。

## 当前边界

- 只有向量检索，尚未加入PostgreSQL全文检索、RRF和Rerank。
- 本地Hash Provider偏向词面重合，不能用于语义检索质量评测。
- 文档上传期间同步完成Embedding，真实远程模型可能增加响应时间。
- 模型切换后尚未提供单独的批量重建索引任务。
