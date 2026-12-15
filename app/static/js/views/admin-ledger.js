/**
 * 管理员 · 全部资金流水：从 GET /api/dashboard/overview 取 fund_transactions
 * （管理员返回全量最近 50 条），支持账户域 / 交易类型 / 关键字过滤。
 */

import { api } from '../api.js';
import { state, runtime } from '../state.js';
import {
  h,
  icon,
  viewLoading,
  errorPanel,
  emptyState,
  accountScopeLabel,
  txTypeLabel,
  ACCOUNT_SCOPE_LABELS,
  TX_TYPE_LABELS,
} from '../ui.js';
import { buildFundTable } from './fund-table.js';
import { pageHead, card, field, btn, summaryStrip, authRequired } from './common.js';

const SCOPES = ['escrow', 'user', 'platform', 'insurance'];

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M5 · 管理员资金流水', title: '全部流水', iconName: 'wallet' }),
      authRequired('请先使用平台管理员账号登录。')
    );
    return;
  }
  if (user.role !== 'admin') {
    container.replaceChildren(
      pageHead({ eyebrow: 'M5 · 管理员资金流水', title: '全部流水', iconName: 'wallet' }),
      emptyState({
        iconName: 'lock',
        title: '仅平台管理员可查看全部流水',
        text: '普通用户仅能在看板查看与本人相关的最近 20 条流水；请切换为管理员演示身份 admin01。',
        action: btn('切换为平台管理员（admin01）', { iconName: 'refresh', variant: 'primary', onClick: () => runtime.demoSwitch('admin01') }),
      })
    );
    return;
  }

  const head = pageHead({
    eyebrow: 'M5 · 三账资金与流水审计',
    title: '全部资金流水',
    subtitle: '管理员视图展示全量最近 50 条 fund_transactions：涵盖托管冻结 / 退款、骑手结算、平台抽成与保障金入账 / 赔付；可按账户域、交易类型与关键字过滤。',
    iconName: 'wallet',
    actions: [btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'ledger-refresh', onClick: () => runtime.refreshView() })],
  });

  container.replaceChildren(head, viewLoading('正在加载资金流水…'));

  let rows;
  let viewer;
  try {
    const data = await api('/api/dashboard/overview');
    rows = Array.isArray(data.fund_transactions) ? data.fund_transactions : [];
    viewer = data.viewer || { is_admin: user.role === 'admin', user_id: user.id };
  } catch (error) {
    if (!container.isConnected || error.status === 401) return;
    container.replaceChildren(head, errorPanel(error.message || '资金流水加载失败', () => runtime.refreshView(), '资金流水加载失败'));
    return;
  }
  if (!container.isConnected) return;

  if (!viewer.is_admin) {
    container.replaceChildren(
      head,
      emptyState({
        iconName: 'lock',
        title: '当前会话不是管理员视角',
        text: '请刷新登录状态或切换为管理员演示身份 admin01 后重试。',
        action: btn('刷新', { iconName: 'refresh', variant: 'outline', onClick: () => runtime.refreshView() }),
      })
    );
    return;
  }

  const scopeCounts = {};
  for (const scope of SCOPES) scopeCounts[scope] = rows.filter((r) => r.account_scope === scope).length;

  const summary = summaryStrip([
    { label: '流水总条数', value: `${rows.length} 笔`, tone: 'teal', testid: 'ledger-summary-total' },
    { label: '托管账户 escrow', value: `${scopeCounts.escrow} 笔`, testid: 'ledger-summary-escrow' },
    { label: '用户余额 user', value: `${scopeCounts.user} 笔`, testid: 'ledger-summary-user' },
    { label: '平台抽成池 platform', value: `${scopeCounts.platform} 笔`, testid: 'ledger-summary-platform' },
    { label: '保障金池 insurance', value: `${scopeCounts.insurance} 笔`, testid: 'ledger-summary-insurance' },
  ]);

  const scopeSel = h(
    'select',
    { class: 'select', id: 'ledger-filter-scope', 'data-testid': 'ledger-filter-scope' },
    h('option', { value: '' }, '全部账户域'),
    SCOPES.map((scope) => h('option', { value: scope }, `${accountScopeLabel(scope)} ${scope}`))
  );
  const typeSel = h(
    'select',
    { class: 'select', id: 'ledger-filter-type', 'data-testid': 'ledger-filter-type' },
    h('option', { value: '' }, '全部交易类型'),
    Object.keys(TX_TYPE_LABELS).map((type) => h('option', { value: type }, `${txTypeLabel(type)} ${type}`))
  );
  const searchInput = h('input', {
    type: 'search',
    class: 'input',
    id: 'ledger-search',
    'data-testid': 'ledger-search',
    placeholder: '搜索订单号 / 用户 / 备注 / 金额',
    autocomplete: 'off',
  });

  const countEl = h('span', { class: 'ledger-count', 'data-testid': 'ledger-count' }, '');
  const tableHost = h('div', { class: 'ledger-table-host' });

  function applyFilters() {
    const scope = scopeSel.value;
    const type = typeSel.value;
    const keyword = searchInput.value.trim().toLowerCase();
    const filtered = rows.filter((row) => {
      if (scope && row.account_scope !== scope) return false;
      if (type && row.tx_type !== type) return false;
      if (!keyword) return true;
      const haystack = [
        row.order_no,
        row.user_name,
        row.remark,
        row.tx_type,
        txTypeLabel(row.tx_type),
        row.account_scope,
        accountScopeLabel(row.account_scope),
        row.amount != null ? String(row.amount) : '',
      ]
        .filter((v) => v != null)
        .join(' ')
        .toLowerCase();
      return haystack.includes(keyword);
    });
    countEl.textContent = `显示 ${filtered.length} / ${rows.length} 条（按后端返回顺序，管理员最多 50 条）`;
    tableHost.replaceChildren(
      buildFundTable(filtered, {
        testid: 'ledger-table',
        rowTestid: 'ledger-row',
        scroll: true,
        emptyTitle: '没有符合条件的流水',
        emptyText: '尝试清空关键字或切换账户域 / 交易类型后重试。',
      })
    );
  }

  scopeSel.addEventListener('change', applyFilters);
  typeSel.addEventListener('change', applyFilters);
  searchInput.addEventListener('input', applyFilters);

  const resetBtn = btn('清空筛选', {
    iconName: 'refresh',
    variant: 'outline',
    size: 'sm',
    testid: 'ledger-filter-reset',
    onClick: () => {
      scopeSel.value = '';
      typeSel.value = '';
      searchInput.value = '';
      applyFilters();
    },
  });

  const filterBar = h(
    'div',
    { class: 'ledger-filters' },
    field({ label: '账户域', htmlFor: 'ledger-filter-scope', control: scopeSel, className: 'field--compact' }),
    field({ label: '交易类型', htmlFor: 'ledger-filter-type', control: typeSel, className: 'field--compact field--grow' }),
    field({ label: '关键字', htmlFor: 'ledger-search', control: searchInput, className: 'field--grow' }),
    h('div', { class: 'ledger-filter-actions' }, resetBtn)
  );

  const tableCard = card({
    title: '资金流水明细 fund_transactions',
    subtitle: '三账平衡口径：托管域仅记录 ESCROW_FREEZE 入账；余额 / 平台 / 保障金按 balance_after 连续滚动。',
    iconName: 'wallet',
    testid: 'ledger-card',
    body: [h('div', { class: 'ledger-meta' }, countEl, h('span', { class: 'hint' }, '金额 + 为入账 / 冻结，- 为退款 / 赔付支出')), filterBar, tableHost],
  });

  container.replaceChildren(head, summary, tableCard);
  applyFilters();
}
