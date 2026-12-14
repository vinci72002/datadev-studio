# DataDev Studio

DataDev Studio 是面向 AI 数据工程研发的工作台。项目管理支持搜索、创建、编辑、归档状态与逻辑删除。进入项目工作台可查看项目概况。项目工作台中的「需求输入」提供需求文档编辑和 SQL DDL 解析。主导航中的「服务状态」可检查后端 API 和共享 PostgreSQL 的连接。

## 启动

要求 Docker 和 Docker Compose，且 `data-infrastructure` 的 PostgreSQL 已加入共享网络 `data-network`。Compose 中的后端连接 `shared-postgres:5432`，使用独立的 `datadev` 数据库和同名专用账号。

首次在新的共享实例部署时，由 PostgreSQL 管理员进入 `psql`。确认没有同名数据库和角色后，执行以下命令。用交互式 `\password` 设置专用密码。

```sql
CREATE ROLE datadev LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\password datadev
CREATE DATABASE datadev OWNER datadev TEMPLATE template0;
REVOKE ALL ON DATABASE datadev FROM PUBLIC;
```

在项目根目录复制 `.env.example` 为 `.env`，设置 `DATADEV_DB_PASSWORD` 为上一步的密码，并设置文件权限为 600。已部署的环境直接使用现有 `.env`。应用只使用专用账号。密码保存在本地 `.env` 中。

```sh
docker compose config --quiet
docker compose build
docker compose run --rm --no-deps backend alembic upgrade head
docker compose up -d --wait
docker compose ps
```

| 入口 | 默认地址 |
| --- | --- |
| 项目管理 | http://127.0.0.1:5174/ |
| 服务状态 | http://127.0.0.1:5174/health |
| 经前端代理访问健康接口 | http://127.0.0.1:5174/api/health |
| 后端健康接口 | http://127.0.0.1:8001/api/health |
| FastAPI 接口文档 | http://127.0.0.1:8001/docs |

健康接口实际执行 `SELECT 1`。数据库可达返回 HTTP 200 和 `{"status":"ok","database":"reachable"}`。数据库不可达返回 HTTP 503 和 `{"status":"degraded","database":"unreachable"}`。生产构建中的 Nginx 将同源 `/api/` 请求转发给后端。

执行 `docker compose stop` 停止工作台。共享数据库由 `data-infrastructure` 管理。

## 项目结构

- `backend/app/main.py` 装配 FastAPI 并管理数据库引擎生命周期。
- `backend/app/core/` 读取和校验数据库配置。
- `backend/app/integrations/` 构建 SQLAlchemy PostgreSQL 引擎。
- `backend/app/modules/health/` 提供健康检查路由和响应结构。
- `backend/app/modules/projects/` 定义项目模型、校验规则和 CRUD 路由。
- `backend/app/modules/sources/` 处理文件文本提取、DDL 解析及项目需求输入的保存。
- `backend/migrations/` 复用应用的数据库配置，并管理项目与需求输入表的迁移。
- `frontend/src/app/` 初始化 React、Ant Design 中文环境及工作台框架。
- `frontend/src/features/projects/` 实现项目列表、搜索、编辑表单和项目工作台。
- `frontend/src/features/sources/` 提供需求文档编辑、DDL 编辑及解析预览。
- `frontend/src/features/health/` 获取并显示服务状态。
- `frontend/src/shared/` 保存应用级样式。

