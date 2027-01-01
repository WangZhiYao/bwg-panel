<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ApiError, createServer, deleteServer, getSettings, getServers,
  putSettings, sendTestEmail, testBark, updateServer,
} from '../api'
import type { PanelSettings, ServerSummary, SettingsUpdate } from '../types'
import { toast } from '../toast'
import TopBar from '../components/TopBar.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import Icon from '../components/Icon.vue'
import SelectMenu, { type SelectOption } from '../components/SelectMenu.vue'

const loading = ref(true)
const failed = ref(false)
const savingGeneral = ref(false)
type SaveSection = 'alerts' | 'smtp' | 'bark'
const savingSection = ref<SaveSection | null>(null)
const testing = ref(false)
const testingBark = ref(false)
const confirmBarkClear = ref(false)
const clearingBark = ref(false)
const settingsBusy = computed(() =>
  savingGeneral.value || savingSection.value !== null || testing.value || testingBark.value || confirmBarkClear.value)
const servers = ref<ServerSummary[]>([])
const passSet = ref(false)
const barkKeySet = ref(false)

const form = reactive({
  smtp_host: '',
  smtp_port: 465,
  smtp_user: '',
  smtp_pass: '',            // 只写：空 = 不修改
  smtp_from: '',
  smtp_to: '',              // 逗号分隔输入
  bark_server: 'https://api.day.app',
  bark_key: '',
  bark_group: 'bwg-panel',
  bark_level: '',
  threshold_warn: 80,       // 界面百分比，提交转小数
  threshold_critical: 95,
  threshold_disk: 90,
  threshold_mem: 90,
  alert_duration_seconds: 300,
  sample_interval_seconds: 300,
  timezone: 'Asia/Shanghai',
  traffic_display: 'remain' as 'remain' | 'used',
  traffic_pace: 'on' as 'on' | 'off',
})

const trafficDisplayOptions: SelectOption[] = [
  { value: 'remain', label: '剩余' },
  { value: 'used', label: '已用' },
]
const trafficPaceOptions: SelectOption[] = [
  { value: 'on', label: '开' },
  { value: 'off', label: '关' },
]
const barkLevelOptions: SelectOption[] = [
  { value: '', label: '不传' },
  { value: 'active', label: 'active' },
  { value: 'timeSensitive', label: 'timeSensitive' },
  { value: 'passive', label: 'passive' },
  { value: 'critical', label: 'critical' },
]

function setTrafficDisplay(v: string | number | null) {
  if (v === 'remain' || v === 'used') void saveGeneralSetting('traffic_display', v)
}
function setTrafficPace(v: string | number | null) {
  if (v === 'on' || v === 'off') void saveGeneralSetting('traffic_pace', v)
}
function setBarkLevel(v: string | number | null) {
  form.bark_level = v == null ? '' : String(v)
}

/** 通用卡片是即时生效的偏好项：改完立即 PUT 单字段，失败回滚并提示。 */
async function saveGeneralSetting(
  field: 'traffic_display' | 'traffic_pace',
  value: 'remain' | 'used' | 'on' | 'off',
) {
  if (settingsBusy.value) return
  const previous = form[field]
  if (previous === value) return
  if (field === 'traffic_display') form.traffic_display = value as 'remain' | 'used'
  else form.traffic_pace = value as 'on' | 'off'
  savingGeneral.value = true
  try {
    const patch: SettingsUpdate = field === 'traffic_display'
      ? { traffic_display: value as 'remain' | 'used' }
      : { traffic_pace: value as 'on' | 'off' }
    const s = await putSettings(patch)
    form.traffic_display = s.traffic_display === 'used' ? 'used' : 'remain'
    form.traffic_pace = s.traffic_pace === 'off' ? 'off' : 'on'
  } catch (e) {
    if (field === 'traffic_display') form.traffic_display = previous as 'remain' | 'used'
    else form.traffic_pace = previous as 'on' | 'off'
    toast(e instanceof ApiError ? e.message : '保存失败', 'danger')
  } finally {
    savingGeneral.value = false
  }
}

