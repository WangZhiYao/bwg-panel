"""面板配置：.env/环境变量读取；SECRET_KEY 自动生成并持久化。"""

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

_BACKEND_DIR = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    db_path: str
    secret_key: str
    admin_password: str | None  # 首次启动种子密码；None 则自动生成打印
    mock: bool
    cookie_secure: bool = False
    auth_disabled: bool = False


def load_config(mock: bool = False, env_file: Path | None = None) -> Config:
    env_file = env_file or (_BACKEND_DIR / ".env")
    # 统一取值链：env 文件值 → 进程环境变量 → 默认值/生成。
    # 仅读取，不向进程环境写入（无 load_dotenv 副作用）。
    file_values = dotenv_values(env_file) if env_file.exists() else {}

    def resolve(key: str) -> str | None:
        return file_values.get(key) or os.getenv(key)

    db_path = resolve("DB_PATH") or str(_BACKEND_DIR / "data" / "panel.db")
    secret_key = resolve("SECRET_KEY") or ""
    if not secret_key:
        # 一键容器部署只要求 ADMIN_PASSWORD：密钥与数据放同一持久化目录，
        # 容器重建/重拉镜像后会话仍有效（DB_PATH 由镜像默认设为 /data/panel.db）。
        data_secret_file = Path(db_path).parent / ".secret_key"
        if os.getenv("DB_PATH"):
            try:
                if data_secret_file.exists():
                    secret_key = data_secret_file.read_text(encoding="utf-8").strip()
            except OSError:
                secret_key = ""
        if not secret_key:
            secret_key = secrets.token_urlsafe(32)
            if os.getenv("DB_PATH"):
                try:
                    data_secret_file.parent.mkdir(parents=True, exist_ok=True)
                    data_secret_file.write_text(secret_key + "\n", encoding="utf-8")
                    try:
                        data_secret_file.chmod(0o600)
                    except OSError:
                        pass
                except OSError:
                    pass  # 数据目录不可写时仍可用本次进程内密钥
            else:
                # 本地开发兼容：未显式设置 DB_PATH 时写回 .env
                # 若文件存在且末尾无换行符，先补换行再追加，避免与原内容粘连。
                prefix = ""
                if env_file.exists() and env_file.stat().st_size > 0:
                    with open(env_file, "rb") as f:
                        f.seek(-1, os.SEEK_END)
                        if f.read(1) != b"\n":
                            prefix = "\n"
                with open(env_file, "a", encoding="utf-8") as f:
                    f.write(f"{prefix}SECRET_KEY={secret_key}\n")
                try:
                    os.chmod(env_file, 0o600)
                except OSError:
                    pass
    admin_password = resolve("ADMIN_PASSWORD") or None
    cookie_secure = (resolve("COOKIE_SECURE") or "").strip().lower() in ("1", "true", "yes", "on")
    auth_disabled = (resolve("AUTH_DISABLED") or "").strip().lower() in ("1", "true", "yes", "on")
    return Config(
        db_path=db_path,
        secret_key=secret_key,
        admin_password=admin_password,
        mock=mock,
        cookie_secure=cookie_secure,
        auth_disabled=auth_disabled,
    )