## 项目 API

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/projects?q=关键词` | 列出项目，可按名称和描述搜索 |
| POST | `/api/projects` | 创建项目，返回 201 |
| GET | `/api/projects/{id}` | 查看项目 |
| PUT | `/api/projects/{id}` | 更新项目名称、描述和状态 |
| DELETE | `/api/projects/{id}` | 标记逻辑删除，返回 204 |

写入字段为 `name`、`description`、`status`。状态值为 `in_progress`、`completed`、`archived`。已归档项目仍能查询。逻辑删除会记录 `deleted_at`，列表和详情会排除已删除项目。

## 需求输入

从项目列表进入项目工作台，选择「需求输入」下的「需求文档」或「数据库元数据」。文档可直接编辑或上传 Markdown、TXT、PDF 与 DOCX。数据库元数据支持 PostgreSQL 和 MySQL 方言，输入建表语句或上传 SQL / DDL 文件后可以先预览表结构。文件大小上限为 5 MiB，文本上限为 250,000 字符。纯文本使用 UTF-8 编码，PDF 支持可提取文本的文件，最多 100 页。

上传和解析仅生成编辑草稿。保存后按项目覆盖对应的文档或元数据，另一份资料保持原样。后续分析读取 `GET /api/projects/{id}/sources` 返回的当前已保存快照。DDL 只用于解析和保存元数据。

## 验证

局部改动按风险选测。修改 Stage 1 Prompt 可先跑 Prompt 示例校验；修改 AI 执行和响应校验可运行 `tests/test_requirements.py`；纯前端改动验证前端构建及相关页面。后端测试容器使用 Mock LLM 和隔离网络。

```sh
docker build --target test -t datadev-studio-backend:test ./backend
docker run --rm --network none datadev-studio-backend:test \
  python -m pytest -q -p no:cacheprovider tests/test_requirements.py -k prompt_example
