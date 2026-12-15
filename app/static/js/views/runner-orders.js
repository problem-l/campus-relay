/**
 * 我的接单（认证骑手视角）：状态 / 超时 / 延时 / 取件码脱敏，
 * 复用 orderActionButtons 提供详情、取件码、取件、送达、延时、弃单与纠纷回复。
 */

import { api } from '../api.js';
import { state, runtime, isApprovedRunner } from '../state.js';
import {
  h,
  viewLoading,
  errorPanel,
  emptyState,
  fmtMoney,
  fmtDateShort,
  deadlineState,
  statusBadge,
  timeoutBadge,
  sizeLabel,
  tag,
} from '../ui.js';
import { orderActionButtons } from '../order-actions.js';
import { pageHead, summaryStrip, filterTabs, routeLine, metaItem, btn, authRequired } from './common.js';

const FILTERS = [
  { value: 'all', label: '全部', match: () => true },
  { value: 'accepted', label: '已接单待取件', match: (o) => o.status === 'ACCEPTED' },
  { value: 'picked', label: '配送中', match: (o) => o.status === 'PICKED_UP' },
  { value: 'delivered', label: '已送达待核验', match: (o) => o.status === 'DELIVERED' },
  { value: 'disputed', label: '纠纷仲裁中', match: (o) => o.status === 'DISPUTED' },
  {
    value: 'terminal',
    label: '终态',
    match: (o) => ['COMPLETED', 'CANCELLED', 'RESOLVED_REFUND', 'RESOLVED_RELEASE'].includes(o.status),
  },
];

