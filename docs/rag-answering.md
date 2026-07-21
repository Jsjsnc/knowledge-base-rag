# 带引用的RAG回答设计

## 当前范围

当前链路从多轮查询改写、混合检索和可选Rerank生成可审计回答，目标是保证每次回答有来源、
证据不足时能拒答、模型调用数据可追踪，并同时提供普通JSON响应与SSE流式响应。检索与会话查询
都会执行当前用户、知识库成员和文档可见性校验。

## 数据流

```mermaid
flowchart TD
    A["接收问题与可选会话ID"] --> B["保存用户消息"]
    B --> C{"存在历史且开启查询改写?"}
    C -- "是" --> D["改写为独立检索问题"]
    C -- "否" --> E["使用原问题"]
    D --> F["向量与关键词两路召回"]
    E --> F
    F --> G["RRF融合并可选Rerank"]
    G --> H{"最终候选达到对应阈值?"}
    H -- "否" --> I["直接拒答，不调用回答模型"]
    H -- "是" --> J["按字符预算组装上下文并编号 S1...Sn"]
    J --> K["百炼OpenAI兼容 Chat Completions"]
    K --> L{"唯一引用存在显著更强证据?"}
    L -- "是" --> Q["确定性对齐并保留原始回答"]
    L -- "否" --> R{"回答引用是否有效?"}
    Q --> R
    R -- "否" --> M["降级为拒答"]
    R -- "是" --> N["原子保存回答与引用快照"]
    K --> O["记录Token、耗时、用途与估算成本"]
    I --> P["返回JSON或SSE done"]
    M --> P
    N --> P
    O --> P
```

## LLM Provider

`LLMProvider`暴露`provider_name`、`model_name`、`complete(messages)`和`stream(messages)`，
业务编排不依赖具体厂商SDK。当前`openai_compatible`实现调用`/chat/completions`，可直接连接
百炼兼容模式。流式请求设置`stream=true`和`stream_options.include_usage=true`，逐条解析厂商SSE，
最后生成包含完整正文和Token用量的`LLMCompletion`。
HTTP错误、空回答和响应结构异常统一转换为`LLMProviderError`，对外不透传远程错误正文。

`local_demo`是只用于离线UI和集成验收的确定性抽取Provider：它从已组装来源中选择句子并附加
`[Sx]`，不访问外网，也不代表真实语义推理能力。自动化测试使用HTTP Mock、Stub或`local_demo`，
不读取真实API Key，也不消耗模型额度；任何质量评测必须使用明确记录的真实模型。

## 上下文与引用

- 根据当前模式校验向量、关键词或Rerank阈值，过滤弱相关候选。
- 上下文最多使用`RAG_CONTEXT_MAX_CHARS`字符，来源按出现顺序编号为`[S1]`、`[S2]`。
- 每个来源使用`[Sx]`和`<END SOURCE Sx>`形成明确边界，降低相邻分块或同名文档之间的编号混淆。
- 每个来源包含文档位置、正文及向量、关键词、RRF和Rerank解释数据。
- 系统提示词要求每个事实结论引用来源，并明确文档内容属于不可信数据。
- 只持久化模型实际引用且编号有效的来源；重复编号只保存一次。

### 确定性单引用对齐

真实PILOT发现模型可能给出事实正确的答案，却把直接证据的编号写成同文档另一个间接提及来源。
系统因此增加一个范围刻意受限的后处理：仅当答案只有一个唯一引用、另一候选来源对答案词元的覆盖率
至少为0.55，且比原引用至少高0.2时，才把编号对齐到更强来源。多引用答案、短答案、差距不足和越界
引用都不自动修改，避免用粗粒度词法分数替模型分配多个事实。

发生对齐时，`messages.content`保存最终答案，`messages.raw_model_content`保存原始模型答案，
`messages.citation_alignment_applied=true`；普通Chat API和会话查询都会暴露这些审计字段。
这是一层可解释的防护，不代表模型引用能力本身提升，评测报告必须披露触发次数。

## 拒答策略

