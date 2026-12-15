#!/bin/sh
set -e

# 一键部署时用户常用 `-v ./data:/data` 挂载宿主机目录（通常是 root 所有），
# 先以 root 修正数据目录权限，再降权到容器内 bwgpanel 用户运行应用。
if [ "$(id -u)" = "0" ]; then
  db_path="${DB_PATH:-/data/panel.db}"
  data_dir="$(dirname "$db_path")"
  mkdir -p "$data_dir"
  chown -R bwgpanel:bwgpanel "$data_dir"
  exec setpriv --reuid=bwgpanel --regid=bwgpanel --clear-groups "$@"
fi

exec "$@"
