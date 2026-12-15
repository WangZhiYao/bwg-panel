# KiwiVM REST API 参考手册

## 1. 概述

- **Base URL**：`https://api.64clouds.com/v1/`
- **认证方式**：每个请求需携带有效的 **VEID**（VPS ID）与对应的 **API KEY** 组合，例如：

  ```
  https://api.64clouds.com/v1/getServiceInfo?veid=YOUR_VEID&api_key=YOUR_API_KEY
  ```

- **请求方法**：所有参数均可通过 **GET 或 POST** 传递。
- **错误处理**：每个 API 调用都返回 `error` 变量；`error` 非 0 时，查看 `message` 变量获取详细错误信息。
- **凭据获取**：VEID 与 API KEY 在 KiwiVM 面板左侧菜单「API」页获取（"Show API Key" 按钮）；账号下所有实例的 API key 列表可通过 Billing Portal 的 CSV 导出功能获得。
- **返回格式**：JSON。

## 2. 速率限制

短时间内发起过多 API 调用时，KiwiVM API 可能会在几分钟内丢弃请求。可通过 `getRateLimitStatus` 监控剩余点数：

| 返回字段 | 说明 |
|---|---|
| `remaining_points_15min` | 当前 15 分钟窗口内可用的「点数」 |
| `remaining_points_24h` | 当前 24 小时窗口内可用的「点数」 |

## 3. API 调用一览

### 3.1 电源管理

| 调用 | 参数 | 说明 |
|---|---|---|
| `start` | 无 | 启动 VPS |
| `stop` | 无 | 停止 VPS |
| `restart` | 无 | 重启 VPS |
| `kill` | 无 | 强制停止卡死、无法正常关机的 VPS。慎用：未保存的数据将丢失 |

### 3.2 信息查询

| 调用 | 参数 | 说明 |
|---|---|---|
| `getServiceInfo` | 无 | 返回服务基本信息，字段见 §4.1 |
| `getLiveServiceInfo` | 无 | 返回 `getServiceInfo` 全部数据 + 实时详细状态。**注意：调用可能耗时最多 15 秒**，字段见 §4.2 |
| `getRawUsageStats` | 无 | 返回 KiwiVM「Detailed Statistics」页面展示的详细用量统计（二维数组） |
| `getAuditLog` | 无 | 返回 KiwiVM「Audit Log」页面展示的审计日志数组 |
| `getUsageGraphs` | 无 | **已废弃**，改用 `getRawUsageStats` |

### 3.3 系统与 OS

| 调用 | 参数 | 说明 |
|---|---|---|
| `getAvailableOS` | 无 | 返回 `installed`（当前安装的系统）与可用 OS 模板列表 |
| `reinstallOS` | `os` | 重装操作系统。`os` 取值来自 `getAvailableOS`。返回 `rootPassword`（新 root 密码）、`sshPort`、`sshKeys`、`sshKeysBrief`、`notificationEmail`（完成时通知邮箱） |
| `resetRootPassword` | 无 | 生成并设置新的 root 密码。返回 `password` |
| `setHostname` | `newHostname` | 设置新主机名 |
| `iso/mount` | `iso` | 设置从 ISO 镜像启动。调用后须将 VM 完全关机并重启 |
| `iso/unmount` | 无 | 移除 ISO 镜像，恢复从主存储启动。调用后须将 VM 完全关机并重启 |

### 3.4 SSH 密钥

| 调用 | 参数 | 说明 |
|---|---|---|
| `getSshKeys` | 无 | 返回 `ssh_keys_veid`（Hypervisor Vault 内的每 VM 密钥）、`ssh_keys_user`（Billing Portal 的每账号密钥）、`ssh_keys_preferred`（`reinstallOS` 时实际使用的密钥；每 VM 密钥总是覆盖每账号密钥）及对应的缩短显示版本 |
| `updateSshKeys` | `ssh_keys` | 更新 Hypervisor Vault 中的每 VM SSH 密钥。重装（`reinstallOS`）时写入 `/root/.ssh/authorized_keys`，并覆盖 Billing Portal 中设置的密钥 |

### 3.5 快照