function fillForm(s: PanelSettings) {
  form.smtp_host = s.smtp_host
  form.smtp_port = s.smtp_port
  form.smtp_user = s.smtp_user
  form.smtp_pass = ''
  form.smtp_from = s.smtp_from
  form.smtp_to = s.smtp_to.join(', ')
  form.bark_server = s.bark_server
  form.bark_key = ''
  form.bark_group = s.bark_group
  form.bark_level = s.bark_level
  form.threshold_warn = Math.round(s.threshold_warn * 100)
  form.threshold_critical = Math.round(s.threshold_critical * 100)
  form.threshold_disk = Math.round(s.threshold_disk * 100)
  form.threshold_mem = Math.round(s.threshold_mem * 100)
  form.alert_duration_seconds = s.alert_duration_seconds
  form.sample_interval_seconds = s.sample_interval_seconds
  form.timezone = s.timezone
  form.traffic_display = s.traffic_display === 'used' ? 'used' : 'remain'
  form.traffic_pace = s.traffic_pace === 'off' ? 'off' : 'on'
  passSet.value = s.smtp_pass_set
  barkKeySet.value = s.bark_key_set
}

async function reload() {
  try {
    const [s, list] = await Promise.all([getSettings(), getServers()])
    fillForm(s)
    servers.value = list
    failed.value = false
  } catch {
    failed.value = true
    toast('设置加载失败', 'danger')
  } finally {
    loading.value = false
  }
}

onMounted(reload)

function applySection(section: SaveSection, s: PanelSettings) {
  if (section === 'alerts') {
    form.threshold_warn = Math.round(s.threshold_warn * 100)
    form.threshold_critical = Math.round(s.threshold_critical * 100)
    form.threshold_disk = Math.round(s.threshold_disk * 100)
    form.threshold_mem = Math.round(s.threshold_mem * 100)
    form.alert_duration_seconds = s.alert_duration_seconds
    form.sample_interval_seconds = s.sample_interval_seconds
    form.timezone = s.timezone
  } else if (section === 'smtp') {
    form.smtp_host = s.smtp_host
    form.smtp_port = s.smtp_port
    form.smtp_user = s.smtp_user
    form.smtp_pass = ''
    form.smtp_from = s.smtp_from
    form.smtp_to = s.smtp_to.join(', ')
    passSet.value = s.smtp_pass_set
  } else {
    form.bark_server = s.bark_server
    form.bark_key = ''
    form.bark_group = s.bark_group
    form.bark_level = s.bark_level
    barkKeySet.value = s.bark_key_set
  }
}

function sectionPayload(section: SaveSection): SettingsUpdate {
  if (section === 'alerts') {
    return {
      threshold_warn: form.threshold_warn / 100,
      threshold_critical: form.threshold_critical / 100,
      threshold_disk: form.threshold_disk / 100,
      threshold_mem: form.threshold_mem / 100,
      alert_duration_seconds: form.alert_duration_seconds,
      sample_interval_seconds: form.sample_interval_seconds,
      timezone: form.timezone.trim(),
    }
  }
  if (section === 'smtp') {
    return {
      smtp_host: form.smtp_host.trim(),
      smtp_port: form.smtp_port,
      smtp_user: form.smtp_user.trim(),
      smtp_pass: form.smtp_pass || undefined,
      smtp_from: form.smtp_from.trim(),
      smtp_to: form.smtp_to.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
    }
  }
  return {
    bark_server: form.bark_server.trim(),
    bark_key: form.bark_key.trim() || undefined,
    bark_group: form.bark_group.trim(),
    bark_level: form.bark_level.trim(),
  }
}

async function saveSection(section: SaveSection): Promise<boolean> {
  if (settingsBusy.value) return false
  savingSection.value = section
  try {
    const s = await putSettings(sectionPayload(section))
    applySection(section, s)
    toast('设置已保存')
    return true
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '保存失败', 'danger')
    return false
  } finally {
    savingSection.value = null
  }
}

async function testEmail() {
  if (!(await saveSection('smtp'))) return  // 测试前先保存 SMTP 配置：测的就是当前邮件设置
  testing.value = true
  try {
    await sendTestEmail()
    toast('测试邮件已发出，请查收')
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '发送失败', 'danger')
  } finally {
    testing.value = false
  }
}

async function sendTestBark() {
  if (!(await saveSection('bark'))) return
  testingBark.value = true
  try {
    await testBark()
    toast('测试推送已发出，请在设备上查收')
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '发送失败', 'danger')
  } finally {
    testingBark.value = false
  }
}

async function clearBarkKey() {
  if (!confirmBarkClear.value || clearingBark.value) return
  clearingBark.value = true
  try {
    const s = await putSettings({ bark_key: '' })
    barkKeySet.value = s.bark_key_set
    form.bark_key = ''
    confirmBarkClear.value = false
    toast('已清除 Key 并停用 Bark')
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '停用 Bark 失败', 'danger')
  } finally {
    clearingBark.value = false
  }
}