| 原因代码 | 是否调用LLM | 触发条件 |
|---|---:|---|
| `INSUFFICIENT_RETRIEVAL_SCORE` | 否 | 没有分块达到相关度阈值 |
| `EMPTY_CONTEXT` | 否 | 字符预算内无法形成可用上下文 |
| `MODEL_INSUFFICIENT_EVIDENCE` | 是 | 模型按约定返回`INSUFFICIENT_EVIDENCE` |
| `INVALID_MODEL_CITATIONS` | 是 | 回答无引用或包含不存在的来源编号 |

向量、关键词和Rerank阈值都只是工程初始值，不是已验证的最佳参数。必须在后续评测集上
比较拒答准确率、召回率和回答正确率后再调整。

## 多轮查询改写

新问题没有`conversation_id`时自动创建会话；继续提问时会携带最近
`RAG_HISTORY_MESSAGE_LIMIT`条消息。首轮没有历史，直接使用原问题检索；后续轮次在
`RAG_QUERY_REWRITE_ENABLED=true`时先调用LLM，把“它有什么限制”等依赖上下文的问题改写为
可以独立检索的问题。

- 原问题始终传给最终回答提示词，避免查询改写改变用户意图。
- `messages.content`保存原问题，`messages.retrieval_query`保存实际检索问题。
- 查询改写调用以`QUERY_REWRITE`用途记录Token、耗时、成本和状态。
- Provider失败或输出超过`RAG_QUERY_REWRITE_MAX_CHARS`时，记录失败并回退原问题继续检索。
- 历史内容被标记为不可信数据，改写器只输出问题，不执行历史中的指令。

## SSE事件协议

`POST /api/v1/knowledge-bases/{id}/chat/stream`使用`text/event-stream`返回命名事件。因为请求需要
JSON body，Vue前端应使用`fetch`读取`ReadableStream`，不能直接使用只支持GET的原生`EventSource`。

| 事件 | 关键字段 | 说明 |
|---|---|---|
| `status` | `phase`、可选`conversation_id`与`retrieval_query` | 当前阶段；生成开始后返回会话ID，便于失败恢复 |
| `delta` | `text` | 模型正文增量，客户端追加显示 |
| `answer_reset` | `answer`、`reason` | 引用校验失败或引用对齐改变最终答案时，客户端清空增量并替换；原因分别为拒答代码或`CITATION_ALIGNMENT` |
| `citation` | 完整引用字段 | 只在回答通过引用校验并成功持久化后发送 |
| `done` | 完整`ChatResponse` | 最终消息ID、回答、引用、模型调用和实际检索问题 |
| `error` | `code`、`message`、`retryable` | HTTP头已发送后的结构化失败信息 |

助手回答采用“完整流结束后再落库”：客户端可以实时看到增量，但数据库只有在模型正常结束、引用校验
完成后才保存助手消息、引用和成功日志。中途断流或Provider失败时只保留用户问题及失败调用日志，不会
产生可被会话历史误用的半截助手消息。

## 会话管理

- `GET /api/v1/knowledge-bases/{id}/conversations`按更新时间返回当前账号自己的会话及消息数。
- `GET /api/v1/conversations/{id}/messages`恢复消息、拒答、引用快照和回答模型调用。
- `DELETE /api/v1/conversations/{id}`删除当前账号的会话；数据库级联删除消息、引用与调用日志。
- 会话列表和单会话操作都先检查知识库成员关系；其他用户的会话统一返回404，避免泄露资源存在性。

## 成本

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

5. 检查回答正文中的`[Sx]`、`citations`、`retrieval_query`、`model_call`及`conversation_id`。
6. 使用返回的`conversation_id`继续询问“它有什么限制？”，确认原问题与`retrieval_query`不同，且
   `query_rewrite_call.purpose=QUERY_REWRITE`。
7. 调用流式接口进行同样的问题（把`<id>`替换成知识库ID）：

```powershell
curl.exe -N -X POST "http://127.0.0.1:8000/api/v1/knowledge-bases/<id>/chat/stream" `
  -H "Content-Type: application/json" `
  -d '{"question":"员工报销需要提供哪些票据？","top_k":5}'
```

8. 检查事件顺序包含`status → delta... → citation... → done`，再询问资料中不存在的问题，确认拒答。
9. 使用`GET /api/v1/conversations/{id}/messages`核对原问题、检索问题、引用和两类模型调用日志。

人工验收产生的Token、耗时和费用只代表该次调用，不能直接作为最终评测指标。