| 调用 | 参数 | 说明 |
|---|---|---|
| `snapshot/create` | `description`（可选） | 创建快照。返回 `notificationEmail`（任务完成后通知的邮箱） |
| `snapshot/list` | 无 | 返回 `snapshots`：**空结果为 `[]`；有条目时为「fileName → 详情」对象**（fileName 即键）。详情含 `os`、`description`、`size`、`md5`、`sticky`、`purgesIn`、`uncompressed`、`downloadLink`、`downloadLinkSSL`，**不含 fileName/timestamp**——创建时间戳内嵌于文件名（如 `snapshot-auto-1796626625.tar.gz`）。数据怪癖（线上实测）：`description` 为 **base64** 编码、`size` 为**字符串**、`purgesIn` 单位为**秒** |
| `snapshot/delete` | `snapshot` | 按 `fileName` 删除快照（文件名可由 `snapshot/list` 获取） |
| `snapshot/restore` | `snapshot` | 按 `fileName` 恢复快照（**会覆盖 VPS 上的全部数据**） |
| `snapshot/toggleSticky` | `snapshot`, `sticky` | 设置/取消 sticky 属性（sticky 快照永不清除）。`sticky=1` 设置，`sticky=0` 取消 |
| `snapshot/export` | `snapshot` | 生成令牌（token），用于将快照迁移到另一实例 |
| `snapshot/import` | `sourceVeid`, `sourceToken` | 从另一实例导入快照。VEID 与 Token 均须事先通过对方实例的 `snapshot/export` 获取 |

### 3.6 备份

| 调用 | 参数 | 说明 |
|---|---|---|
| `backup/list` | 无 | 返回 `backups`：**「backupToken → {size, os, md5, timestamp}」对象**（2026-12-15 线上实测，非数组），条目按时间新→旧排列 |
| `backup/copyToSnapshot` | `backupToken` | 将 `backupToken` 对应的备份复制为可恢复的快照 |

### 3.7 网络

| 调用 | 参数 | 说明 |
|---|---|---|
| `ipv6/add` | 无 | 分配新的 IPv6 /64 子网。返回 `assigned_subnet` |
| `ipv6/delete` | `ip` | 释放指定的 IPv6 /64 子网 |
| `setPTR` | `ip`, `ptr` | 为 IP 设置 PTR（rDNS）记录 |
| `privateIp/getAvailableIps` | 无 | 返回可激活的空闲私有 IPv4 地址数组 `available_ips` |
| `privateIp/assign` | `ip`（可选） | 分配私有 IP；未指定时随机分配。返回 `assigned_ips` |
| `privateIp/delete` | `ip` | 删除私有 IP 地址 |

### 3.8 迁移

| 调用 | 参数 | 说明 |
|---|---|---|
| `migrate/getLocations` | 无 | 返回 `currentLocation`（当前位置 ID）、`locations`（可迁入位置 ID）、`descriptions`（友好描述）、`dataTransferMultipliers`（各位置的月流量倍率） |
| `migrate/start` | `location` | 开始迁移到新位置（传入位置 ID）。**注意：所有 IPv4 地址都会被更换**。返回 `notificationEmail`、`newIps`（新分配的 IP 数组） |
| `cloneFromExternalServer` | `externalServerIP`, `externalServerSSHport`, `externalServerRootPassword` | （仅 OVZ）克隆远程服务器或 VPS，参见面板「Migrate from another server」示例 |

### 3.9 Shell

| 调用 | 参数 | 说明 |
|---|---|---|
| `basicShell/cd` | `currentDir`, `newDir` | 模拟在 VPS 内切换目录（用于构建类 Basic shell 的界面）。返回 `pwd`（切换后 `pwd` 命令结果） |
| `basicShell/exec` | `command` | 在 VPS 上同步执行 shell 命令。返回 `error`（命令退出码）、`message`（控制台输出） |
| `shellScript/exec` | `script` | 在 VPS 上异步执行 shell 脚本。返回 `log`（输出日志文件名） |

### 3.10 封禁与政策

