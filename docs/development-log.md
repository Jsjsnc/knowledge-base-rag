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