// ---------- 服务器管理 ----------

const adding = ref(false)
const addForm = reactive({ name: '', veid: '', api_key: '' })

async function addServer() {
  if (adding.value) return
  adding.value = true
  try {
    const s = await createServer({
      name: addForm.name.trim(), veid: addForm.veid.trim(), api_key: addForm.api_key.trim(),
    })
    servers.value.push(s)
    addForm.name = addForm.veid = addForm.api_key = ''
    toast(`已添加 ${s.name}`)
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '添加失败', 'danger')
  } finally {
    adding.value = false
  }
}

const editing = ref<ServerSummary | null>(null)
const editBusy = ref(false)
const editForm = reactive({ name: '', veid: '', api_key: '' })

function startEdit(s: ServerSummary) {
  editing.value = s
  editForm.name = s.name
  editForm.veid = s.veid
  editForm.api_key = ''
}

async function saveEdit() {
  if (!editing.value || editBusy.value) return
  editBusy.value = true
  try {
    const s = await updateServer(editing.value.id, {
      name: editForm.name.trim(),
      veid: editForm.veid.trim(),
      api_key: editForm.api_key.trim() || undefined,
    })
    const i = servers.value.findIndex((x) => x.id === s.id)
    if (i >= 0) servers.value[i] = s
    editing.value = null
    toast('已保存')
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '保存失败', 'danger')
  } finally {
    editBusy.value = false
  }
}

const deleting = ref<ServerSummary | null>(null)
const deleteBusy = ref(false)

async function doDelete() {
  if (!deleting.value || deleteBusy.value) return
  deleteBusy.value = true
  const target = deleting.value          // await 会打断 .value 的类型收窄，先取快照
  try {
    await deleteServer(target.id)
    servers.value = servers.value.filter((x) => x.id !== target.id)
    deleting.value = null
    toast('已删除')
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '删除失败', 'danger')
  } finally {
    deleteBusy.value = false
  }
}
</script>

