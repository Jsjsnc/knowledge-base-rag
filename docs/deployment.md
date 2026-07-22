# Docker Compose 部署说明

## 部署目标

项目使用单个Docker Compose编排六类职责，保持作品集部署简单且接近真实业务结构：

| 服务 | 职责 | 对外暴露 |
|---|---|---|
| `postgres` | 业务数据、全文检索与pgvector | 仅本机`${POSTGRES_PORT}` |
| `redis` | 检索缓存、Celery Broker与任务结果 | 仅本机`${REDIS_PORT}` |
| `migrate` | 启动前执行Alembic迁移 | 不暴露，成功后退出0 |
| `api` | FastAPI业务与RAG接口 | 仅Compose内部8000 |
| `worker` | Celery异步文档摄取 | 不暴露 |
| `frontend` | Vue静态资源与Nginx同源网关 | `${FRONTEND_PORT}`，默认8080 |

浏览器只需要访问Nginx。`/api/`代理到FastAPI，`/docs`、`/redoc`和`/openapi.json`用于接口文档，
其他未知路径回退到`index.html`，因此刷新Vue Router深链接不会返回404。SSE代理关闭缓冲并把读写超时
设为120秒；上传大小在Nginx层限制为25 MB，后端仍保留自己的20 MB业务限制。

## 首次启动

环境要求：Docker Desktop或Docker Engine，且支持Docker Compose v2。

```powershell
Copy-Item .env.example .env
```

至少修改`.env`中的`POSTGRES_PASSWORD`和`JWT_SECRET`。若使用百炼真实能力，还需要填写
`LLM_API_KEY`与`EMBEDDING_API_KEY`，并核对模型名称和Endpoint。只验收离线工程链路时可以设置：

```env
LLM_PROVIDER=local_demo
EMBEDDING_PROVIDER=local_hash
RERANK_PROVIDER=local_overlap
```

三个本地Provider不访问外网，也不产生模型费用，但不具备真实语义质量，不能用于项目效果指标。

从仓库根目录启动：

```powershell
docker compose up -d --build
docker compose ps -a
```

`migrate`显示`Exited (0)`是预期状态；其余五个常驻服务应为`Up`，带健康检查的服务随后变为
`healthy`。首次构建需要下载Python、Node、Nginx基础镜像以及项目依赖，耗时取决于网络和缓存。

启动后可访问：

- 产品界面：<http://127.0.0.1:8080>
- Swagger UI：<http://127.0.0.1:8080/docs>
- ReDoc：<http://127.0.0.1:8080/redoc>
- 同源就绪检查：<http://127.0.0.1:8080/api/v1/health/ready>

如需修改入口端口，在`.env`中设置`FRONTEND_PORT`。PostgreSQL和Redis只绑定`127.0.0.1`，用于本机
调试；API不直接映射宿主机端口，避免绕过Nginx的统一入口。

## 更新与停止

代码更新后重新构建应用镜像：

```powershell
docker compose up -d --build
```

查看状态和日志：

```powershell
docker compose ps -a
docker compose logs -f api worker frontend
```

停止并删除容器与网络，但保留数据：

```powershell
docker compose down
```

PostgreSQL、Redis和上传文件分别保存在`postgres_data`、`redis_data`和`storage_data`命名卷中。
不要随意执行`docker compose down -v`；该命令会删除这三个卷及其中数据。

## 安全与生产边界

- FastAPI和Celery以非root用户`app`运行；评测结果以只读目录挂载到API容器。
- `.env`、上传文件、虚拟环境和前端依赖不会进入Git或Docker构建上下文。
- 当前Nginx只提供HTTP，适合本地与面试演示。公网部署必须在云负载均衡或反向代理层配置HTTPS、
  域名、访问日志轮转和安全响应头。

- 当前API使用单个Uvicorn进程，适合作品集MVP。只有在完成并发压测后才应调整进程数和资源配额。
- Worker使用`solo`池保证Windows Docker Desktop演示一致性；Linux生产环境可根据任务负载改用prefork。
- 模型密钥仍通过环境变量注入。Compose不会把`.env`复制进镜像，但拥有Docker权限的管理员可以查看
  容器环境，因此共享服务器仍需使用Secret管理方案。

## 依赖复现与发布预检

- 后端Docker镜像使用`backend/requirements.lock`作为约束文件安装`pyproject.toml`中的生产依赖；
  更新依赖后必须重新运行测试和镜像构建，再更新约束文件中的已验收版本。
- 前端镜像固定使用`package-lock.json`和`npm ci`，不在生产构建中执行会改写锁文件的`npm install`。
- 发布前从仓库根目录运行`.\scripts\release-check.ps1`。脚本只执行本地扫描、测试和配置校验，
  不会触发LLM、Embedding或Rerank调用。
- GitHub Actions从全新Checkout安装锁定依赖并重复后端、前端和Compose校验，避免只在开发机环境通过。
- 直接依赖、容器和模型服务的许可边界记录在`THIRD_PARTY_NOTICES.md`；商业部署前仍应对实际镜像
  重新生成完整软件物料清单并按使用场景复核。

## 常见问题

### 基础镜像下载超时

若构建在`registry-1.docker.io`出现TLS超时，应优先配置所在网络可信的Docker Registry Mirror，或在
网络恢复后重试。不要把不明来源镜像地址直接写入Dockerfile。镜像成功拉取后可使用：

```powershell
docker compose build --pull=false
```

复用本机缓存继续构建。

### `migrate`退出非0

运行`docker compose logs migrate`检查数据库连接和迁移错误。`api`与`worker`会等待迁移成功，不会在
Schema未知的情况下继续启动。

### 前端正常但API不可用

依次检查`docker compose ps -a`、`docker compose logs api`以及
`http://127.0.0.1:8080/api/v1/health/ready`。就绪接口会分别报告数据库与Redis状态。