```

共享组件、数据库迁移等跨模块改动，或准备发布时，运行完整回归和服务检查。

```sh
docker build --target test -t datadev-studio-backend:test ./backend
docker run --rm --network none datadev-studio-backend:test
docker compose build frontend
curl -fsS http://127.0.0.1:5174/api/health
curl -fsS http://127.0.0.1:8001/api/health
curl -fsS http://127.0.0.1:5174/api/projects
docker compose exec -T backend alembic current
docker compose exec -T backend alembic check
```

前端镜像构建包含 TypeScript 类型检查和 Vite 生产构建。使用本机 Node.js 调试时，从 `frontend/` 执行 `npm ci` 和 `npm run dev`，Vite 将 API 请求转发到本机 8001。若 Compose 前端已占用 5174，可先执行 `docker compose stop frontend`。

## AI 需求分析

从项目工作台打开「AI分析」。四个阶段均可查看结果并按顺序手动运行。请先保存需求文档和数据库元数据，再在本地 `.env` 中设置 `DEEPSEEK_API_KEY`，按需要设置 `DEEPSEEK_MODEL`（默认 `deepseek-flash`），并运行 `docker compose up -d backend` 读取新配置。

点击「开始分析」或「重新分析」才会向 DeepSeek 发送当前项目的已保存资料。启动新分析时，后端先清空该项目的当前结果，再更新最近一次运行状态。分析成功后显示新结果，失败时结果保持为空。重新保存需求文档或元数据后，已有结果会标记为失效。

- `GET /api/projects/{id}/requirements/stage-1` 读取当前分析、失效标记和运行指标。
- `POST /api/projects/{id}/requirements/stage-1` 手动运行 Stage 1。模型校验失败作为运行结果返回。
- 公共和阶段 Prompt 位于 `backend/prompts/`。DeepSeek Chat Completions 使用 JSON 模式，生成的 JSON Schema 随 Prompt 发送，并由后端校验结果结构、源表字段和原文引用。

Stage 1 的 DeepSeek 请求显式关闭思考模式，为结构化 JSON 保留输出空间。现有 Token 统计保留服务商返回的输入和输出总量，推理 Token 属于输出总量。每次手动运行发送一个模型请求，应用不会自动重试。后端的 `deepseek_usage` 日志记录服务商返回的计量字段及响应 ID，可用 `docker compose logs backend` 查阅。

### Stage 2 核心业务建模

完成有效的 Stage 1 后，可手动运行 Stage 2。Stage 2 仅向模型发送已保存的需求文档和数据库元数据。Stage 1 结果用于判断执行顺序和失效状态。目标数据模型、表级规则和字段级映射按目标表展示，原文引用可折叠。每个目标字段均需有一条映射或待确认说明，源表和源字段会与元数据核对。

`GET /api/projects/{id}/requirements/stage-2` 查询结果和前置状态，`POST /api/projects/{id}/requirements/stage-2` 手动执行。Stage 1 结果或输入资料变更后，已有 Stage 2 结果会标记为失效。


### Stage 3 处理与质量分析

Stage 1 与 Stage 2 都有效后，可手动运行 Stage 3。动态上下文包括已保存的需求文档、数据库元数据和精简的 Stage 2 建模参考。参考保留目标表、粒度、唯一键、字段定义、表级规则、映射及待确认事项，移除前序引文。Stage 1 结果用于判断执行顺序和失效状态。AI 建议仍需核对原始资料。页面按表格展示处理与调度、统一质量验收清单、非功能性需求，并标记需求明确、AI 建议、待确认或未指定。可折叠查看原文依据。

`GET /api/projects/{id}/requirements/stage-3` 查询结果和前置状态，`POST /api/projects/{id}/requirements/stage-3` 手动执行。输入资料或任一前序结果更新时，已有 Stage 3 结果会失效。


### Stage 4 风险分析

Stage 1–3 均有效后可手动运行 Stage 4。模型独立阅读当前需求文档及数据库元数据，前序结果仅用于检查执行顺序。页面汇总各风险等级及阻塞技术设计的问题数，原文依据可折叠查看。没有发现问题时，空清单也可保存为成功结果。

`GET /api/projects/{id}/requirements/stage-4` 查询结果和前置状态，`POST /api/projects/{id}/requirements/stage-4` 手动执行。重新保存原始资料后，已有 Stage 4 结果会失效。

## 技术方案

从项目工作台打开「技术方案」。四阶段分析均有效后可手动生成，待确认事项会进入设计假设与风险。计算引擎、目标存储、调度平台和其他技术约束可独立保存，留空时交由 AI 推荐。点击生成会使用当前填写的参数。

`GET /api/projects/{id}/solution` 查询结果和前置状态，`PUT /api/projects/{id}/solution/parameters` 保存参数，`POST /api/projects/{id}/solution/generate` 手动生成。失败保留上一份方案。原始资料、分析结果或参数变更时，已有方案会标记为失效。当前版本的人工确认结论输入为空，待确认结论来自分析结果。

技术方案以十章组织，包含自测验收和部署回滚。自测实际结果固定为「待测试」。已保存方案可从页面右上角导出为 Word、PDF 或 Markdown，也可访问 `GET /api/projects/{id}/solution/export/{format}`（`docx`、`pdf`、`md`）。三种格式共用文档结构，导出不调用模型。旧版方案可继续查看和导出，新章节中缺失的信息显示为未提供。

在「项目概况」编辑需求单号、需求版本、开发人员、评审人员和文档版本。技术方案页面和导出文件读取同一份项目交付信息，更新交付信息后可直接重新导出。文档状态为「设计草稿」，生成时间取当前保存方案的生成时间。

### 代码交付隔离验证

在与目标同版本的专用测试实例运行，使用合成数据和测试告警接收方。记录数据库与海豚版本、交付 revision、任务实例 ID、输入参数和结果。页面上的静态审查状态独立于下列运行验收。

| 验证项 | 操作 | 通过条件 |
| --- | --- | --- |
| MySQL 8.4 例程与金额 | 安装交付例程，用边界日期、NULL 属性及需要舍入的金额执行计算和对账 | 例程可安装，统计范围、金额精度及 NULL 处理符合项目口径 |
| 重算与回滚 | 同一范围执行两次，修改历史输入后再次重算；在第一次写入后模拟 DQ 失败 | 重算按契约变更记录，范围外的数据保持原状；失败分支完整回滚 |
| DolphinScheduler 3.4.0 参数 | 创建离线测试工作流，核验 SQL 节点的参数来源、IN 方向、类型和裸参数绑定；仅在隔离环境上线并运行 | SQL 节点使用指定参数值，执行实例参数与对账结果一致 |
| DQ 失败及告警 | 核验测试告警组后分别执行通过与失败样例，读取任务实例及测试接收方 | 通过用例不发失败告警；失败用例呈现真实失败状态，接收方收到对应运行通知 |
