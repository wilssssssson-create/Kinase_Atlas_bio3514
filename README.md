# Kinase Atlas · BIO3514 P01

人类蛋白质激酶的基因—功能注释与候选集合数据库。React/Vite、Flask-RESTful、PostgreSQL 和 Nginx 组成前后端分离的应用。

当前快照包含 625 条审阅蛋白质、624 个已映射基因、49,625 条 GO 证据及 3,960 个关联术语。公开数据可直接查询。候选集合登录后按账号维护。运行时读取随源码交付的快照。蛋白质详情的图谱支持三维预测模型、残基轨道、基因组位置与 GO 细胞定位。

## 项目目录

- **提交文件**　[孙一鸣 · BIO3514 实验报告](submission/BIO3514-P01-孙一鸣-实验报告.pdf)
- **课程与开题**　[课程说明](course/bio3514-bioinformatics-database-projects.qmd) · [开题报告](proposal/proposal-sunyiming.pdf) · [另一版开题稿](proposal/project.pdf)
- **报告源稿**　[Quarto](docs/report.qmd) 及 `docs/media/` 的界面实测截图。
- **开发与复现**　`frontend/`、`backend/`、`database/`、`data/`、`deploy/`、`scripts/`。
- **归档**　`docs/history/` 保存先前展示材料，`releases/` 保存本机旧版压缩包。

## 启动、登录和停止

### Linux 本机

需要 Python 3.12 或 3.13、Node.js 18.19 或 22、npm、PostgreSQL 16 的服务端工具、Nginx 和 curl。以普通用户在项目根目录执行。

```bash
./scripts/run-local.sh start
```

访问 <http://127.0.0.1:8080>。脚本在第一次运行时生成权限为 0600 的 `.env`，初始用户名和密码在 `MAINTAINER_USER`、`MAINTAINER_PASSWORD`。脚本构建前端、初始化数据库和快照，并启动完整的 Nginx → Gunicorn → PostgreSQL 链路。数据库文件和日志位于 `.local/`。

```bash
curl -fsS http://127.0.0.1:8080/api/v1/summary
tail -n 30 .local/nginx.log .local/gunicorn.log .local/postgres.log
./scripts/run-local.sh stop
```

可以通过 `KINASE_NGINX` 指定 Nginx 路径，通过 `KINASE_PG_BIN` 指定含 `pg_ctl` 和 `initdb` 的目录。默认监听回环地址。前端端口用 `.env` 的 `WEB_PORT` 配置，数据库和后端端口默认 55432、58000，可用 `KINASE_PG_PORT` 和 `KINASE_API_PORT` 配置。修改监听端口前先停止服务。

### Docker Compose

需要 Docker、Compose v2 或更新版本，以及访问基础镜像仓库和依赖源的网络。与本机方案共用 `.env` 和 8080 端口，两种启动方式选择其一。

```bash
python3 scripts/configure.py
docker compose up --build -d
docker compose ps -a
curl -fsS http://127.0.0.1:8080/api/v1/health
docker compose logs --tail=80 init backend web
docker compose down
```

数据库健康检查通过后运行一次 `init`，执行迁移、导入、授权、维护者创建。PostgreSQL 持久化到命名卷 `pgdata`。停止服务时卷仍保留。初始化和同一快照重复执行具有幂等性。修改已建账号的密码用 `docker compose run --rm init python -m kinase.admin user maintainer`，根据提示输入；本机可查看下文的数据库连接配置后运行同一入口。

Nginx 保留 `/api/v1/` 前缀，静态资源由 Vite 构建产物提供。React 详情路由刷新经 `index.html` 回退。未知 API 路由由 Flask 返回 JSON 404。

本机 Nginx 1.24.0、Gunicorn 23.0.0、PostgreSQL 16.15 完成端到端验证。Compose 已通过配置校验；本次环境的镜像仓库连接失败，实际部署采用本机脚本。

## 演示检查

