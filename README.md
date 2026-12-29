<div align="center">

<img src="frontend/public/favicon.svg" alt="bwg-panel" width="64" />

# bwg-panel

[![CI](https://github.com/WangZhiYao/bwg-panel/actions/workflows/ci.yml/badge.svg)](https://github.com/WangZhiYao/bwg-panel/actions/workflows/ci.yml)

自托管的搬瓦工（[BandwagonHost](https://bandwagonhost.com)）VPS 监控管理面板

</div>

面板运行在一台常开的机器上（NAS 或服务器），通过 KiwiVM 官方 API 定时采集数据，VPS 内无需安装任何 agent。

后端为单体 FastAPI 进程，数据存储于单个 SQLite 文件；前端 Vue 3 单页应用的构建产物由同一进程托管，前后端同源，无需处理 CORS。部署形态为单个 Docker 容器。

## 功能

- 监控每台 VPS 的在线状态、月流量用量（剩余/已用可切换、按计费周期时间的消耗节奏标签）、流量重置倒计时、磁盘、内存、负载及 CPU / 磁盘 I/O 节流标志；趋势页基于 ECharts，可查看 24h / 7d / 30d 的流量日耗与磁盘内存曲线
- 在面板中执行开机、关机、重启、强制结束（kill）及快照的创建、删除、恢复，快照展示自动清理倒计时并可一键设为永久保留；查看 KiwiVM 每日自动备份并可一键转为快照长期保留；kill 与快照恢复需输入服务器昵称二次确认，所有操作记入审计日志，可在「日志」页按服务器筛选回溯
- 告警覆盖掉线（5 分钟去抖）、流量超阈值（默认 80% / 95%，可配置）、CPU 节流、磁盘 I/O 节流、IP 遭 (D)DoS 攻击被 nullroute、采集异常及通知通道故障；告警经邮件（SMTP）与 Bark 推送（配置 Bark 后替代邮件）并在面板高亮，保留历史记录，恢复时补发恢复通知
- KiwiVM API 按点数计费，因此采样默认 5 分钟一轮、手动刷新 60 秒内去重；点数余量常驻页脚显示，低水位时自动暂停即时刷新
- api_key 仅存储于后端、永不下发至浏览器（veid 会回显，用于设置页展示与录入核对）；采用单用户认证，密码以 bcrypt 哈希存储，Cookie 会话带签名（有效期 7 天），登录限速为每 IP 每分钟 5 次
- `--mock` 离线演示模式内置两台模拟服务器（数据随时间演化），不消耗 API 点数即可体验全部功能

## 界面预览

截图取自 `--mock` 离线演示模式（两台模拟服务器，不消耗 API 点数）。

| 总览 | 趋势 |
|---|---|
| [![总览](docs/screenshots/overview.png)](docs/screenshots/overview.png) | [![趋势](docs/screenshots/trends.png)](docs/screenshots/trends.png) |

| 告警 | 设置 |
|---|---|
| [![告警](docs/screenshots/alerts.png)](docs/screenshots/alerts.png) | [![设置](docs/screenshots/settings.png)](docs/screenshots/settings.png) |

## 架构

```
浏览器（Vue 3 SPA）
  │ 同源 HTTP/JSON（签名 Cookie 会话）
FastAPI 单进程（Docker / systemd 常驻）
  ├─ REST API 与前端静态托管
  ├─ APScheduler 定时采样（默认 5 分钟），写入 SQLite
  ├─ 告警状态机 → 邮件（SMTP）与 Bark 推送（配置 Bark 后替代邮件）
  └─ KiwiVMClient（api.64clouds.com，统一处理超时、重试与点数计数）
       ↓ HTTPS（veid + api_key）
     搬瓦工 VPS ×N
```

- 后端：Python 3.11+、FastAPI、uvicorn、httpx、APScheduler、SQLite（WAL 模式）
- 前端：Vue 3、Vite、TypeScript、ECharts

## 目录结构

```
bwg-panel/
├─ backend/            # FastAPI 后端（app/、tests/、requirements.txt），详见 backend/README.md
├─ frontend/           # Vue 3 SPA，构建产物 dist/ 由后端托管，详见 frontend/README.md
├─ Dockerfile          # 多阶段构建：node 编译前端，python 运行
├─ docker-compose.yml  # 数据卷、环境变量与常驻配置
└─ .dockerignore
```

## 部署（Docker）

前置要求 Docker 20+；NAS 为 ARM 架构时，构建需加 `docker buildx --platform linux/arm64`。

```bash
ADMIN_PASSWORD='换成你的密码' docker compose up -d --build
docker compose logs -f
```

鉴权开启（默认）时建议设置 `ADMIN_PASSWORD`，也可写入同目录的 `.env` 文件（单行 `ADMIN_PASSWORD=你的密码`）；不设则首次启动自动生成并打印到日志。设置 `AUTH_DISABLED=1` 免鉴权后可不设。服务启动后访问 `http://<主机>:8000`，登录并在设置页录入服务器的 `veid` 与 `api_key`（可在 KiwiVM 面板左侧的 API 页获取）。

也可以先构建镜像，再以 `docker run` 启动：

```bash
docker build -t bwg-panel .
docker run -d --name bwg-panel --restart unless-stopped \
  -p 8000:8000 \
  -e ADMIN_PASSWORD='换成你的密码' \
  -v bwg-data:/data \
  bwg-panel
```

> [!NOTE]
> 会话签名密钥自动生成并持久化于数据卷（`/data/.secret_key`），重建容器或升级镜像后登录态保持有效；修改管理员密码只需更新 `ADMIN_PASSWORD` 并重启容器。注意：`docker run` 示例用的是命名卷 `bwg-data`（数据在 Docker 卷里）；compose 部署则是宿主机 `./data` 目录，备份与迁移方式见「数据与备份」。

### 环境变量

所有变量均可省略。鉴权开启（默认）时建议设置 `ADMIN_PASSWORD`（缺省自动生成并打印到日志）；`AUTH_DISABLED=1` 免鉴权后可不设。

| 变量 | 说明 | 默认值 |
|---|---|---|
| `ADMIN_PASSWORD` | 管理员密码，每次启动时同步（修改后重启生效） | 留空时自动生成并打印到日志 |
| `SECRET_KEY` | 会话签名密钥 | 自动生成，持久化到 `/data/.secret_key` |
| `DB_PATH` | SQLite 数据库路径 | `/data/panel.db`（镜像内） |
| `COOKIE_SECURE` | 反代 HTTPS 时按 `X-Forwarded-Proto` 自动启用 Secure Cookie，通常无需设置 | 自动识别 |
| `AUTH_DISABLED` | 内网免鉴权（`1`/`true`/`yes`/`on`）；仅限完全可信内网 | 关闭 |
| `TZ` | 容器时区 | `Asia/Shanghai`（镜像内） |

设置 `AUTH_DISABLED=1` 后面板跳过登录与会话校验，启动时也不种子管理员密码。仅用于完全可信的内网：免鉴权后同网段任何人可电源/快照操作。免鉴权模式下电源与快照操作按钮及退出入口不显示（仅界面隐藏，API 不做限制）。

### 数据与备份

服务器档案、采样历史、告警与设置全部存储于单个 SQLite 文件（compose 目录旁的宿主机 `data/` 目录，容器内路径 `/data/panel.db`；同目录的 `.secret_key` 是会话签名密钥）。在线安全备份：

```bash
docker exec bwg-panel python -c "import sqlite3; sqlite3.connect('/data/panel.db').execute(\"VACUUM INTO '/data/backup.db'\")"
docker cp bwg-panel:/data/backup.db ./backup.db
```

迁移到新机器：停止容器，用备份文件替换宿主机 `data/` 内的 `panel.db`（连同 `.secret_key` 一起迁移可保留已登录会话与免重置密码），再启动。不要直接复制运行中的 `panel.db`——WAL 未合并时副本可能不完整，用上面的 `VACUUM INTO`。

### 公网访问

> [!IMPORTANT]
> 容器映射的 8000 端口为明文 HTTP，仅适用于内网。公网访问应在前端部署 Caddy 或 Nginx 反向代理并启用 HTTPS；面板会识别 `X-Forwarded-Proto: https` 自动启用 Secure Cookie，无需额外配置。compose 默认把端口绑到宿主机全部网卡接口；如需收紧，在 `.env` 设置 `PANEL_BIND=127.0.0.1`（反代场景）或 NAS 的内网 IP（局域网直连场景）。
>
> 面板一旦公网可达，务必保持 `AUTH_DISABLED` 未设置（默认关闭）；免鉴权模式仅限完全可信内网。

### 离线演示

```bash
docker run --rm -p 8000:8000 bwg-panel python -m app --host 0.0.0.0 --mock
```

该模式不消耗 API 点数。

## 本地开发

后端（`backend/` 目录）：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app --mock      # http://127.0.0.1:8000/docs
```

前端（`frontend/` 目录，另开终端）：

```powershell
npm install
npm run dev      # http://localhost:5173，/api 代理到 127.0.0.1:8000（需先启动后端）
```

运行测试：

```powershell
cd backend  ; .\.venv\Scripts\python.exe -m pytest -v
cd frontend ; npm run test
```

## 更多文档

- [backend/README.md](backend/README.md)：后端开发、`.env` 配置与数据备份细节
- [frontend/README.md](frontend/README.md)：前端结构与开发
