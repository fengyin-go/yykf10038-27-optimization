<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <section v-if="meta.key === 'volunteer'" class="handover-panel" data-testid="departure-panel">
      <h3>缺岗续办联</h3>
      <p class="page-desc">志愿者离岗时生成的续办联；负责人领取并指定接手人后，接手队可续做原共管执行事项的未完动作。</p>
      <button class="btn" data-testid="departure-refresh" type="button" @click="loadDepartureSlips">
        刷新续办联
      </button>
      <p v-if="departureError" class="error-text">{{ departureError }}</p>
      <p v-if="departureMessage" class="status-legend">{{ departureMessage }}</p>
      <table v-if="departureSlips.length" class="data-table" data-testid="departure-table">
        <thead>
          <tr>
            <th>续办联</th><th>志愿者</th><th>共管事项</th><th>已收材料</th>
            <th>未完动作</th><th>状态</th><th>接手人</th><th>领取</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="slip in departureSlips" :key="slip.id">
            <td>{{ slip.slip_no }}</td>
            <td>{{ slip.volunteer_name }}</td>
            <td>{{ slip.task_name }}</td>
            <td>{{ slip.received_materials.join('、') || '—' }}</td>
            <td>{{ slip.unfinished_actions.join('、') || '—' }}</td>
            <td>{{ slip.status }}</td>
            <td>{{ slip.receiver_name || '待领取' }}</td>
            <td class="row-actions">
              <button
                v-if="slip.status === '待续办'"
                class="link"
                type="button"
                :data-testid="`claim-${slip.id}`"
                @click="claimSlip(slip)"
              >
                领取续办
              </button>
              <span v-else>—</span>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-if="meta.key === 'community'" class="handover-panel" data-testid="handover-panel">
      <h3>执行交接核清</h3>
      <p class="page-desc">按事项核清离岗/换班队伍的已收材料、未完现场动作与现场回执；完整回执只产生一次有效办结。</p>

      <form class="filter-bar" @submit.prevent="loadHandover">
        <label class="filter-item">
          <span>共管事项 ID</span>
          <input v-model="handoverTaskId" data-testid="handover-task-id" placeholder="如 4" />
        </label>
        <button class="btn" data-testid="handover-load" type="submit">核清现场</button>
      </form>

      <p v-if="handoverError" class="error-text">{{ handoverError }}</p>
      <p v-if="handoverMessage" class="status-legend">{{ handoverMessage }}</p>

      <template v-if="handover">
        <div class="stat-row">
          <article class="stat-card">
            <span class="stat-label">事项状态</span>
            <strong class="stat-value">{{ handover.task.status }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">现场回执</span>
            <strong class="stat-value">{{ handover.receipts.length }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">未完动作</span>
            <strong class="stat-value">{{ handover.unfinished_actions.length }}</strong>
          </article>
        </div>

        <dl class="handover-summary">
          <dt>共管事项</dt><dd>{{ handover.task.共管事项 }}</dd>
          <dt>经办人 / 执行班组</dt>
          <dd>
            {{ handover.task.经办人 || '—' }} / {{ handover.task.执行班组 || '—' }}
            <span v-if="handover.executor">（{{ handover.executor.name }}：{{ handover.executor.status }}）</span>
          </dd>
          <dt>已收材料</dt><dd>{{ handover.received_materials.join('、') || '—' }}</dd>
          <dt>未完现场动作</dt><dd>{{ handover.unfinished_actions.join('、') || '无' }}</dd>
          <dt>缺岗续办联</dt>
          <dd v-if="handover.departure_handover">
            {{ handover.departure_handover.slip_no }} · {{ handover.departure_handover.status }}
            · 接手人 {{ handover.departure_handover.receiver_name || '待领取' }}
          </dd>
          <dd v-else>无</dd>
          <dt>办结结果</dt>
          <dd v-if="handover.completion">
            办结单 {{ handover.completion.completion_no }} ·
            获采用回执 {{ handover.completion.adopted_receipt_no }} ·
            经办 {{ handover.completion.assignee_name }} ·
            结果交给 {{ handover.completion.receiver_name }}
          </dd>
          <dd v-else>尚未办结</dd>
        </dl>

        <table class="data-table" data-testid="handover-receipts">
          <thead>
            <tr>
              <th>回执编号</th><th>提交人</th><th>班组</th><th>地点</th>
              <th>材料</th><th>现场动作</th><th>签字</th><th>结果</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="receipt in handover.receipts" :key="receipt.id">
              <td>{{ receipt.receipt_no }}</td>
              <td>{{ receipt.reporter_name }}</td>
              <td>{{ receipt.team || '—' }}</td>
              <td>{{ receipt.location }}</td>
              <td>{{ receipt.materials.join('、') }}</td>
              <td>{{ receipt.completed_actions.join('、') }}</td>
              <td>{{ receipt.signed ? '齐全' : '不齐' }}</td>
              <td>{{ receipt.outcome }}</td>
            </tr>
          </tbody>
        </table>

        <p v-if="handover.blockers.length" class="error-text" data-testid="handover-blockers">
          {{ handover.blockers.join('；') }}
        </p>

        <div class="page-actions">
          <button class="btn" data-testid="handover-deliver" type="button" @click="deliverReceipts">
            联网送达全部回执
          </button>
          <button class="btn" data-testid="handover-accept" type="button" @click="acceptReceipts">
            受理并采用完整回执
          </button>
          <button
            class="btn primary"
            data-testid="handover-complete"
            type="button"
            :disabled="!handover.can_complete"
            @click="completeHandoverTask"
          >
            完成执行（一次办结）
          </button>
        </div>
      </template>
    </section>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  acceptFieldReceipts,
  claimDepartureSlip,
  createEntry,
  deliverFieldReceipts,
  downloadEntries,
  listEntries,
  loadDepartureSlips as fetchDepartureSlips,
  loadHandoverSnapshot,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const handoverTaskId = ref('')
const handover = ref<any>(null)
const handoverMessage = ref('')
const handoverError = ref('')

const departureSlips = ref<any[]>([])
const departureMessage = ref('')
const departureError = ref('')

async function loadDepartureSlips() {
  departureError.value = ''
  departureMessage.value = ''
  try {
    const result = await fetchDepartureSlips()
    departureSlips.value = result.items ?? []
    departureMessage.value = result.message
  } catch (error) {
    departureError.value = error instanceof Error ? error.message : '续办联读取失败'
  }
}

async function claimSlip(slip: any) {
  departureError.value = ''
  const receiverName = window.prompt('请输入接手人姓名（含班组）', '社区巡护二队 王敏')?.trim()
  if (!receiverName) return
  try {
    const result = await claimDepartureSlip(slip.id, receiverName)
    if (!result.ok) throw new Error(result.message)
    departureMessage.value = result.message
    await loadDepartureSlips()
  } catch (error) {
    departureError.value = error instanceof Error ? error.message : '领取续办联失败'
  }
}

async function loadHandover() {
  handoverError.value = ''
  handoverMessage.value = ''
  const taskId = Number(handoverTaskId.value)
  if (!taskId) {
    handoverError.value = '请填写共管事项 ID'
    return
  }
  try {
    const result = await loadHandoverSnapshot(meta.key, taskId)
    if (!result.ok) throw new Error(result.message)
    handover.value = result
    handoverMessage.value = result.message
  } catch (error) {
    handover.value = null
    handoverError.value = error instanceof Error ? error.message : '现场核清失败'
  }
}

async function deliverReceipts() {
  handoverError.value = ''
  try {
    const result = await deliverFieldReceipts(meta.key, Number(handoverTaskId.value))
    if (!result.ok) throw new Error(result.message)
    await loadHandover()
  } catch (error) {
    handoverError.value = error instanceof Error ? error.message : '送达失败'
  }
}

async function acceptReceipts() {
  handoverError.value = ''
  try {
    const result = await acceptFieldReceipts(meta.key, Number(handoverTaskId.value))
    if (!result.ok) throw new Error(result.message)
    await loadHandover()
  } catch (error) {
    handoverError.value = error instanceof Error ? error.message : '受理失败'
  }
}

async function completeHandoverTask() {
  handoverError.value = ''
  try {
    const result = await applyAction(meta.key, Number(handoverTaskId.value), '完成执行')
    if (!result.ok) throw new Error(result.message)
    handoverMessage.value = result.message
    await Promise.all([loadHandover(), reload()])
  } catch (error) {
    handoverError.value = error instanceof Error ? error.message : '办结失败'
  }
}
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(() => {
  void reload()
  if (meta.key === 'volunteer') void loadDepartureSlips()
})
</script>
