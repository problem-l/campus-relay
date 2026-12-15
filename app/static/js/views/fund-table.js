/**
 * 三账资金流水表（看板与管理员流水页共用）。
 * 列：时间 / 订单号 / 用户 / 账户域 / 类型 / 金额 / 余额 / 备注。
 */

import { h, fmtMoneySigned, fmtDateShort, accountScopeLabel, txTypeLabel, emptyState } from '../ui.js';

/**
 * @param {Array} rows FundTransaction[]
 * @param {{testid?: string, rowTestid?: string, emptyTitle?: string, emptyText?: string, scroll?: boolean}} options
 */
export function buildFundTable(rows, options = {}) {
  const {
    testid = 'fund-table',
    rowTestid = 'fund-row',
    emptyTitle = '暂无资金流水',
    emptyText = '完成发单、核验结算或纠纷裁决后，托管、余额、平台抽成与保障金变动会实时记录在此。',
    scroll = false,
  } = options;
  const list = Array.isArray(rows) ? rows : [];
  if (!list.length) {
    return emptyState({ iconName: 'wallet', title: emptyTitle, text: emptyText });
  }

  const head = h(
    'thead',
    {},
    h(
      'tr',
      {},
      h('th', {}, '时间'),
      h('th', {}, '订单号'),
      h('th', {}, '用户'),
      h('th', {}, '账户域'),
      h('th', {}, '类型'),
      h('th', { class: 'num' }, '金额'),
      h('th', { class: 'num' }, '账户余额'),
      h('th', {}, '备注')
    )
  );

  const body = h(
    'tbody',
    {},
    list.map((row) => {
      const amount = Number(row.amount) || 0;
      return h(
        'tr',
        { 'data-testid': rowTestid, 'data-tx-id': String(row.id ?? ''), 'data-scope': row.account_scope || '' },
        h('td', { class: 'nowrap' }, fmtDateShort(row.created_at)),
        h('td', { class: 'mono nowrap' }, row.order_no || '—'),
        h('td', {}, row.user_name || '—'),
        h('td', {}, h('span', { class: `scope-chip scope-chip--${row.account_scope || 'unknown'}` }, accountScopeLabel(row.account_scope))),
        h('td', {}, txTypeLabel(row.tx_type)),
        h('td', { class: `num ${amount >= 0 ? 'amount-plus' : 'amount-minus'}` }, fmtMoneySigned(amount)),
        h('td', { class: 'num' }, Number.isFinite(Number(row.balance_after)) ? `¥${Number(row.balance_after).toFixed(2)}` : '—'),
        h('td', { class: 'remark-cell' }, row.remark || '—')
      );
    })
  );

  return h(
    'div',
    { class: `table-wrap${scroll ? ' table-scroll' : ''}` },
    h('table', { class: 'data-table fund-table', 'data-testid': testid }, head, body)
  );
}
