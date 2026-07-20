# 带引用的RAG回答设计

## 当前范围

当前链路从混合检索和Rerank生成可审计回答，目标是保证每次回答有来源、证据不足时能
拒答、模型调用数据可追踪。查询改写、流式输出和权限过滤尚未包含在当前阶段。

## 数据流

```mermaid
flowchart TD
    A["接收问题与可选会话ID"] --> B["保存用户消息"]
    B --> C["向量与关键词两路召回"]
    C --> D["RRF融合并可选Rerank"]
    D --> E{"最终候选达到对应阈值?"}
    E -- "否" --> F["直接拒答，不调用LLM"]
    E -- "是" --> G["按字符预算组装上下文并编号 S1...Sn"]
    G --> H["百炼OpenAI兼容 Chat Completions"]
    H --> I{"回答引用是否有效?"}
    I -- "否" --> J["降级为拒答"]
    I -- "是" --> K["保存回答与引用快照"]
    H --> L["记录Token、耗时、请求ID与估算成本"]
    F --> M["返回ChatResponse"]
    J --> M
    K --> M
    L --> M
```

## LLM Provider

`LLMProvider`暴露`provider_name`、`model_name`和`complete(messages)`，业务编排不依赖具体
厂商SDK。当前`openai_compatible`实现调用`/chat/completions`，可直接连接百炼兼容模式。
HTTP错误、空回答和响应结构异常统一转换为`LLMProviderError`，对外不透传远程错误正文。

自动化测试使用HTTP Mock和确定性Stub Provider，不读取真实API Key，也不消耗模型额度。

## 上下文与引用

- 根据当前模式校验向量、关键词或Rerank阈值，过滤弱相关候选。
- 上下文最多使用`RAG_CONTEXT_MAX_CHARS`字符，来源按出现顺序编号为`[S1]`、`[S2]`。
- 每个来源包含文档位置、正文及向量、关键词、RRF和Rerank解释数据。
- 系统提示词要求每个事实结论引用来源，并明确文档内容属于不可信数据。
- 只持久化模型实际引用且编号有效的来源；重复编号只保存一次。

## 拒答策略

| 原因代码 | 是否调用LLM | 触发条件 |
|---|---:|---|
| `INSUFFICIENT_RETRIEVAL_SCORE` | 否 | 没有分块达到相关度阈值 |
| `EMPTY_CONTEXT` | 否 | 字符预算内无法形成可用上下文 |
| `MODEL_INSUFFICIENT_EVIDENCE` | 是 | 模型按约定返回`INSUFFICIENT_EVIDENCE` |
| `INVALID_MODEL_CITATIONS` | 是 | 回答无引用或包含不存在的来源编号 |

向量、关键词和Rerank阈值都只是工程初始值，不是已验证的最佳参数。必须在后续评测集上
比较拒答准确率、召回率和回答正确率后再调整。

## 会话与成本

新问题没有`conversation_id`时自动创建会话；继续提问时会携带最近
`RAG_HISTORY_MESSAGE_LIMIT`条消息参与回答生成。当前检索仍直接使用本轮原问题，指代消解和
查询改写尚未实现。

模型调用成本按下式估算：

```text
(输入Token × 输入单价 + 输出Token × 输出单价) / 1,000,000
```

单价和币种必须通过环境变量配置，默认单价为0，防止把过期厂商价格硬编码进项目。

## Swagger人工验收

1. 执行`python -m alembic upgrade head`并重启Uvicorn，使新配置生效。
2. 确认`.env`中的LLM、Embedding和Rerank使用百炼地址、模型与本地密钥。
3. 新建知识库并上传公开或合成文档。旧`local_hash`索引不能和百炼Embedding混用。
4. 调用`POST /api/v1/knowledge-bases/{id}/chat`：

```json
{
  "question": "员工报销需要提供哪些票据？",
  "top_k": 5
}
```

5. 检查回答正文中的`[Sx]`、`citations`、`model_call`及`conversation_id`。
6. 使用返回的`conversation_id`调用`GET /api/v1/conversations/{id}/messages`。
7. 再询问一个资料中不存在的问题，确认`refused=true`且记录了拒答原因。

人工验收产生的Token、耗时和费用只代表该次调用，不能直接作为最终评测指标。
