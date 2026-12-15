<script setup lang="ts">
import { onMounted, ref } from 'vue'
import type { BackupRow, ServerSummary, Snapshot } from '../types'
import { ApiError, copyBackupToSnapshot, createSnapshot, deleteSnapshot, getBackups, getSnapshots, restoreSnapshot, toggleSnapshotSticky } from '../api'
import { humanBytes, snapshotTime } from '../format'
import ConfirmDialog from './ConfirmDialog.vue'
import Icon from './Icon.vue'
import { toast } from '../toast'

const props = defineProps<{ server: ServerSummary }>()
const emit = defineEmits<{ close: []; changed: [] }>()

const snapshots = ref<Snapshot[] | null>(null)
const errorText = ref('')
const creating = ref(false)
const askCreate = ref(false)
const askDelete = ref<Snapshot | null>(null)
const askRestore = ref<Snapshot | null>(null)
const busyFile = ref('')
// 备份按需加载：切换到备份标签才拉取（省 API 点数）
const tab = ref<'snapshots' | 'backups'>('snapshots')
const backups = ref<BackupRow[] | null>(null)
const backupsError = ref('')
const askCopy = ref<BackupRow | null>(null)
const copying = ref(false)

function errMsg(e: unknown): string {
  return e instanceof ApiError ? e.message : '网络错误'
}

async function load() {
  errorText.value = ''
  try {
    snapshots.value = (await getSnapshots(props.server.id)).snapshots
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : '加载失败'
  }
}

onMounted(load)

function switchTab(t: 'snapshots' | 'backups') {
  tab.value = t
  if (t === 'backups' && backups.value === null && !backupsError.value) loadBackups()
}

async function loadBackups() {
  backupsError.value = ''
  try {
    backups.value = (await getBackups(props.server.id)).backups
  } catch (e) {
    backupsError.value = e instanceof ApiError ? e.message : '加载失败'
  }
}

async function doCreate(description: string) {
  if (creating.value) return
  creating.value = true
  try {
    const r = await createSnapshot(props.server.id, description.trim() || undefined)
    toast(`快照已创建：${r.fileName}`)
    askCreate.value = false
    await load()
  } catch (e) {
    toast(errMsg(e), 'danger')
  } finally {
    creating.value = false
  }
}

async function doDelete() {
  const snap = askDelete.value
  if (!snap || busyFile.value) return
  busyFile.value = snap.fileName
  try {
    await deleteSnapshot(props.server.id, snap.fileName)
    toast(`已删除 ${snap.fileName}`)
    askDelete.value = null
    await load()
  } catch (e) {
    toast(errMsg(e), 'danger')
  } finally {
    busyFile.value = ''
  }
}

async function doRestore(typed: string) {
  const snap = askRestore.value
  if (!snap || busyFile.value) return
  busyFile.value = snap.fileName
  try {
    await restoreSnapshot(props.server.id, snap.fileName, typed)
    toast('恢复任务已提交，完成后服务器会自动重启')
    askRestore.value = null
    emit('changed')
    emit('close')
  } catch (e) {
    toast(errMsg(e), 'danger')
  } finally {
    busyFile.value = ''
  }
}

async function doToggleSticky(snap: Snapshot) {
  if (busyFile.value) return
  busyFile.value = snap.fileName
  try {
    await toggleSnapshotSticky(props.server.id, snap.fileName, !snap.sticky)
    toast(snap.sticky
      ? `已取消 ${snap.fileName} 的永久保留`
      : `${snap.fileName} 已设为永久保留，不会被自动清理`)
    await load()
  } catch (e) {
    toast(errMsg(e), 'danger')
  } finally {
    busyFile.value = ''
  }
}

async function doCopy() {
  const b = askCopy.value
  if (!b || copying.value) return
  copying.value = true
  try {
    await copyBackupToSnapshot(props.server.id, b.backupToken)
    // copyToSnapshot 是 KiwiVM 侧异步任务：复制期间该服务器的 API 会短暂锁定（788888）
    toast('复制任务已提交；KiwiVM 复制完成前该服务器接口会短暂锁定，稍后刷新查看新快照')
    askCopy.value = null
    await Promise.all([
      loadBackups(),
      snapshots.value !== null ? load() : null,  // 复制新增了快照，已加载则刷新
    ])
  } catch (e) {
    toast(errMsg(e), 'danger')
  } finally {
    copying.value = false
  }
}
</script>

