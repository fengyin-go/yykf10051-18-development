<template>
  <section class="settlement-panel" data-testid="settlement-panel">
    <header class="page-head">
      <div>
        <h3>验收结算凭据包</h3>
        <p class="page-desc">
          按验收批次签发核对清册，金额核对结果同步费用台账；同一请求重复领取返回同一份凭据，办结后出具核销回执。
        </p>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="submitIssue">
      <label class="filter-item">
        <span>验收批次</span>
        <input v-model="issueForm.批次号" data-testid="settlement-batch" placeholder="如 Y900" required />
      </label>
      <label class="filter-item">
        <span>结算员</span>
        <input v-model="issueForm.结算员" data-testid="settlement-clerk" placeholder="领取清册的结算员" required />
      </label>
      <label class="filter-item">
        <span>请求号（可选）</span>
        <input v-model="issueForm.请求号" data-testid="settlement-request" placeholder="原请求领取同一份凭据" />
      </label>
      <button class="btn primary" data-testid="settlement-issue" type="submit" :disabled="busy">
        {{ busy ? '签发中…' : '签发核对清册' }}
      </button>
      <button class="btn" data-testid="settlement-reload" type="button" @click="reload">查询本批清册</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>凭据编号</th>
          <th>结算员</th>
          <th>总金额</th>
          <th>明细</th>
          <th>状态</th>
          <th>核销回执</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="voucher in vouchers" :key="voucher.凭据编号" :data-testid="`voucher-${voucher.凭据编号}`">
          <td>{{ voucher.凭据编号 }}</td>
          <td>{{ voucher.结算员 }}</td>
          <td>{{ voucher.总金额 }}</td>
          <td>
            <span v-for="line in voucher.明细" :key="line.单号" class="line-item">
              {{ line.类型 }}{{ line.单号 }}：{{ line.金额 }}
            </span>
          </td>
          <td>{{ voucher.状态 }}</td>
          <td>{{ voucher.核销回执 ? voucher.核销回执.回执编号 : '—' }}</td>
          <td class="row-actions">
            <button
              v-if="voucher.状态 === '已受理'"
              class="link"
              type="button"
              :data-testid="`settle-${voucher.凭据编号}`"
              @click="settle(voucher)"
            >
              办结
            </button>
            <button
              class="link"
              type="button"
              :data-testid="`download-${voucher.凭据编号}`"
              @click="download(voucher)"
            >
              下载凭据包
            </button>
          </td>
        </tr>
        <tr v-if="!vouchers.length">
          <td colspan="7" class="empty-state">本验收批尚未签发核对清册</td>
        </tr>
      </tbody>
    </table></div>

    <footer class="page-foot">
      <span v-if="message" class="settlement-message">{{ message }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'

import {
  downloadSettlement,
  issueSettlement,
  listSettlement,
  settleSettlement,
} from '@/api/backend-service'
import type { SettlementVoucher } from '@/api/backend-service'

const issueForm = reactive({ 批次号: '', 结算员: '', 请求号: '' })
const vouchers = ref<SettlementVoucher[]>([])
const message = ref('')
const errorMessage = ref('')
const busy = ref(false)

async function submitIssue() {
  busy.value = true
  message.value = ''
  errorMessage.value = ''
  try {
    const result = await issueSettlement({
      批次号: issueForm.批次号.trim(),
      结算员: issueForm.结算员.trim(),
      请求号: issueForm.请求号.trim() || undefined,
    })
    if (!result.ok) throw new Error(result.message)
    message.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '签发失败'
  } finally {
    busy.value = false
  }
}

async function reload() {
  message.value = ''
  errorMessage.value = ''
  const batch = issueForm.批次号.trim()
  if (!batch) {
    vouchers.value = []
    return
  }
  try {
    const result = await listSettlement(batch)
    vouchers.value = result.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '清册读取失败'
  }
}

async function settle(voucher: SettlementVoucher) {
  message.value = ''
  errorMessage.value = ''
  try {
    const result = await settleSettlement(voucher.验收批次, voucher.凭据编号)
    if (!result.ok) throw new Error(result.message)
    message.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办结失败'
  }
}

async function download(voucher: SettlementVoucher) {
  message.value = ''
  errorMessage.value = ''
  try {
    await downloadSettlement(voucher.验收批次, voucher.凭据编号)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '下载失败'
  }
}
</script>

<style scoped>
.settlement-panel {
  margin-top: 16px;
  border-top: 1px solid var(--border);
  padding-top: 8px;
}
.line-item {
  display: inline-block;
  margin-right: 8px;
  white-space: nowrap;
}
.settlement-message {
  color: var(--brand);
}
</style>
