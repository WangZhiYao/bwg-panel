# BWG Panel 前端

基于 Vue 3、Vite、TypeScript 与 ECharts 的单页应用。构建产物 `dist/` 由后端 FastAPI 同源托管，无需配置 CORS。

## 开发

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173，/api 代理到 127.0.0.1:8000（需先启动后端）
```

## 测试与构建

```powershell
npm run test       # Vitest，测试与源码同目录（*.test.ts）
npm run build      # vue-tsc 类型检查 + vite build，产物位于 dist/；后端重启后 GET / 返回 SPA
```

## 结构

- `src/api.ts`：后端接口封装（扁平错误统一转为 ApiError，区分 204 与网络错误）
- `src/router.ts`：路由与登录守卫（未授权重定向到 /login，网络瞬断时放行）
- `src/format.ts`：格式化纯函数（humanBytes / pct / 倒计时 / 点数 / 消耗节奏标签）
- `src/chart-theme.ts`：ECharts 主题
- `src/views/`：Login / Dashboard / Trends / Alerts / OpsLog / Settings
- `src/components/`：`ServerCard.vue`（双卡总览，内嵌 TrafficRing / ResourceBar）、`SnapshotMenu.vue`（快照管理菜单）、`TopBar.vue`（顶栏）、`ConfirmDialog.vue`（强确认弹窗）
- `src/tokens.css`：设计令牌的唯一定义处，修改主题只需改动该文件