<template>
  <div class="snapshot-backdrop" @click.self="!creating && emit('close')">
    <section class="snapshot-dialog" role="dialog" aria-modal="true" aria-label="快照与备份管理">
      <header class="dialog-head">
        <div>
          <h3>快照与备份</h3>
          <p class="sub">
            {{ server.name }}<template v-if="server.ip_addresses?.[0]"> · {{ server.ip_addresses[0] }}</template>
          </p>
        </div>
        <div class="head-actions">
          <button v-if="tab === 'snapshots'" class="create" :disabled="creating" @click="askCreate = true">新建</button>
          <button class="close" aria-label="关闭" :disabled="creating" @click="emit('close')">
            <Icon name="x" :size="18" />
          </button>
        </div>
      </header>

      <div class="tabs" role="tablist" aria-label="快照或备份">
        <button
          role="tab" :aria-selected="tab === 'snapshots'"
          :class="{ on: tab === 'snapshots' }" @click="switchTab('snapshots')"
        >快照</button>
        <button
          role="tab" :aria-selected="tab === 'backups'"
          :class="{ on: tab === 'backups' }" @click="switchTab('backups')"
        >备份</button>
      </div>

      <div v-if="tab === 'snapshots' && snapshots === null && !errorText" class="skeleton-list" aria-busy="true">
        <div v-for="n in 2" :key="n" class="skeleton-row">
          <span class="sk sk-name" /><span class="sk sk-meta" />
        </div>
      </div>
      <div v-else-if="tab === 'snapshots' && errorText" class="hint">
        <p>{{ errorText }}</p>
        <button class="retry" @click="load">重试</button>
      </div>
      <p v-else-if="tab === 'snapshots' && !snapshots!.length" class="hint">还没有快照</p>
      <ul v-else-if="tab === 'snapshots'" class="list">
        <li
          v-for="snap in snapshots" :key="snap.fileName"
          class="snapshot-row" :class="{ busy: busyFile === snap.fileName }"
        >
          <div class="info">
            <b class="num">{{ snap.fileName }}<span v-if="snap.sticky" class="pin">永久保留</span></b>
            <span class="meta num">
              {{ snapshotTime(snap.timestamp) }} · {{ humanBytes(snap.size) }}<template v-if="snap.description"> · {{ snap.description }}</template>
              <template v-if="!snap.sticky && snap.purgesIn != null"> · {{ snap.purgesIn }} 天后自动清理</template>
            </span>
          </div>
          <div class="ops">
            <button
              class="op" :disabled="busyFile === snap.fileName"
              :title="snap.sticky ? '取消永久保留，恢复自动清理' : '设为永久保留，不会被自动清理'"
              @click="doToggleSticky(snap)"
            >{{ snap.sticky ? '取消保留' : '保留' }}</button>
            <button class="op" :disabled="busyFile === snap.fileName" @click="askRestore = snap">恢复</button>
            <button class="op del" :disabled="busyFile === snap.fileName" @click="askDelete = snap">删除</button>
          </div>
        </li>
      </ul>
      <div v-else-if="tab === 'backups' && backups === null && !backupsError" class="skeleton-list" aria-busy="true">
        <div v-for="n in 2" :key="n" class="skeleton-row">
          <span class="sk sk-name" /><span class="sk sk-meta" />
        </div>
      </div>
      <div v-else-if="tab === 'backups' && backupsError" class="hint">
        <p>{{ backupsError }}</p>
        <button class="retry" @click="loadBackups">重试</button>
      </div>
      <p v-else-if="tab === 'backups' && !backups!.length" class="hint">还没有自动备份</p>
      <ul v-else-if="tab === 'backups'" class="list">
        <li
          v-for="b in backups" :key="b.backupToken"
          class="snapshot-row" :class="{ busy: copying && askCopy?.backupToken === b.backupToken }"
        >
          <div class="info">
            <b class="num">{{ b.backupToken }}</b>
            <span class="meta num">
              {{ snapshotTime(b.timestamp) }} · {{ humanBytes(b.size) }}<template v-if="b.os"> · {{ b.os }}</template>
            </span>
          </div>
          <div class="ops">
            <button class="op" :disabled="copying" @click="askCopy = b">转为快照</button>
          </div>
        </li>
      </ul>
      <p v-if="tab === 'snapshots'" class="snapshot-hint">恢复快照会覆盖当前磁盘数据，需要输入服务器昵称确认。</p>
      <p v-else class="snapshot-hint">自动备份由 KiwiVM 每日生成并滚动覆盖；转为快照后才能长期保留并恢复。</p>

      <ConfirmDialog
        v-if="askCreate"
        title="新建快照"
        :message="`为「${server.name}」创建一个磁盘快照。`"
        confirm-text="创建快照"
        :input="{ label: '描述（可选）', placeholder: '例如：系统升级前' }"
        :busy="creating"
        @confirm="doCreate" @cancel="askCreate = false"
      />
      <ConfirmDialog
        v-if="askDelete"
        title="删除快照？"
        :message="`将删除 ${askDelete.fileName}，删除后不可恢复。`"
        confirm-text="删除" danger :busy="busyFile === askDelete.fileName"
        @confirm="doDelete" @cancel="askDelete = null"
      />
      <ConfirmDialog
        v-if="askRestore"
        :title="`从快照恢复 ${askRestore.fileName}`"
        :message="`恢复会覆盖当前磁盘数据并重启「${server.name}」。`"
        confirm-text="恢复" danger
        :strong="{ label: '输入服务器昵称确认', expected: server.name }"
        :busy="busyFile === askRestore.fileName"
        @confirm="doRestore" @cancel="askRestore = null"
      />
      <ConfirmDialog
        v-if="askCopy"
        title="备份转为快照"
        :message="`将备份 ${askCopy.backupToken} 复制为快照，之后可在「快照」标签下恢复。源备份保留。`"
        confirm-text="转为快照"
        :busy="copying"
        @confirm="doCopy" @cancel="askCopy = null"
      />
    </section>
  </div>