| 调用 | 参数 | 说明 |
|---|---|---|
| `getSuspensionDetails` | 无 | 返回 `suspension_count`（本日历年封禁次数）、`total_abuse_points`、`max_abuse_points`、`suspensions`（未决问题数组：`record_id` 案件 ID / `flag` 滥用类型 / `is_soft` 1=可通过 API 解封，0=须联系客服 / `evidence_record_id` / `abuse_points`）、`evidence`（投诉全文） |
| `getPolicyViolations` | 无 | 返回 `total_abuse_points`、`max_abuse_points`、`policy_violations` 数组（`record_id`、`timestamp`、`suspend_at` 未处理则封禁的时间、`flag`、`is_soft`、`abuse_points`、`evidence_data`） |
| `unsuspend` | `record_id` | 清除 `record_id` 对应的滥用问题并解封 VPS |
| `resolvePolicyViolation` | `record_id` | 标记政策违规已解决（避免服务被封禁所必需） |

### 3.11 通知

| 调用 | 参数 | 说明 |
|---|---|---|
| `kiwivm/getNotificationPreferences` | 无 | 返回 `email_preferences`（可用通知项及状态数组）、`notificationEmail`（当前通知邮箱） |
| `kiwivm/setNotificationPreferences` | `json_notification_preferences` | 修改通知偏好。参数为 JSON 数组（`preference_id: 0/1`）。返回 `submitted_email_preferences`（提交的变更）、`updated_email_preferences`（实际变更）、`friendly_descriptions`（偏好项友好描述） |

## 4. 主要返回字段说明

### 4.1 `getServiceInfo`

| 字段 | 说明 |
|---|---|
| `vm_type` | 虚拟化类型（`ovz` 或 `kvm`） |
| `hostname` | VPS 主机名 |
| `node_alias` | 物理节点内部昵称 |
| `node_location` | 物理位置（国家、州） |
| `location_ipv6_ready` | 当前位置是否支持 IPv6 |
| `plan` | 套餐名称 |
| `plan_disk` | 磁盘配额（字节） |
| `plan_ram` | 内存（字节） |
| `plan_swap` | SWAP（字节） |
| `os` | 操作系统 |
| `email` | 账号主邮箱 |
| `plan_monthly_data` | 月流量配额（字节）。**须乘以 `monthly_data_multiplier`** |
| `data_counter` | 本计费月已用流量（字节）。**须乘以 `monthly_data_multiplier`** |
| `monthly_data_multiplier` | 带宽计费系数（部分位置带宽更贵） |
| `data_next_reset` | 流量计数器重置时间（UNIX 时间戳） |
| `ip_addresses` | 分配的 IPv4 地址与 IPv6 /64 子网（数组） |
| `private_ip_addresses` | 分配的私有 IPv4 地址（数组） |
| `ip_nullroutes` | (D)DoS 攻击期间的 IP nullroute 信息（数组），见下 |
| `iso1` / `iso2` | 已挂载的镜像 #1 / #2（`iso2` 当前不支持） |
| `available_isos` | 可用 ISO 镜像数组 |
| `plan_max_ipv6s` | 套餐允许的最大 IPv6 /64 子网数 |
| `rdns_api_available` | 是否可通过 API 设置 rDNS |
| `plan_private_network_available` | 套餐是否支持私网功能 |
| `location_private_network_available` | 位置是否支持私网功能 |
| `ptr` | rDNS 记录（`ip => value` 二维数组） |
| `suspended` | VPS 是否被封禁 |
| `policy_violation` | 是否存在需要处理的活跃政策违规（见 `getPolicyViolations`） |
| `suspension_count` | 本日历年封禁次数 |
| `total_abuse_points` / `max_abuse_points` | 本日历年累计 / 套餐允许的最大滥用点数 |

`ip_nullroutes` 样例（IP 受攻击时）：

```
[ip_nullroutes] => Array
(
    [1.2.3.4] => Array
        (
            [nullroute_timestamp] => 1556678627    // 攻击开始
            [nullroute_duration_s] => 360          // nullroute 时长
            [log] => "Packet dump data of the attack (multi-line)"  // 攻击原始日志
        )
)
```

### 4.2 `getLiveServiceInfo`（按虚拟化类型返回）

**OVZ（OpenVZ）**：

