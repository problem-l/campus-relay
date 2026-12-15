/**
 * 我的订单（发单人视角）：卡片列表 + 状态筛选 + 复用 orderActionButtons。
 */

import { api } from '../api.js';
import { state, runtime } from '../state.js';
import {
  h,
  icon,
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
  { value: 'active', label: '进行中', match: (o) => ['PENDING', 'ACCEPTED', 'PICKED_UP', 'DELIVERED'].includes(o.status) },
  { value: 'completed', label: '已完成', match: (o) => ['COMPLETED', 'RESOLVED_RELEASE'].includes(o.status) },
  { value: 'abnormal', label: '异常 / 取消', match: (o) => ['CANCELLED', 'DISPUTED', 'RESOLVED_REFUND'].includes(o.status) },
];

function buildOrderCard(order) {
  const deadline = deadlineState(order.deadline_at);
  const terminal = ['COMPLETED', 'CANCELLED', 'RESOLVED_REFUND', 'RESOLVED_RELEASE'].includes(order.status);
  const settled = ['COMPLETED', 'RESOLVED_RELEASE'].includes(order.status);
  const chips = [tag(sizeLabel(order.package_size), 'size')];
  if (order.is_peak) chips.push(tag('高峰溢价', 'peak'));
  if (Number(order.urgent_tip) > 0) chips.push(tag(`加急赏金 +${fmtMoney(order.urgent_tip)}`, 'tip'));
  if (Number(order.delay_count) > 0) chips.push(tag(`已延时 ${order.delay_count} 次（+20 分钟）`, 'delay'));
  if (order.status === 'DISPUTED') chips.push(tag('纠纷仲裁中', 'danger'));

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
      'data-testid': 'my-order-card',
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
        h('span', { class: 'order-created' }, `创建于 ${fmtDateShort(order.created_at)} · 发单人 ${order.creator_name || '我'}`),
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
        metaItem('中标骑手', order.runner_name || '待接单'),
        metaItem('履约进度', order.pickup_proof ? '已取件' : order.status === 'PENDING' ? '等待骑手抢单' : '待取件'),
        metaItem(
          '骑手收益',
          settled ? fmtMoney(order.runner_income) : terminal ? '—' : '待结算'
        ),
        metaItem('延时次数', Number(order.delay_count) > 0 ? `${order.delay_count} 次（已顺延 20 分钟）` : '未申请延时')
      ),
      h(
        'div',
        { class: 'order-amount' },
        h('span', { class: 'order-amount-label' }, '托管总额'),
        h('span', { class: 'order-amount-value' }, fmtMoney(order.total_fee))
      )
    ),
    actions.length ? h('div', { class: 'order-actions' }, actions) : null
  );
}

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M3 · 订单履约', title: '我的订单', iconName: 'list' }),
      authRequired('请先登录后查看你发布的订单。')
    );
    return;
  }

  const head = pageHead({
    eyebrow: 'M3 · 订单履约',
    title: '我的订单',
    subtitle: '查看你发布的全部跑腿订单：状态、托管金额、送达截止与取件码脱敏摘要；取消、核验签收、评价与发起纠纷均在此完成。',
    iconName: 'list',
    actions: [
      btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'my-orders-refresh', onClick: () => runtime.refreshView() }),
      btn('去发单', { iconName: 'plus', variant: 'primary', size: 'sm', testid: 'my-orders-create', onClick: () => runtime.navigate('create-order') }),
    ],
  });

  container.replaceChildren(head, viewLoading('正在加载我的订单…'));

  let orders;
  try {
    orders = await api('/api/orders/mine');
  } catch (error) {
    if (!container.isConnected || error.status === 401) return;
    container.replaceChildren(
      head,
      errorPanel(error.message || '订单加载失败', () => runtime.refreshView(), '我的订单加载失败')
    );
    return;
  }
  if (!container.isConnected) return;
  if (!Array.isArray(orders)) orders = [];

  let filter = 'all';

  function renderContent() {
    const activeFilter = FILTERS.find((f) => f.value === filter) || FILTERS[0];
    const filtered = orders.filter(activeFilter.match);
    const counts = {};
    for (const f of FILTERS) counts[f.value] = orders.filter(f.match).length;
    const activeCount = counts.active;
    const completedCount = counts.completed;
    const timeoutCount = orders.filter((o) => o.is_timeout).length;

    const summary = summaryStrip([
      { label: '累计发单', value: String(orders.length), tone: 'teal', testid: 'my-orders-total' },
      { label: '进行中 / 待接单', value: String(activeCount), tone: 'amber', testid: 'my-orders-active' },
      { label: '已完成结算', value: String(completedCount), tone: 'green', testid: 'my-orders-completed' },
      { label: '超时预警', value: String(timeoutCount), tone: timeoutCount > 0 ? 'danger' : '', testid: 'my-orders-timeout' },
    ]);

    const tabs = filterTabs(
      FILTERS.map((f) => ({ value: f.value, label: f.label, count: counts[f.value] })),
      filter,
      (value) => {
        filter = value;
        renderContent();
      },
      'my-orders-filter'
    );

    let list;
    if (!filtered.length) {
      list = emptyState({
        iconName: 'inbox',
        title: orders.length ? '该筛选下暂无订单' : '还没有发布过订单',
        text: orders.length
          ? '切换上方筛选标签查看其它状态的订单。'
          : '选择取件驿站与送达地点、填写取件码，实时查看五项透明计价后即可发布第一笔跑腿订单。',
        action: btn('去发单', { iconName: 'plus', variant: 'primary', size: 'sm', testid: 'my-orders-empty-create', onClick: () => runtime.navigate('create-order') }),
      });
    } else {
      list = h(
        'div',
        { class: 'orders-list', 'data-testid': 'my-orders-list' },
        filtered.map((order) => buildOrderCard(order))
      );
    }

    container.replaceChildren(head, summary, h('div', { class: 'list-toolbar' }, tabs, h('span', { class: 'list-count', 'data-testid': 'my-orders-count' }, `共 ${filtered.length} 笔`)), list);
  }

  renderContent();
}
