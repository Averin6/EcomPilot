# EcomPilot · 跨境商品运营工作台

从一份商品资料出发，编排定价、葡语文案、主图和视频分镜，比较两个版本的质检结果。运营人员可以驳回不合格的主图，替换后重新质检，再导出审核版素材包。

[快速开始](#快速开始) · [人工审核演示](#人工审核演示) · [系统架构](#系统架构) · [数据库 ER 图](docs/database.md) · [接口与权限](后端与接口指南.md) · [部署与验收](部署与验收.md)

![本机运营概览与演示入口](docs/screens/dashboard.png)

## 快速开始

**GitHub 源码包**　不包含运行时、依赖目录或数据库。按下方命令启动后，打开 [运营概览](http://127.0.0.1:8766/showcase)。首次访问设置管理员，密码至少 12 个字符。默认使用 SQLite。

**源码运行**　使用 Python 3.12，在仓库根目录运行以下命令。Windows 可用 py -3.12 创建虚拟环境。

~~~sh
python -m pip install -r requirements-container.txt
python app.py --open
~~~

**Docker Compose**　先安装并启动 Docker。在源码目录运行以下命令。容器使用独立的 MySQL 库和 Redis，访问 [8767 端口](http://127.0.0.1:8767/showcase)。

~~~sh
python compose_init.py
docker compose --env-file .env.compose up --build --wait
~~~

不要提交 data、.env.compose、数据库备份和真实业务资料。密钥与两个运行模式的差异见[部署说明](部署与验收.md)。

## 三分钟演示

1. 在运营概览选择「一键演示」，观察 12 L 保温包的两个任务依次进入队列。每版完成商品输入、定价、文案、选图、配音稿、质检和打包。
2. 查看白底图与通勤场景图的质量分差。当前样例分别为 90 和 75 分。展开评分明细可见场景图未通过首图白底检查，适合留在详情页。下载 ZIP 验证图片、文案、字幕与质检报告。
3. 打开「执行历史」查看节点输入输出。需要展示容错时，从首页进入「单件失败，断点续跑」，修复第二件商品的售价后重试。
4. 管理员进入「操作审计」，按操作人、结果或请求编号追踪任务提交和素材导出。API 文档可在登录后的 [/docs](http://127.0.0.1:8766/docs) 搜索和试调。

离线演示使用虚构资料、预制 AI 图片和样例文案，无需 API Key。分数反映本地检查规则，发布前仍需核对商品和平台要求。项目不自动上架，也没有真实成交数据。

![商品质量评分与主图对比](docs/screens/quality.png)

## 人工审核演示

以管理员身份完成上面的保温包演示。B 方案使用办公室场景图，未通过本地白底检查。即使工作流的七个节点都已运行，系统仍会阻止直接通过复核。

1. 打开 **执行历史**，选择 **巴西保温包 B · 办公室通勤**，点击 **商品复核**。
2. 查看主图和质检报告。填写「请将场景图换成白底主图」，点击 **驳回修改**。
3. 点击 **使用案例 A 白底图**。预览新图后，按需修改文案或配音稿。
4. 填写修改说明，点击 **重新质检**。系统只运行本地检查，状态回到 **待复核**。
5. 对照原始报告和新报告。确认没有未通过项后，填写审核意见，点击 **复核通过**。
6. 点击 **下载审核版 ZIP**，检查主图、文案和 `qa.txt`。重新打开 **审核记录**，可以查看每次操作的时间、操作人和意见。

每件商品的每个质检节点分别保存审核记录。原任务保留初次执行报告和原始 ZIP。若其他人已提交新意见，旧页面提交时会收到 HTTP 409。重新打开审核窗口即可查看最新记录。

## 系统架构

~~~mermaid
flowchart TB
    U[浏览器 · 原生 HTML / CSS / JavaScript] --> H[Python HTTP 入口]
    H --> A[JWT 会话校验与角色权限]
    H --> W[Webhook 独立令牌校验]
    H -. 响应状态和请求编号 .-> L[操作审计]
    A --> R[REST API · 商品 / 任务 / 成员 / 运营]
    A --> K[管理员工作台兼容接口]
    R --> Q[后台任务队列]
    W --> Q
    K --> V[商品复核与重新质检]
    V --> J[按商品和质检节点追加审核记录]
    K --> Q
    T[定时调度] --> Q
    Q --> E[DAG 引擎 · 任务内并行 / 重试 / 断点续跑]
    K --> E
    E --> S[七个业务 Skill 与计算脚本]
    E --> M[可选模型与 HTTP 工具]
    E --> Z[质检报告与 ZIP 素材包]
    R --> D[(SQLite 或 MySQL)]
    Q --> D
    Z --> D
    A --> D
    L --> D
    Q -. 提交后发布任务 ID .-> C[(可选 Redis)]
    C -. 领取任务 ID .-> Q
    R -. 缩略图缓存 .-> C
~~~

- **并发写入**　商品编辑提交当前 version，版本过期返回 409，避免另一窗口的修改被覆盖。
- **任务恢复**　SQL 保存任务快照和节点状态，Redis 仅存待处理 ID 和缓存。Redis 不可用时从数据库领取任务。当前运行一个 Web 进程，节点在线程池内并行。
- **访问控制**　管理员可管理成员和工作流，运营可编辑商品、执行预设案例和下载 ZIP，只读成员可查看共享资料与评分。无店铺级隔离。
- **可追溯性**　错误包含 code、status、error 和 request_id。响应头 X-Request-ID 与审计页使用同一编号。成功提交只说明任务已受理，最终结果以执行历史为准。

## 性能基线

[完整测试方法与原始样本](docs/performance.md) · 200 件无图商品，SQLite 本机鉴权请求 600 次。单客户端商品列表 P95 为 84.32 ms，4 并发时为 284.06 ms。5 轮双版本离线工作流耗时中位数为 2.566 秒。

## 测试与持续集成

~~~sh
python -m unittest discover -s tests -v
python -m pip install patchright==1.64.4
python auth_test.py
python showcase_test.py
python operations_test.py
python review_test.py
~~~

浏览器回归使用 Windows 和 Edge，默认在临时 SQLite 数据库中运行。测试工作目录 .test-work 已加入忽略列表。专用 MySQL 集成测试见 [infra_test.py](infra_test.py)，只使用独立测试库。

### 在 MySQL 上验证人工审核

[审核回归脚本](review_test.py) 已在 Windows、Edge 和 MySQL 8.4.10 上通过。测试覆盖驳回、替换主图、修改文案、重新质检、复核通过、刷新后读取记录和检查 ZIP 内容。测试还会验证未通过项无法直接放行，过期提交不会覆盖新记录。

仅使用可丢弃的空库。脚本会创建管理员、任务和审核记录，运行后保留 MySQL 数据。将 `EP_DB` 设为 `mysql`，将 `EP_MYSQL_DB` 设为以 `ep_test_` 开头的库名。通过环境变量设置 `EP_MYSQL_HOST`、`EP_MYSQL_PORT`、`EP_MYSQL_USER` 和 `EP_MYSQL_PASSWORD`，再运行 `python review_test.py`。这项测试无需 Redis 或 AI 密钥。

[GitHub Actions 配置](.github/workflows/ci.yml) 在推送、拉取请求及手动触发时运行 Windows 单元与浏览器测试，以及 Linux Compose 构建和健康检查。配置文件须位于 GitHub 仓库根目录下的 .github/workflows。

![按操作人和请求编号定位业务事件](docs/screens/audit.png)

## 致谢与许可

业务 SOP、Skill、示例及部分分析与质检脚本来自 [AI Cross Border Ecommerce Agent Toolkit](README.upstream.md)。详见 [MIT 许可证与署名](LICENSE)。
