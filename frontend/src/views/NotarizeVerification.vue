<template>
  <section class="verify-panel" data-testid="notarize-verification">
    <header class="verify-head">
      <div>
        <h3>存证核验视图</h3>
        <p class="page-desc">按交付单呈现哈希完整度，核对审计批准与签收受理回条。</p>
      </div>
      <div class="verify-tabs">
        <button
          v-for="item in deliveryTabs"
          :key="item"
          class="btn"
          :class="{ primary: item === activeDelivery }"
          :data-testid="`verify-tab-${item}`"
          type="button"
          @click="selectDelivery(item)"
        >
          {{ item }}
        </button>
        <button class="btn ghost" data-testid="verify-refresh" type="button" @click="reload">刷新核验</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert" data-testid="verify-error">{{ errorMessage }}</p>

    <div v-if="view" class="verify-summary" data-testid="verify-summary">
      <article class="stat-card">
        <span class="stat-label">交付状态</span>
        <strong class="stat-value">{{ view['交付状态'] }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">哈希完整度</span>
        <strong class="stat-value" data-testid="verify-completeness">
          {{ view['哈希完整度']['完整'] }}/{{ view['哈希完整度']['总数'] }}（{{ view['哈希完整度']['完整率'] }}）
        </strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">可办</span>
        <strong class="stat-value" data-testid="verify-actionable">{{ joinOrDash(view['可办']) }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待补</span>
        <strong class="stat-value" data-testid="verify-pending">{{ joinOrDash(view['待补']) }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">本单以外同名哈希</span>
        <strong class="stat-value" data-testid="verify-outside">{{ joinOrDash(view['本单以外']) }}</strong>
      </article>
    </div>

    <div v-if="view" class="verify-grid">
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>哈希标识</th>
              <th>交易哈希</th>
              <th>区块高度</th>
              <th>哈希完整度</th>
              <th>签收状态</th>
              <th>批准编号</th>
              <th>领用回条</th>
              <th>签收受理回条</th>
              <th>结案记录</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in view['哈希']"
              :key="row.hash"
              :data-testid="`verify-row-${view['交付单号']}-${row.hash}`"
              :data-status="row['签收状态']"
            >
              <td>{{ row['哈希标识'] }}</td>
              <td class="mono">{{ shortHash(row['交易哈希']) }}</td>
              <td>{{ row['区块高度'] ?? '—' }}</td>
              <td>{{ row['哈希完整度'] }}</td>
              <td>{{ row['签收状态'] }}</td>
              <td>{{ row['批准编号'] }}</td>
              <td>{{ row['领用回条号'] ?? '—' }}</td>
              <td>{{ row['签收受理回条号'] ?? '—' }}</td>
              <td>{{ row['结案记录号'] ?? '—' }}</td>
              <td class="row-actions">
                <button
                  type="button"
                  class="link"
                  :data-testid="`verify-open-${view['交付单号']}-${row.hash}`"
                  @click="openDetail(row)"
                >受理详情</button>
                <button
                  v-for="action in rowActions(row)"
                  :key="action"
                  type="button"
                  class="link"
                  :data-testid="`verify-action-${view['交付单号']}-${row.hash}-${action}`"
                  @click="triggerHashAction(row, action)"
                >{{ action }}</button>
              </td>
            </tr>
            <tr v-if="!view['哈希'].length">
              <td colspan="10" class="empty-state">该交付单暂无哈希记录</td>
            </tr>
          </tbody>
        </table>
      </div>

      <aside class="verify-side">
        <section class="verify-card" data-testid="verify-evidence">
          <h4>审计证据核对</h4>
          <p v-if="evidence" class="verify-note">{{ evidence['审计核对']['核对结果'] }}（{{ evidence['批准数'] }} 个批准）</p>
          <dl v-if="evidence" class="verify-dl">
            <dt>审计记录号</dt><dd>{{ evidence['审计记录号'] }}</dd>
            <dt>两个批准</dt><dd>{{ evidence['两个批准'].join('、') }}</dd>
            <dt>完整 / 总数</dt>
            <dd>{{ evidence['哈希完整度']['完整'] }} / {{ evidence['哈希完整度']['总数'] }}</dd>
            <template v-for="approval in evidence['批准']" :key="approval['批准编号']">
              <dt>{{ approval['批准编号'] }}</dt>
              <dd>{{ approval['批准范围'] }}·{{ approval['批准状态'] }}</dd>
            </template>
          </dl>
        </section>

        <section class="verify-card" data-testid="verify-pending-list">
          <h4>签收状态同步待审清单</h4>
          <table class="data-table compact">
            <thead><tr><th>交付单</th><th>哈希</th><th>签收状态</th></tr></thead>
            <tbody>
              <tr v-for="item in pending" :key="`${item['交付单号']}-${item['哈希标识']}`">
                <td>{{ item['交付单号'] }}</td>
                <td>{{ item['哈希标识'] }}</td>
                <td>{{ item['签收状态'] }}</td>
              </tr>
            </tbody>
          </table>
        </section>

        <section class="verify-card" data-testid="verify-delivery-actions">
          <h4>交付单动作</h4>
          <label class="create-field">
            <span>补报哈希</span>
            <input v-model="deliveryValues.hash" data-testid="delivery-hash" placeholder="H2" />
          </label>
          <label class="create-field">
            <span>补报区块高度</span>
            <input v-model="deliveryValues.height" data-testid="delivery-height" placeholder="122" />
          </label>
          <button class="btn" type="button" data-testid="delivery-withdraw" @click="triggerWithdraw">
            撤回交付（可同事务补报）
          </button>
        </section>

        <section v-if="detail" class="verify-card" data-testid="verify-detail">
          <h4>受理详情 · {{ detail['哈希标识'] }}</h4>
          <dl class="verify-dl">
            <dt>所属交付单</dt><dd>{{ detail['交付单号'] }}</dd>
            <dt>交易哈希</dt><dd class="mono">{{ detail['交易哈希'] }}</dd>
            <dt>区块高度</dt><dd>{{ detail['区块高度'] ?? '—' }}</dd>
            <dt>签收状态</dt><dd>{{ detail['签收状态'] }}</dd>
            <dt>领用回条</dt><dd>{{ detail['领用回条']?.['回条号'] ?? '—' }}</dd>
            <dt>签收受理回条</dt><dd>{{ detail['签收受理回条']?.['回条号'] ?? '—' }}</dd>
            <dt>回包状态</dt><dd>{{ detail['回包状态'] ?? '—' }}</dd>
            <dt>实际接收范围</dt><dd>{{ detail['实际接收范围'] ?? '—' }}</dd>
          </dl>
          <label class="create-field">
            <span>按原回条号重查</span>
            <input v-model="receiptQuery" data-testid="receipt-query" placeholder="回条号或领用回条号" />
          </label>
          <button class="btn" type="button" data-testid="receipt-query-submit" @click="queryReceipt">重查回条</button>
          <p v-if="receiptResult" class="verify-note" data-testid="receipt-result">
            {{ receiptResult['回条号'] }} · 高度 {{ receiptResult['区块高度'] ?? '—' }} · {{ receiptResult['受理状态'] ?? receiptResult['状态'] }}
          </p>
          <p v-if="actionMessage" class="verify-note" data-testid="verify-action-message">{{ actionMessage }}</p>
          <div class="page-actions">
            <button class="btn" type="button" data-testid="hash-interrupt" @click="triggerHashAction(detail, '回包中断')">回包中断</button>
            <button class="btn" type="button" data-testid="hash-restore" @click="triggerHashAction(detail, '恢复')">恢复</button>
            <button class="btn" type="button" data-testid="hash-receipt" @click="triggerHashAction(detail, '回包')">登记回包</button>
          </div>
        </section>
      </aside>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'

import {
  loadDeliveryEvidence,
  loadDeliveryHashes,
  loadDeliveryReceipts,
  loadHashDetail,
  loadPendingList,
  loadReceipt,
  runDeliveryAction,
  runHashAction,
} from '@/api/backend-service'
import type { DeliveryDetail, DeliveryEvidence, DeliveryReceipt, DeliveryView, PendingItem, VerificationHashRow } from '@/data/verification'

const props = defineProps<{ deliveryNo?: string }>()
const deliveryTabs = ['D9', 'D10']
const activeDelivery = ref(props.deliveryNo || 'D9')
const view = ref<DeliveryView | null>(null)
const evidence = ref<DeliveryEvidence | null>(null)
const pending = ref<PendingItem[]>([])
const detail = ref<DeliveryDetail | null>(null)
const receiptResult = ref<(DeliveryReceipt & Record<string, any>) | null>(null)
const receiptQuery = ref('')
const actionMessage = ref('')
const errorMessage = ref('')
const deliveryValues = ref({ hash: '', height: '' })

function joinOrDash(items: string[] | undefined) {
  return items && items.length ? items.join('、') : '—'
}

function shortHash(value: string | undefined) {
  if (!value) return '—'
  return `${value.slice(0, 8)}…${value.slice(-6)}`
}

function rowActions(row: VerificationHashRow): string[] {
  if (row['结案记录号']) return []
  if (row['哈希完整度'] === '缺高度') return ['补报']
  if (row['批准编号'] === 'AP-902' || row['签收状态'] === '待独立签收') return ['补报', '独立签收']
  return ['常规签收']
}

async function reload() {
  errorMessage.value = ''
  try {
    const [deliveryView, deliveryEvidence, pendingList] = await Promise.all([
      loadDeliveryHashes(activeDelivery.value),
      loadDeliveryEvidence(activeDelivery.value),
      loadPendingList(),
    ])
    view.value = deliveryView
    evidence.value = deliveryEvidence
    pending.value = pendingList.items
    if (detail.value) {
      detail.value = await loadHashDetail(activeDelivery.value, detail.value['哈希标识'])
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '存证核验视图读取失败'
  }
}

async function selectDelivery(deliveryNo: string) {
  if (deliveryNo === activeDelivery.value) return
  activeDelivery.value = deliveryNo
  detail.value = null
  receiptResult.value = null
  actionMessage.value = ''
  await reload()
}

async function openDetail(row: VerificationHashRow) {
  errorMessage.value = ''
  try {
    detail.value = await loadHashDetail(activeDelivery.value, row['哈希标识'])
    receiptQuery.value = row['签收受理回条号'] || row['领用回条号'] || ''
    receiptResult.value = null
    actionMessage.value = ''
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '受理详情读取失败'
  }
}

async function triggerHashAction(row: VerificationHashRow, action: string) {
  errorMessage.value = ''
  actionMessage.value = ''
  try {
    const values: Record<string, string | number> = {}
    if (action === '补报') {
      const height = window.prompt('补报区块高度（H2 为 122）', row['区块高度'] ? String(row['区块高度']) : '122')
      if (height === null) return
      values['区块高度'] = Number(height)
      values['哈希标识'] = row['哈希标识']
    }
    const result = await runHashAction(activeDelivery.value, row['哈希标识'], action, values)
    actionMessage.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function triggerWithdraw() {
  errorMessage.value = ''
  actionMessage.value = ''
  try {
    const values: Record<string, string | number> = {}
    if (deliveryValues.value.hash.trim()) values['哈希标识'] = deliveryValues.value.hash.trim()
    if (deliveryValues.value.height.trim()) values['区块高度'] = Number(deliveryValues.value.height.trim())
    const result = await runDeliveryAction(activeDelivery.value, '撤回', values)
    actionMessage.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '撤回失败'
  }
}

async function queryReceipt() {
  errorMessage.value = ''
  receiptResult.value = null
  try {
    receiptResult.value = await loadReceipt(receiptQuery.value.trim())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回条重查失败'
  }
}

watch(() => props.deliveryNo, (value) => {
  if (value && value !== activeDelivery.value) void selectDelivery(value)
})

onMounted(reload)
</script>
