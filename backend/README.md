# BWG Panel 后端

单一 FastAPI 进程承担全部职责：REST API、KiwiVM 调用、定时采样、告警邮件与前端静态托管。部署方式见仓库根目录的 [README.md](../README.md)。

## 模块结构

```
app/
├─ main.py        # FastAPI 装配、统一错误处理、SPA 静态托管（frontend/dist）
├─ config.py      # .env 读取、SECRET_KEY 自动生成并写回
├─ db.py          # SQLite 连接与版本化迁移
├─ models.py      # 表定义与访问函数
├─ auth.py        # 登录、签名 Cookie 会话与登录限速
├─ mailer.py      # SMTP 告警邮件 + SMTPNotifier 实现
├─ bark.py        # Bark 告警推送 + BarkNotifier 实现（与 SMTP 各自独立）
├─ notify.py      # Notifier 通道协议与 NOTIFIERS 注册表（新增通道只需实现并注册）
├─ pace.py        # 流量消耗节奏计算（周期时间进度 vs 已用占比）
├─ state.py       # 进程内共享状态（客户端工厂、点数缓存等）
├─ routes/        # auth / servers / power / snapshots / backups / alerts / settings / ops-log / meta
├─ kiwivm/        # KiwiVM API 封装（超时、重试、点数账本）与 mock 客户端
└─ scheduler/     # sampler 采样器与 alerter 告警状态机
```

## 快速开始

以下命令均在 `backend/` 目录下执行。

```powershell
python -m venv .venv                      # 首次执行
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app --mock  # 离线演示，不消耗 API 点数
```

（macOS / Linux 下：`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python -m app --mock`。无需 `.env` 文件——配置项全部可留空，首次启动会自动生成 `SECRET_KEY`。）

- 演示模式内置两台模拟服务器（Mock-A / Mock-B），登录密码打印在控制台。
- 正式模式不带 `--mock` 启动（`.\.venv\Scripts\python.exe -m app`），登录后通过 `POST /api/servers` 录入真实 veid 与 api_key（在 KiwiVM 面板左侧的 API 页获取）。
- 交互式 API 文档已关闭。`/docs`、`/redoc`、`/openapi.json` 及其带尾斜杠的路径始终返回 404，包括挂载 `frontend/dist` 时。

## 配置（backend/.env）

| 变量 | 说明 |
|---|---|
| `ADMIN_PASSWORD` | 管理员密码；首次启动写入，之后修改环境变量并重启即可同步 |
| `SECRET_KEY` | 会话签名密钥；更换后所有登录会话失效，留空时自动生成并持久化 |
| `DB_PATH` | SQLite 数据库路径，默认 `backend/data/panel.db` |
| `COOKIE_SECURE` | 通常无需设置；反代 HTTPS 时自动识别 `X-Forwarded-Proto` |

> [!NOTE]
> `.env` 需以 UTF-8 编码保存（Windows 记事本「另存为」时注意选择编码）。

## 数据与备份

- 本地开发时，数据库默认位于 `backend/data/panel.db`（SQLite，WAL 模式）；服务器档案、采样历史、告警与设置全部存储于该文件。
- Docker 部署将数据库存于命名卷 `bwg-data`，容器内路径为 `/data/panel.db`。备份与迁移见[数据与备份](../README.md#数据与备份)。
- 本地开发可先停止服务再复制文件，或在线执行：
  `.\.venv\Scripts\python.exe -c "import sqlite3; sqlite3.connect('data/panel.db').execute(\"VACUUM INTO 'backup.db'\")"`

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## 热重载

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --reload
```

## 安全

默认仅监听 127.0.0.1；公网访问应通过 Caddy 或 Nginx 反向代理提供 HTTPS（Secure Cookie 自动启用）。