<template>
  <div class="page grid-bg">
    <TopBar />
    <main>
      <div class="page-head"><div><h1>设置</h1><p class="sub">告警、采样与通知</p></div></div>

      <div v-if="loading" class="skeleton-panel" aria-busy="true" aria-label="正在加载设置">
        <div class="panel sk-panel">
          <span class="sk sk-heading" />
          <div class="sk-grid">
            <span v-for="n in 6" :key="n" class="sk sk-field" />
          </div>
        </div>
        <div class="panel sk-panel">
          <span class="sk sk-heading" />
          <div class="sk-grid">
            <span v-for="n in 6" :key="n" class="sk sk-field" />
          </div>
        </div>
      </div>
      <p v-else-if="failed" class="tip">
        设置加载失败 —— <a role="button" tabindex="0" @click="reload" @keydown.enter.prevent="reload">重试</a>
      </p>
      <template v-else>
        <section class="panel form-panel" aria-labelledby="settings-general-title">
          <div class="panel-head"><div><h2 id="settings-general-title">通用</h2><p class="sub">额度展示 · 更改即时生效</p></div></div>
          <div class="divider" />
          <div class="fields two">
            <div class="field">
              <span class="field-label">额度显示</span>
              <SelectMenu
                :model-value="form.traffic_display"
                :options="trafficDisplayOptions"
                aria-label="额度显示"
                :disabled="settingsBusy"
                @update:model-value="setTrafficDisplay"
              />
            </div>
            <div class="field">
              <span class="field-label">额度消耗节奏</span>
              <SelectMenu
                :model-value="form.traffic_pace"
                :options="trafficPaceOptions"
                aria-label="额度消耗节奏"
                :disabled="settingsBusy"
                @update:model-value="setTrafficPace"
              />
            </div>
          </div>
        </section>

        <form class="panel form-panel" data-section="alerts" @submit.prevent="saveSection('alerts')">
          <div class="panel-head"><div><h2>告警与采样</h2><p class="sub">阈值与采集周期</p></div></div>
          <div class="divider" />
          <div class="fields">
            <label>流量预警阈值（%）<input v-model.number="form.threshold_warn" type="number" min="1" max="99" aria-label="预警阈值%" required></label>
            <label>流量超限阈值（%）<input v-model.number="form.threshold_critical" type="number" min="2" max="99" aria-label="超限阈值%" required></label>
            <label>磁盘告警阈值（%）<input v-model.number="form.threshold_disk" type="number" min="50" max="99" aria-label="磁盘阈值%" required></label>
            <label>内存告警阈值（%）<input v-model.number="form.threshold_mem" type="number" min="50" max="99" aria-label="内存阈值%" required></label>
            <label>
              <span>告警持续时长（秒，0–3600）
                <span class="info" tabindex="0"><Icon name="info" :size="13" /><span class="tip-box">掉线/磁盘/内存需连续异常满该时长才告警（300 秒 ≈ 连续 2 轮采样），中途回落则重新计时；0 = 立即告警。</span></span>
              </span>
              <input v-model.number="form.alert_duration_seconds" type="number" min="0" max="3600" step="1" aria-label="告警持续时长秒" required>
            </label>
            <label>采样间隔（秒，60–3600）<input v-model.number="form.sample_interval_seconds" type="number" min="60" max="3600" step="10" aria-label="采样间隔秒" required></label>
            <label class="span-all">时区（日耗分桶）<input v-model="form.timezone" placeholder="Asia/Shanghai" aria-label="时区" required></label>
          </div>
          <div class="actions">
            <button type="submit" class="btn primary" :disabled="settingsBusy" aria-label="保存告警与采样设置">{{ savingSection === 'alerts' ? '保存中…' : '保存' }}</button>
          </div>
        </form>

        <form class="panel form-panel" data-section="smtp" @submit.prevent="saveSection('smtp')">
          <div class="panel-head"><div><h2>邮件通知（SMTP）</h2><p class="sub">告警触发与恢复邮件</p></div></div>
          <div class="divider" />
          <div class="fields two">
            <label>SMTP 主机<input v-model="form.smtp_host" placeholder="smtp.example.com" aria-label="SMTP 主机"></label>
            <label>端口<input v-model.number="form.smtp_port" type="number" min="1" max="65535" aria-label="SMTP 端口" required></label>
            <label>账号<input v-model="form.smtp_user" placeholder="panel@example.com" aria-label="SMTP 账号"></label>
            <label>密码 / 授权码<input v-model="form.smtp_pass" type="password" :placeholder="passSet ? '已保存，留空保持不变' : '未设置'" autocomplete="new-password" aria-label="SMTP 密码"></label>
            <label>发信地址（留空同账号）<input v-model="form.smtp_from" placeholder="panel@example.com" aria-label="发信地址"></label>
            <label>收件人（逗号分隔）<input v-model="form.smtp_to" placeholder="me@example.com" aria-label="收件人"></label>
          </div>
          <div class="actions">
            <button type="submit" class="btn primary" :disabled="settingsBusy" aria-label="保存邮件通知设置">{{ savingSection === 'smtp' ? '保存中…' : '保存' }}</button>
            <button type="button" class="btn" :disabled="settingsBusy" @click="testEmail">{{ testing ? '发送中…' : '发送测试邮件（先保存）' }}</button>
          </div>
        </form>

        <form class="panel form-panel" data-section="bark" @submit.prevent="saveSection('bark')">
          <div class="panel-head"><div><h2>Bark 推送</h2><p class="sub">已配置的通道都会收到告警，SMTP 与 Bark 互不影响</p></div></div>
          <div class="divider" />
          <div class="fields two">
            <label>服务器<input v-model="form.bark_server" placeholder="https://api.day.app" aria-label="Bark 服务器"></label>
            <label>Device Key<input v-model="form.bark_key" type="password" :placeholder="barkKeySet ? '已保存，留空保持不变' : '未设置'" autocomplete="new-password" aria-label="Bark Device Key"></label>
            <label>分组<input v-model="form.bark_group" placeholder="bwg-panel" aria-label="Bark 分组"></label>
            <div class="field">
              <span class="field-label">级别</span>
              <SelectMenu
                :model-value="form.bark_level"
                :options="barkLevelOptions"
                aria-label="Bark 级别"
                :disabled="settingsBusy"
                @update:model-value="setBarkLevel"
              />
            </div>
          </div>
          <div class="actions">
            <button type="submit" class="btn primary" :disabled="settingsBusy" aria-label="保存 Bark 设置">{{ savingSection === 'bark' ? '保存中…' : '保存' }}</button>
            <button type="button" class="btn" :disabled="settingsBusy" @click="sendTestBark">{{ testingBark ? '发送中…' : '发送测试推送（先保存）' }}</button>
            <button v-if="barkKeySet" type="button" class="btn danger" :disabled="settingsBusy" @click="confirmBarkClear = true">清除 Key 并停用 Bark</button>
          </div>
        </form>

        <section class="panel server-panel">
          <div class="panel-head"><div><h2>服务器</h2><p class="sub">KiwiVM 凭证仅保存在后端</p></div></div>
          <table class="tbl">
            <thead><tr><th>昵称</th><th>VEID</th><th class="th-ops">操作</th></tr></thead>
            <tbody>
              <tr v-for="s in servers" :key="s.id" :class="{ editing: editing && editing.id === s.id }">
                <template v-if="editing && editing.id === s.id">
                  <td>
                    <div class="edit-stack">
                      <label class="edit-label">昵称<input v-model="editForm.name" aria-label="昵称"></label>
                      <label class="edit-label">API Key<input v-model="editForm.api_key" type="password" placeholder="不修改请留空" aria-label="API Key"></label>
                    </div>
                  </td>
                  <td><label class="edit-label">VEID<input v-model="editForm.veid" aria-label="VEID"></label></td>
                  <td class="ops">
                    <button class="btn primary sm" :disabled="editBusy" @click="saveEdit">保存</button>
                    <button class="btn sm" :disabled="editBusy" @click="editing = null">取消</button>
                  </td>
                </template>
                <template v-else>
                  <td class="server-name">{{ s.name }}</td>
                  <td class="num">{{ s.veid }}</td>
                  <td class="ops">
                    <button class="btn sm" @click="startEdit(s)">编辑</button>
                    <button class="btn sm danger" @click="deleting = s">删除</button>
                  </td>
                </template>
              </tr>
              <tr v-if="!servers.length"><td colspan="3" class="empty">还没有服务器</td></tr>
            </tbody>
          </table>
          <form class="add" @submit.prevent="addServer">
            <input v-model="addForm.name" placeholder="昵称" aria-label="新服务器昵称" required>
            <input v-model="addForm.veid" placeholder="VEID（数字）" aria-label="新服务器 VEID" required>
            <input v-model="addForm.api_key" placeholder="API Key" aria-label="新服务器 API Key" required>
            <button type="submit" class="btn primary" :disabled="adding">{{ adding ? '添加中…' : '添加' }}</button>
          </form>
        </section>
      </template>
    </main>
    <ConfirmDialog
      v-if="confirmBarkClear"
      title="清除 Key 并停用 Bark"
      message="清除后，告警不再推送到 Bark；已配置的 SMTP 不受影响。若两者都未配置，则不再发送外部通知。"
      confirm-text="清除并停用" danger :busy="clearingBark"
      @confirm="clearBarkKey" @cancel="confirmBarkClear = false"
    />
    <ConfirmDialog
      v-if="deleting"
      title="删除服务器"
      :message="`将移除「${deleting.name}」的面板档案（不影响 KiwiVM 实机），历史采样与告警一并删除。`"
      confirm-text="删除" danger :busy="deleteBusy"
      @confirm="doDelete" @cancel="deleting = null"
    />
  </div>