</template>

<style scoped>
.snapshot-backdrop {
  position: fixed; inset: 0; z-index: 50;
  display: flex; align-items: center; justify-content: center;
  padding: 24px; background: rgb(32 33 36 / 0.32);
  backdrop-filter: blur(2px); -webkit-backdrop-filter: blur(2px);
}
.snapshot-dialog {
  width: min(500px, 100%); max-height: calc(100vh - 48px);
  display: flex; flex-direction: column; overflow: hidden;
  background: var(--surface); border-radius: var(--radius-2xl);
  box-shadow: var(--shadow-lg);
}
.dialog-head {
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  padding: 22px 22px 14px;
}
.dialog-head h3 { margin: 0; font-size: 18px; font-weight: 600; letter-spacing: -0.02em; }
.sub { margin: 3px 0 0; font-size: 11.5px; color: var(--ink-2); }
.head-actions { display: flex; align-items: center; gap: 8px; flex: none; }
.tabs {
  display: flex; gap: 4px; margin: 0 22px 10px; padding: 4px;
  background: var(--surface-low); border-radius: 999px;
}
.tabs button {
  flex: 1; height: 30px; border: 0; border-radius: 999px;
  background: transparent; color: var(--ink-2); font-size: 12px; font-weight: 500;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.tabs button:hover { color: var(--ink); }
.tabs button.on { background: var(--surface); color: var(--primary-deep); font-weight: 600; box-shadow: var(--shadow-xs); }
.tabs button:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.create {
  height: 30px; padding: 0 12px; border: 0; border-radius: 999px;
  background: var(--primary); color: var(--on-primary); font-size: 11.5px; font-weight: 600;
  transition: background-color 0.15s ease;
}
.create:hover:not(:disabled) { background: var(--primary-strong); }
.create:disabled { opacity: 0.45; cursor: not-allowed; }
.close {
  width: 36px; height: 36px; border: 0; border-radius: 50%;
  background: transparent; color: var(--ink-2);
  display: inline-flex; align-items: center; justify-content: center;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.close:hover:not(:disabled) { background: var(--surface-high); color: var(--ink); }
.close:disabled { opacity: 0.45; cursor: not-allowed; }
.create:focus-visible, .close:focus-visible, .op:focus-visible, .retry:focus-visible {
  outline: 2px solid var(--primary); outline-offset: 2px;
}
.list {
  margin: 0; padding: 4px 16px 8px; list-style: none;
  display: flex; flex-direction: column; gap: 8px; overflow-y: auto;
}
.snapshot-row {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 12px 14px; border-radius: 14px; background: var(--surface-low);
}
.snapshot-row.busy { opacity: 0.55; }
.info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.info b {
  font-size: 12px; font-weight: 500; color: var(--ink);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.pin {
  margin-left: 8px; padding: 1px 8px; border-radius: 999px;
  background: var(--warn-bg); color: var(--warn);
  font-size: 10px; font-weight: 550; vertical-align: 1px;
}
.meta {
  font-size: 11px; color: var(--ink-2);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.ops { display: flex; gap: 6px; flex: none; }
.op {
  height: 30px; padding: 0 12px; border: 0; border-radius: 999px;
  background: var(--surface); color: var(--ink-2); font-size: 11.5px;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.op:hover:not(:disabled) { background: var(--surface-high); color: var(--ink); }
.op.del { background: var(--danger-bg); color: var(--danger); }
.op.del:hover:not(:disabled) { background: #ffcdd0; color: var(--danger); }
.op:disabled { opacity: 0.45; cursor: not-allowed; }
.snapshot-hint { margin: 0; padding: 10px 24px 20px; font-size: 11px; color: var(--ink-2); }
.hint {
  margin: 0; padding: 30px 20px; text-align: center; font-size: 12.5px; color: var(--ink-2);
  display: flex; flex-direction: column; align-items: center; gap: 10px;
}
.hint p { margin: 0; }
.retry {
  height: 30px; padding: 0 14px; border: 0; border-radius: 999px;
  background: var(--surface-2); color: var(--ink-2); font-size: 12px;
}
.retry:hover { background: var(--surface-high); color: var(--ink); }
.skeleton-list { padding: 4px 16px 8px; display: flex; flex-direction: column; gap: 8px; }
.skeleton-row {
  display: flex; flex-direction: column; gap: 7px;
  padding: 14px; border-radius: 14px; background: var(--surface-low);
}
.sk {
  display: block; height: 11px; border-radius: 6px;
  background: linear-gradient(90deg, var(--surface-high) 25%, var(--surface) 37%, var(--surface-high) 63%);
  background-size: 400% 100%; animation: shimmer 1.4s ease infinite;
}
.sk-name { width: 58%; height: 12px; }
.sk-meta { width: 38%; }
@keyframes shimmer {
  from { background-position: 100% 0; }
  to { background-position: 0 0; }
}
@media (prefers-reduced-motion: reduce) { .sk { animation: none; } }
</style>