function buildRunnerCard(order) {
  const deadline = deadlineState(order.deadline_at);
  const terminal = ['COMPLETED', 'CANCELLED', 'RESOLVED_REFUND', 'RESOLVED_RELEASE'].includes(order.status);
  const settled = ['COMPLETED', 'RESOLVED_RELEASE'].includes(order.status);
  const chips = [tag(sizeLabel(order.package_size), 'size')];
  if (order.is_peak) chips.push(tag('高峰溢价', 'peak'));
  if (Number(order.urgent_tip) > 0) chips.push(tag(`加急赏金 +${fmtMoney(order.urgent_tip)}`, 'tip'));
  if (Number(order.delay_count) > 0) chips.push(tag(`已延时 ${order.delay_count} 次`, 'delay'));

  const actions = orderActionButtons(order, {
    user: state.user,
    source: 'list',
    onMutation: async () => {
      await runtime.afterChange();
    },
  });

  return h(
    'article',
    {
      class: `order-card${order.is_timeout ? ' order-card--timeout' : ''}${terminal ? ' order-card--muted' : ''}`,
      'data-testid': 'runner-order-card',
      'data-order-id': String(order.id),
      'data-status': order.status,
      'data-timeout': order.is_timeout ? 'true' : 'false',
    },
    h(
      'div',
      { class: 'order-card-head' },
      h(
        'div',
        { class: 'order-card-id' },
        h('span', { class: 'order-no mono' }, order.order_no || `订单 #${order.id}`),
        h('span', { class: 'order-created' }, `创建于 ${fmtDateShort(order.created_at)} · 发单人 ${order.creator_name || '—'}`),
        h('div', { class: 'order-tags' }, chips)
      ),
      h('div', { class: 'badge-row' }, order.is_timeout ? timeoutBadge() : null, statusBadge(order.status))
    ),
    routeLine(order),
    h(
      'div',
      { class: 'order-card-body' },
      h(
        'div',
        { class: 'order-meta-grid' },
        metaItem('取件码（脱敏）', h('span', { class: 'mono' }, order.pickup_code_masked || '****')),
        metaItem(
          '送达截止',
          `${fmtDateShort(order.deadline_at)} · ${deadline.text}`,
          deadline.overdue && ['ACCEPTED', 'PICKED_UP', 'DELIVERED'].includes(order.status) ? 'meta--danger' : ''
        ),
        metaItem('取件凭证', order.pickup_proof || '尚未取件'),
        metaItem('延时次数', Number(order.delay_count) > 0 ? `${order.delay_count} 次（+20 分钟）` : '未申请延时'),
        metaItem('骑手收益', settled ? fmtMoney(order.runner_income) : terminal ? '—' : '待核验结算'),
        metaItem('订单总额', fmtMoney(order.total_fee))
      ),
      h(
        'div',
        { class: 'order-amount' },
        h('span', { class: 'order-amount-label' }, settled ? '我的净收益' : '托管总额'),
        h('span', { class: 'order-amount-value' }, settled ? fmtMoney(order.runner_income) : fmtMoney(order.total_fee))
      )
    ),
    actions.length ? h('div', { class: 'order-actions' }, actions) : null
  );
}

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M3 · 顺路履约', title: '我的接单', iconName: 'truck' }),
      authRequired('请先登录认证骑手账号后查看接单。')
    );
    return;
  }
  if (!isApprovedRunner(user)) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M3 · 顺路履约', title: '我的接单', iconName: 'truck' }),
      emptyState({
        iconName: 'lock',
        title: '仅认证骑手可访问「我的接单」',
        text: '请先在「信用与认证」提交骑手实名申请并由管理员审核通过；也可以直接切换为演示骑手 run_top / run_norm。',
        action: btn('切换为认证骑手（run_top）', {
          iconName: 'refresh',
          variant: 'teal',
          onClick: () => {
            runtime.demoSwitch('run_top');
          },
        }),
      })
    );
    return;
  }

  const head = pageHead({
    eyebrow: 'M3 · 顺路履约',
    title: '我的接单',
    subtitle: '查看已抢到的订单并完成履约：查看水印取件码、确认取件、确认送达、申请延时、弃单与纠纷回复；终态订单不再提供变更操作。',
    iconName: 'truck',
    actions: [
      btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'runner-orders-refresh', onClick: () => runtime.refreshView() }),
      btn('去顺路大厅', { iconName: 'zap', variant: 'teal', size: 'sm', testid: 'runner-orders-lobby', onClick: () => runtime.navigate('lobby') }),
    ],
  });

  container.replaceChildren(head, viewLoading('正在加载我的接单…'));

  let orders;
  try {
    const [runnerOrders, disputes] = await Promise.all([
      api('/api/orders/runner'),
      api('/api/disputes').catch(() => []),
    ]);
    orders = Array.isArray(runnerOrders) ? runnerOrders : [];
    const disputeByOrder = new Map();
    for (const dispute of Array.isArray(disputes) ? disputes : []) {
      if (dispute && dispute.order_id != null) disputeByOrder.set(dispute.order_id, dispute);
    }
    orders = orders.map((order) => ({ ...order, dispute: disputeByOrder.get(order.id) || null }));
  } catch (error) {
    if (!container.isConnected || error.status === 401) return;
    container.replaceChildren(
      head,
      errorPanel(error.message || '接单加载失败', () => runtime.refreshView(), '我的接单加载失败')
    );
    return;
  }
  if (!container.isConnected) return;

  let filter = 'all';

  function renderContent() {
    const activeFilter = FILTERS.find((f) => f.value === filter) || FILTERS[0];
    const filtered = orders.filter(activeFilter.match);
    const counts = {};
    for (const f of FILTERS) counts[f.value] = orders.filter(f.match).length;
    const activeCount = ['ACCEPTED', 'PICKED_UP', 'DELIVERED'].reduce((sum, s) => sum + orders.filter((o) => o.status === s).length, 0);
    const timeoutCount = orders.filter((o) => o.is_timeout).length;
    const income = orders
      .filter((o) => ['COMPLETED', 'RESOLVED_RELEASE'].includes(o.status))
      .reduce((sum, o) => sum + (Number(o.runner_income) || 0), 0);

    const summary = summaryStrip([
      { label: '累计接单', value: String(orders.length), tone: 'teal', testid: 'runner-orders-total' },
      { label: '履约中（在途）', value: String(activeCount), tone: 'amber', testid: 'runner-orders-active' },
      { label: '已送达待核验', value: String(counts.delivered), tone: '', testid: 'runner-orders-delivered' },
      { label: '累计净收益', value: fmtMoney(income), tone: 'green', testid: 'runner-orders-income' },
      { label: '超时预警', value: String(timeoutCount), tone: timeoutCount > 0 ? 'danger' : '', testid: 'runner-orders-timeout' },
    ]);

    const tabs = filterTabs(
      FILTERS.map((f) => ({ value: f.value, label: f.label, count: counts[f.value] })),
      filter,
      (value) => {
        filter = value;
        renderContent();
      },
      'runner-orders-filter'
    );

    let list;
    if (!filtered.length) {
      list = emptyState({
        iconName: 'truck',
        title: orders.length ? '该筛选下暂无接单' : '还没有接到订单',
        text: orders.length
          ? '切换上方筛选标签查看其它状态的接单。'
          : '前往「顺路大厅」按匹配分抢单；取件码在抢单前严格隐藏，抢单成功后才会显示脱敏摘要。',
        action: btn('去顺路大厅抢单', { iconName: 'zap', variant: 'primary', size: 'sm', testid: 'runner-orders-empty-lobby', onClick: () => runtime.navigate('lobby') }),
      });
    } else {
      list = h(
        'div',
        { class: 'orders-list', 'data-testid': 'runner-orders-list' },
        filtered.map((order) => buildRunnerCard(order))
      );
    }

    container.replaceChildren(head, summary, h('div', { class: 'list-toolbar' }, tabs, h('span', { class: 'list-count', 'data-testid': 'runner-orders-count' }, `共 ${filtered.length} 笔`)), list);
  }

  renderContent();
}