| 字段 | 说明 |
|---|---|
| `vz_status` | OpenVZ beancounters、系统负载、进程数、打开文件数、socket 数、内存用量等 |
| `vz_quota` | 磁盘容量、inode 数与使用情况 |
| `is_cpu_throttled` | 0 = CPU 未限速；1 = 因高使用被限速（每 2 小时自动重置） |
| `ssh_port` | VPS 的 SSH 端口 |

**KVM**：

| 字段 | 说明 |
|---|---|
| `ve_status` | `Starting` / `Running` / `Stopped` |
| `ve_mac1` | 主网卡 MAC 地址 |
| `ve_used_disk_space_b` | 已占用（映射）磁盘空间（字节） |
| `ve_disk_quota_gb` | 磁盘镜像实际大小（GB） |
| `is_cpu_throttled` | 0 = CPU 未限速；1 = 被限速（每 2 小时自动重置） |
| `is_disk_throttled` | 0 = 磁盘 I/O 未限速；1 = 被限速（视持续 I/O 负载每 15–180 分钟自动重置） |
| `ssh_port` | VPS 的 SSH 端口（仅运行中返回） |
| `live_hostname` | VPS 内执行 `hostname` 命令的结果 |
| `load_average` | 原始负载平均值字符串 |
| `mem_available_kb` | 可用内存（KB） |
| `swap_total_kb` / `swap_available_kb` | Swap 总量 / 可用量（KB） |
| `screendump_png_base64` | VGA 控制台截图（base64 编码 PNG） |

## 5. 调用示例

### 5.1 PHP（官方示例）

```php
// Sample 1. Get information about server
$request = "https://api.64clouds.com/v1/getServiceInfo?veid=YOUR_VEID&api_key=YOUR_API_KEY";
$serviceInfo = json_decode(file_get_contents($request));
print_r($serviceInfo);

// Sample 2. Create a snapshot
$request = "https://api.64clouds.com/v1/snapshot/create?description=Automatic_Snapshot&veid=YOUR_VEID&api_key=YOUR_API_KEY";
$serviceInfo = json_decode(file_get_contents($request));
print_r($serviceInfo);

// Sample 3. Restart VPS
$request = "https://api.64clouds.com/v1/restart?veid=YOUR_VEID&api_key=YOUR_API_KEY";
$serviceInfo = json_decode(file_get_contents($request));
print_r($serviceInfo);

// Sample 4. Set PTR record
$request = "https://api.64clouds.com/v1/setPTR?ip=11.22.33.44&ptr=ns1.my.server.com&veid=YOUR_VEID&api_key=YOUR_API_KEY";
$serviceInfo = json_decode(file_get_contents($request));
print_r($serviceInfo);
```

### 5.2 wget / curl

```bash
# wget（GET）
wget -qO- "https://api.64clouds.com/v1/restart?veid=YOUR_VEID&api_key=YOUR_API_KEY"

# curl（POST）
curl -s "https://api.64clouds.com/v1/restart" \
     -d "veid=YOUR_VEID" \
     -d "api_key=YOUR_API_KEY"
```

## 6. 实测错误码（2026-12-15 线上验证）

| 错误码 | 含义 | 说明 |
|---|---|---|
| `788888` | 任务进行中，VE 被锁定 | 用户发起的异步任务（快照复制/创建、机房迁移、重装等）执行期间，该 VE 的**所有** API 调用返回此错误，任务完成后自动恢复。原文：*"A user-initiated maintenance task is currently in progress, and KiwiVM will remain locked until the task is fully completed."* |
| `731101` | `Name of snapshot is required` | snapshot/delete 缺 `snapshot` 参数（参数名错误即触发，勿用 `fileName`） |
| `731102` | `Failed to delete snapshot` | 快照不存在等删除失败 |
| `732101` / `732104` | 同上两态 | snapshot/toggleSticky 的参数缺失 / 操作失败 |
| `7` | 未找到 | mock 客户端模拟"文件不存在"用 |

> 注意：`snapshot/delete`、`snapshot/restore`、`snapshot/toggleSticky` 的文件名参数名为 **`snapshot`**（本表 731101 即误传 `fileName` 的实测证据）。