1. 搜索 `PDK1`，得到 `PDK1/Q15118` 与 `PDPK1/O15530`。加 GO:0004674 后出现 PDPK1，点击 accession。
2. 打开 [P28482 的 GO:0004674 证据](http://127.0.0.1:8080/protein/P28482?go=GO%3A0004674)，共 8 条。对照 [Q9Y6S9 的 NOT](http://127.0.0.1:8080/protein/Q9Y6S9?go=GO%3A0004672&polarity=negative) 和 [Q13670 的空结果](http://127.0.0.1:8080/protein/Q13670)。
3. 在 [MAPK1 的图谱](http://127.0.0.1:8080/protein/P28482) 旋转模型，选择“活性位点 · 149 aa”查看高亮。切到“基因组位置”和“细胞定位”，点击 cytosol 跳到 87 条 GO 证据。
4. 在 GO 分析页点击“载入示例”，双 GO 返回 344 个 accession。改变分组，核对图表与计数。
5. 登录后创建 A 和 B。为 A 添加 MAPK1 和 PDK1，为 B 添加 PDK1 和 PDPK1。编号取自基因检索页。重复加入 PDK1 会返回新增 0，比较两集合交集得到 PDK1。下载 CSV 核对 HGNC:8809 和 Q15118。
6. 在导入溯源过滤“基因映射”，查看 P12532 的拒绝记录。批次页提供数据版本和文件 SHA-256。

## 快照重建、验证和恢复

Compose 初次运行创建空库并导入。单独运行导入容器可重建文件内容或读取已有批次。新快照应使用独立目录。

```bash
docker compose run --rm init
python3 -m pip install -r scripts/requirements.txt
python3 scripts/fetch_snapshot.py /tmp/kinase-next-snapshot
docker compose run --rm -v /tmp/kinase-next-snapshot:/snapshot:ro init \
  python -m kinase.admin import /snapshot
```

捕获备份并恢复到新库。以下命令需服务 `db` 正在运行，恢复目标库名必须可用。

```bash
docker compose exec -T db pg_dump -U kinase_admin -d kinase -Fc --no-owner --no-acl > kinase.dump
docker compose exec -T db createdb -U kinase_admin kinase_restore_demo
docker compose exec -T db pg_restore -U kinase_admin -d kinase_restore_demo \
  --no-owner --no-acl --exit-on-error < kinase.dump
docker compose exec -T db psql -U kinase_admin -d kinase_restore_demo -X -v ON_ERROR_STOP=1 < database/verification.sql
```

本机方案使用相同的 PostgreSQL 命令，连接为 127.0.0.1:55432、用户 `kinase_admin`、数据库 `kinase`，口令取 `.env` 的 `POSTGRES_PASSWORD`。备份可保存目录、证据、业务集合和账号散列。恢复库若要通过应用访问，用它的库名运行 bootstrap，重新应用网页角色授权并更新后端连接。向恢复库重新导入同一冻结文件会识别相同指纹。 [恢复实测](docs/tests/restore-results.txt)

集成测试须使用独立且名称以 `_test` 结尾的空库。使用本机 PostgreSQL 为例，先建立测试库，再将它以同一快照初始化。避免和其他初始化任务同时更新网页数据库角色的口令。

```bash
set -a
source .env
set +a
export PGPASSWORD="$POSTGRES_PASSWORD"
createdb -h 127.0.0.1 -p 55432 -U kinase_admin kinase_test
export TEST_ADMIN_DATABASE_URL="postgresql://kinase_admin:$POSTGRES_PASSWORD@127.0.0.1:55432/kinase_test"
export TEST_DATABASE_URL="postgresql://kinase_web:$APP_DB_PASSWORD@127.0.0.1:55432/kinase_test"
export ADMIN_DATABASE_URL="$TEST_ADMIN_DATABASE_URL"
PYTHONPATH=backend .venv/bin/python -m kinase.admin bootstrap
PYTHONPATH=backend .venv/bin/python -m unittest discover -s backend/tests -v
psql "$TEST_ADMIN_DATABASE_URL" -X -v ON_ERROR_STOP=1 -f database/verification.sql
psql "$TEST_ADMIN_DATABASE_URL" -X -v ON_ERROR_STOP=1 -f database/explain.sql
```

浏览器测试需要 Playwright 和 Chromium。`playwright install chromium` 同时安装录制需要的组件，或者通过 `CHROMIUM_EXECUTABLE` 指定本机 Chromium。测试创建并清理两份专用演示集合。

```bash
.venv/bin/pip install playwright==1.65.2
.venv/bin/playwright install chromium
set -a
source .env
set +a
.venv/bin/python scripts/browser_demo.py
```

可加 `--software-webgl --require-webgl` 验证浏览器软件渲染的三维画面和位点高亮。需要重新录制时，在测试命令加 `--record /tmp/kinase-recording`。默认路线采集约 2 分钟，可用 ffmpeg 转换为 MP4。

## 图谱数据和来源

详情页按批次读取 UniProtKB 2026_04 的残基特征以及 Ensembl 116 的 GRCh38.p14 坐标。624 个基因可查看染色体位置与 canonical transcript 外显子，625 个蛋白质可查看序列坐标，覆盖 10,201 条精确特征。GO 细胞定位统计直接正向的 Cellular Component 证据，点击术语即可按条件打开原始证据表。

18 份 AlphaFold DB 预测模型随包提供，可离线查看。其他条目可在浏览器中按需尝试检索在线全长模型。只有通过 accession、范围和序列摘要核对才将模型与 UniProt 残基轨道联动。查看三维模型需要 WebGL。基因组、轨道和 GO 功能可单独使用。

[补充快照、采集与归属](data/visual/README.md) 记载版本和许可。空库 bootstrap 会导入附带的补充快照。单独导入时可执行 `python -m kinase.admin visual <补充快照目录> <底库批次 ID>`。若使用不同的结构文件目录，将 `VISUAL_DATA_DIRECTORY` 指向含 `structures/` 的补充快照目录。

## 开发与提交材料

前端可用 `npm ci --prefix frontend`、`npm run dev --prefix frontend` 独立开发。开发代理默认 8000，可设 `KINASE_API_TARGET=http://127.0.0.1:58000` 使用本机后端。后端用 `python -m venv .venv` 及 `.venv/bin/pip install -r backend/requirements.txt` 安装，配置 `DATABASE_URL` 和 `FLASK_SECRET_KEY` 后运行 `.venv/bin/gunicorn --chdir backend --bind 127.0.0.1:8000 wsgi:app`。例子与接口契约可分别用于独立验证。

| 材料 | 位置 |
|---|---|
| 项目报告 | [可编辑 QMD](docs/report.qmd) · [PDF](submission/BIO3514-P01-孙一鸣-实验报告.pdf) |
| 设计 | [ER 图](docs/design/er.svg) · [架构图](docs/design/architecture.svg) · [数据字典和去重规则](docs/design/data-dictionary.md) · [标识符映射](docs/design/identifier-map.tsv) |
| API | [OpenAPI](docs/api/openapi.yaml) · [请求示例](docs/api/api-examples.md) |
| 数据和重建 | [来源、许可、清单](data/README.md) · [DDL](database/001_schema.sql) · [迁移](database/migrations/) |
| 实验记录 | [集成测试](docs/tests/integration-results.txt) · [原生 SQL](docs/tests/verification-results.txt) · [EXPLAIN](docs/tests/query-plans.txt) · [恢复](docs/tests/restore-results.txt) · [迁移](docs/tests/migration-results.txt) |

在项目根目录重建报告，需要 Quarto、Typst 与 Noto Sans CJK SC 字体。

```bash
quarto render docs/report.qmd --to typst
mv docs/report.pdf 'submission/BIO3514-P01-孙一鸣-实验报告.pdf'
```
