<template>
  <section class="recon-section" data-testid="recon-panel">
    <header class="recon-head">
      <h3>{{ title }}</h3>
      <button class="btn ghost" type="button" data-testid="recon-refresh" @click="load">
        刷新核对依据
      </button>
    </header>
    <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>

    <!-- 还款核对：当前轮与逐笔分类 -->
    <div v-if="moduleKey === 'repayment'">
      <p v-if="!currentRound || !currentRound.has_round" class="recon-empty">
        尚未开立核对轮次；执行「核对逾期」或生成报表时将自动开立第 1 轮。
      </p>
      <template v-else>
        <div class="stat-row">
          <article class="stat-card">
            <span class="stat-label">当前核对轮次</span>
            <strong class="stat-value">第{{ currentRound.round_no }}轮</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">分母（还款笔数）</span>
            <strong class="stat-value">{{ currentRound.summary.total_count }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">分子（逾期笔数）</span>
            <strong class="stat-value">{{ currentRound.summary.overdue_count }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">逾期率</span>
            <strong class="stat-value">{{ currentRound.summary.overdue_rate }}</strong>
          </article>
        </div>
        <p class="recon-hint">经办可在此确认本轮数量是否包含某期；更正已纳入轮次的期次会自动开立下一轮。</p>
        <table class="data-table">
          <thead>
            <tr>
              <th>还款记录</th>
              <th>关联合同</th>
              <th>逾期天数</th>
              <th>分类</th>
              <th>对应状态</th>
              <th>来源</th>
              <th>核对时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in currentRound.items" :key="item.repayment_id">
              <td>#{{ item.repayment_id }}</td>
              <td>{{ item.关联合同 }}</td>
              <td>{{ item.逾期天数 }}</td>
              <td :class="item.is_overdue ? 'tag-overdue' : 'tag-normal'">{{ item.category }}</td>
              <td>{{ item.status }}</td>
              <td>{{ item.source }}</td>
              <td>{{ item.checked_at }}</td>
            </tr>
          </tbody>
        </table>
      </template>
    </div>

    <!-- 报表统计：核对依据与签认回执 -->
    <div v-else-if="moduleKey === 'report'">
      <h4>已签出报表回执（可凭回执按当时依据复算）</h4>
      <p v-if="!receipts.length" class="recon-empty">暂无已签认报表回执。</p>
      <table v-else class="data-table">
        <thead>
          <tr>
            <th>回执号</th>
            <th>依据编号</th>
            <th>报表</th>
            <th>核对轮次</th>
            <th>分子/分母</th>
            <th>逾期率</th>
            <th>签认时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in receipts" :key="r.receipt_no">
            <td>{{ r.receipt_no }}</td>
            <td>{{ r.basis_no }}</td>
            <td>#{{ r.report_id }}</td>
            <td>第{{ r.round_no }}轮</td>
            <td>{{ r.overdue_count }}/{{ r.total_count }}</td>
            <td>{{ r.overdue_rate }}</td>
            <td>{{ r.sealed_at }}</td>
            <td>
              <button class="link" type="button" @click="openReceipt(r.receipt_no)">复核回执</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 报表核对依据明细弹窗 -->
    <div v-if="basisDetail" class="modal-backdrop" data-testid="basis-modal" @click.self="basisDetail = null">
      <div class="modal recon-modal">
        <h3>报表 #{{ basisDetail.report_id }} 的核对依据</h3>
        <template v-if="!basisDetail.has_basis">
          <p class="recon-empty">{{ basisDetail.message }}</p>
        </template>
        <template v-else>
          <p class="recon-hint">
            依据 {{ basisDetail.basis_no }}（第{{ basisDetail.round_no }}轮），
            <span :class="basisDetail.frozen ? 'tag-frozen' : 'tag-normal'">
              {{ basisDetail.frozen ? `已冻结·回执 ${basisDetail.receipt_no}` : '待签认' }}
            </span>
          </p>
          <div class="stat-row">
            <article class="stat-card">
              <span class="stat-label">分母</span>
              <strong class="stat-value">{{ basisDetail.total_count }}</strong>
            </article>
            <article class="stat-card">
              <span class="stat-label">分子（逾期）</span>
              <strong class="stat-value">{{ basisDetail.overdue_count }}</strong>
            </article>
            <article class="stat-card">
              <span class="stat-label">正常</span>
              <strong class="stat-value">{{ basisDetail.normal_count }}</strong>
            </article>
            <article class="stat-card">
              <span class="stat-label">逾期率</span>
              <strong class="stat-value">{{ basisDetail.overdue_rate }}</strong>
            </article>
          </div>
          <table class="data-table">
            <thead>
              <tr>
                <th>还款记录</th>
                <th>关联合同</th>
                <th>逾期天数</th>
                <th>分类</th>
                <th>来源</th>
                <th>核对时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in basisDetail.items" :key="item.repayment_id">
                <td>#{{ item.repayment_id }}</td>
                <td>{{ item.关联合同 }}</td>
                <td>{{ item.逾期天数 }}</td>
                <td :class="item.is_overdue ? 'tag-overdue' : 'tag-normal'">{{ item.category }}</td>
                <td>{{ item.source }}</td>
                <td>{{ item.checked_at }}</td>
              </tr>
            </tbody>
          </table>
        </template>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="basisDetail = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  fetchCurrentRound,
  fetchReceipts,
  fetchReportBasis,
} from '@/api/backend-service'
import type { CurrentRound, ReceiptSummary, ReportBasisDetail } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const currentRound = ref<CurrentRound | null>(null)
const receipts = ref<ReceiptSummary[]>([])
const basisDetail = ref<ReportBasisDetail | null>(null)
const errorMessage = ref('')

const title = props.moduleKey === 'repayment' ? '还款核对轮次（共用分类依据）' : '报表核对依据与回执'

async function load() {
  errorMessage.value = ''
  try {
    if (props.moduleKey === 'repayment') {
      currentRound.value = await fetchCurrentRound()
    } else if (props.moduleKey === 'report') {
      const payload = await fetchReceipts()
      receipts.value = payload.items
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核对依据读取失败'
  }
}

async function openBasis(reportId: number) {
  basisDetail.value = await fetchReportBasis(reportId)
}

async function openReceipt(receiptNo: string) {
  // 回执与依据共用明细视图：先取回执定位报表，再取该报表冻结依据。
  const all = await fetchReceipts()
  const hit = all.items.find((item) => item.receipt_no === receiptNo)
  if (hit) await openBasis(hit.report_id)
}

defineExpose({ load, openBasis })
onMounted(load)
</script>

<style scoped>
.recon-section {
  margin-top: 24px;
  padding: 16px;
  border: 1px solid var(--border-color, #e3e6eb);
  border-radius: 10px;
  background: #fafbfc;
}
.recon-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
.recon-head h3 {
  margin: 0;
}
.recon-hint {
  color: #5b6470;
  font-size: 13px;
}
.recon-empty {
  color: #8a919c;
}
.recon-modal {
  max-width: 860px;
  width: min(860px, 92vw);
  max-height: 84vh;
  overflow: auto;
}
.tag-overdue {
  color: #c0392b;
  font-weight: 600;
}
.tag-normal {
  color: #1e7d43;
  font-weight: 600;
}
.tag-frozen {
  color: #9a6700;
  font-weight: 600;
}
</style>