</template>

<style scoped>
.page { min-height: 100vh; display: flex; flex-direction: column; }
main { flex: 1; width: min(1120px, 100% - 32px); margin: 26px auto 48px; }
.page-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 18px; }
h1 { font-size: 21px; font-weight: 600; margin: 0; letter-spacing: -0.02em; }
.page-head .sub { margin: 4px 0 0; color: var(--ink-2); font-size: 12px; }

.panel {
  background: var(--surface); border-radius: var(--radius-xl);
  box-shadow: var(--shadow-sm); overflow: hidden; margin-bottom: 18px;
}
/* 下拉菜单为卡片内绝对定位，不能被卡片边缘裁切；服务器表格卡仍需 overflow: hidden 收圆角 */
.form-panel { overflow: visible; }
.panel-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; padding: 20px 22px 12px; }
.panel-head h2 { margin: 0; font-size: 15px; font-weight: 600; letter-spacing: -0.01em; }
.panel-head .sub { margin: 3px 0 0; font-size: 11.5px; color: var(--ink-2); }
.divider { height: 1px; background: var(--border); }

.fields { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; padding: 6px 22px 20px; }
.fields.two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.span-all { grid-column: 1 / -1; }
label, .field { display: flex; flex-direction: column; gap: 6px; font-size: 11.5px; color: var(--ink-2); min-width: 0; }
.field-label { display: block; }
input {
  width: 100%; height: 42px; padding: 0 13px;
  border: 1px solid var(--border-strong); border-radius: var(--radius-md);
  background: var(--surface); color: var(--ink); font-size: 13px; outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
input:hover { border-color: var(--ink-3); }
input:focus { border-color: var(--primary); box-shadow: var(--focus-ring); }
.field :deep(.select-menu) { display: flex; width: 100%; min-width: 0; }
.field :deep(.trigger) {
  height: 42px; padding: 0 14px 0 13px;
  border-radius: var(--radius-md); font-size: 13px; gap: 10px;
}
.field :deep(.menu) { top: 48px; width: 100%; min-width: 100%; max-width: 100%; }
.info { position: relative; display: inline-flex; align-items: center; margin-left: 4px; color: var(--ink-3); cursor: help; vertical-align: -2px; }
.info:focus-visible { outline: none; color: var(--primary); }
.tip-box {
  display: none; position: absolute; left: -2px; top: calc(100% + 6px); width: 230px;
  padding: 9px 11px; border-radius: var(--radius-md); background: var(--dark); color: var(--dark-ink);
  font-size: 11.5px; line-height: 1.5; box-shadow: var(--shadow-md); z-index: 5; pointer-events: none;
}
.info:hover .tip-box, .info:focus-visible .tip-box { display: block; }
.actions { display: flex; flex-wrap: wrap; gap: 10px; padding: 0 22px 20px; }

.btn {
  height: 36px; padding: 0 16px; border: 0; border-radius: 999px;
  background: var(--surface-2); color: var(--ink-2); font-size: 12.5px; font-weight: 500;
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  transition: background-color 0.15s ease, color 0.15s ease, transform 0.06s;
}
.btn:hover:not(:disabled) { background: var(--surface-high); color: var(--ink); }
.btn.primary { background: var(--primary); color: var(--on-primary); font-weight: 600; }
.btn.primary:hover:not(:disabled) { background: var(--primary-strong); color: var(--on-primary); }
.btn.danger { background: var(--danger-bg); color: var(--danger); }
.btn.danger:hover:not(:disabled) { background: #ffcdd0; color: var(--danger); }
.btn.sm { height: 30px; padding: 0 12px; font-size: 11.5px; }
.btn:not(:disabled):active { transform: scale(0.97); }
.btn:disabled { opacity: 0.45; cursor: not-allowed; }
.btn:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }

.tbl { width: 100%; border-collapse: collapse; font-size: 12px; }
th {
  text-align: left; font-size: 11px; font-weight: 600; color: var(--ink-2);
  padding: 10px 22px; border-top: 1px solid var(--border); border-bottom: 1px solid var(--border);
}
.th-ops { text-align: right; }
td { padding: 12px 22px; border-bottom: 1px solid var(--border); color: var(--ink-2); }
.server-name { color: var(--ink); font-weight: 500; }
tr.editing td { background: var(--surface-2); vertical-align: top; }
.edit-stack { display: flex; flex-direction: column; gap: 8px; }
.edit-label { display: flex; flex-direction: column; gap: 4px; font-size: 10.5px; color: var(--ink-3); }
.edit-label input { height: 36px; }
.ops { text-align: right; white-space: nowrap; }
.ops .btn + .btn { margin-left: 6px; }
.empty { color: var(--ink-3); text-align: center; padding: 18px 0; }
.add { display: grid; grid-template-columns: 1fr 1fr 1fr auto; gap: 10px; padding: 16px 22px 20px; }
.tip { color: var(--ink-2); text-align: center; padding: 60px 0; font-size: 12.5px; }
.tip a { color: var(--primary); cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }

.skeleton-panel .panel { padding: 20px 22px; display: flex; flex-direction: column; gap: 16px; margin: 0 0 18px; }
.sk {
  display: block; border-radius: 6px;
  background: linear-gradient(90deg, var(--surface-high) 25%, var(--surface) 37%, var(--surface-high) 63%);
  background-size: 400% 100%; animation: shimmer 1.4s ease infinite;
}
.sk-heading { width: 140px; height: 16px; }
.sk-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; }
.sk-field { height: 62px; border-radius: var(--radius-md); }
@keyframes shimmer {
  from { background-position: 100% 0; }
  to { background-position: 0 0; }
}
@media (prefers-reduced-motion: reduce) { .sk { animation: none; } }
@media (max-width: 760px) {
  .fields, .fields.two { grid-template-columns: 1fr; }
  .add { grid-template-columns: 1fr; }
}
</style>
