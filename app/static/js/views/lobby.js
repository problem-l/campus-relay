/**
 * 顺路大厅（shot_04）：仅认证骑手可见。
 * 按 match_score 降序展示可解释匹配分、路线、规格、费用与截止时间；
 * 抢单使用乐观锁 version，409 时提示「手慢了」并刷新列表。
 */

import { api } from '../api.js';
import { state, runtime, isApprovedRunner } from '../state.js';
import {
  h,
  icon,
  toast,
  notifyError,
  viewLoading,
  errorPanel,
  emptyState,
  fmtMoney,
  fmtDateShort,
  deadlineState,
  sizeLabel,
  zoneLabel,
  reasonChips,
  tag,
} from '../ui.js';
import { openOrderDetail } from '../order-actions.js';
import { pageHead, btn, setBtnBusy, authRequired, round2 } from './common.js';

const SCORE_RULES = [
  { label: '同驿站顺路', score: '+40', key: 'station' },
  { label: '同楼栋直达', score: '+30', key: 'drop' },
  { label: '同片区顺带', score: '+20', key: 'zone' },
  { label: '时窗充裕适配', score: '+10', key: 'window' },
];

function ratePct(rate) {
  return `${(Number(rate) * 100).toFixed(2).replace(/\.?0+$/, '')}%`;
}

function buildGrabButton(order) {
  const button = btn('立即抢单', { iconName: 'zap', variant: 'teal', testid: 'grab-order', attrs: { 'data-order-id': String(order.id) } });
  button.classList.add('grab-btn');
  button.addEventListener('click', async () => {
    if (button.dataset.busy === '1') return;
    setBtnBusy(button, true, '抢单中…');
    try {
      await api(`/api/orders/${order.id}/grab`, { method: 'POST', body: { version: order.version } });
      toast(`抢单成功：${order.order_no || `订单 #${order.id}`} 已进入「我的接单」，请尽快取件`, 'success', '抢单成功');
      await runtime.refreshSession();
      runtime.navigate('runner-orders');
    } catch (error) {
      setBtnBusy(button, false);
      if (!error || error.status === 401) return;
      if (error.status === 409) {
        state.lobbyNotice = {
          type: 'warning',
          text: '手慢了，该订单已被其他骑手抢走或版本已变化；大厅列表已刷新，请选择其它订单。',
        };
        toast('手慢了，该订单刚刚被其他骑手抢走，已为你刷新大厅', 'warning', '抢单失败');
        await runtime.refreshView();
        return;
      }
      if (error.status === 403) {
        state.lobbyNotice = { type: 'error', text: error.message || '当前信用档位或骑手资格不允许抢单。' };
        notifyError(error, '无法抢单');
        await runtime.afterChange();
        return;
      }
      notifyError(error, '抢单失败');
    }
  });
  return button;
}

function buildLobbyCard(order, user, rules) {
  const score = Number(order.match_score) || 0;
  const deadline = deadlineState(order.deadline_at);
  const total = Number(order.total_fee) || 0;
  const platformRate = Number(user.credit_score) >= 90 ? Number(rules.high_credit_platform_rate != null ? rules.high_credit_platform_rate : 0.02) : Number(rules.platform_rate != null ? rules.platform_rate : 0.05);
  const insuranceRate = Number(rules.insurance_rate != null ? rules.insurance_rate : 0.02);
  const estimate = round2(total - round2(total * platformRate) - round2(total * insuranceRate));
  const scoreClass = score >= 80 ? 'high' : score >= 40 ? 'mid' : 'low';

  const facts = [
    ['包裹规格', sizeLabel(order.package_size)],
    ['加急赏金', Number(order.urgent_tip) > 0 ? `+${fmtMoney(order.urgent_tip)}` : '无'],
    ['高峰溢价', order.is_peak ? '已含高峰溢价' : '无'],
    ['送达截止', `${fmtDateShort(order.deadline_at)} · ${deadline.text}`, deadline.overdue],
    ['发单人', order.creator_name || '—'],
    ['取件码', '抢单前隐藏'],
  ];

  return h(
    'article',
    {
      class: `lobby-card${score >= 80 ? ' lobby-card--top' : ''}`,
      'data-testid': 'lobby-order-card',
      'data-order-id': String(order.id),
      'data-match-score': String(score),
    },
    h(
      'div',
      { class: `lobby-score lobby-score--${scoreClass}`, 'data-testid': 'lobby-score' },
      h('span', { class: 'lobby-score-num' }, String(score)),
      h('span', { class: 'lobby-score-label' }, '顺路匹配'),
      h('span', { class: 'lobby-score-sub' }, '满分 100')
    ),
    h(
      'div',
      { class: 'lobby-main' },
      h(
        'div',
        { class: 'lobby-head' },
        h('span', { class: 'order-no mono' }, order.order_no || `订单 #${order.id}`),
        h(
          'div',
          { class: 'badge-row' },
          order.is_peak ? tag('高峰溢价', 'peak') : null,
          Number(order.urgent_tip) > 0 ? tag(`加急 +${fmtMoney(order.urgent_tip)}`, 'tip') : null,
          tag(sizeLabel(order.package_size), 'size')
        )
      ),
      h(
        'div',
        { class: 'lobby-route' },
        icon('map-pin', 16),
        h('span', {}, order.pickup_loc_name || '—'),
        h('span', { class: 'lobby-route-zone' }, zoneLabel(order.pickup_zone)),
        h('span', { class: 'lobby-route-sep', 'aria-hidden': 'true' }, icon('arrow-right', 15)),
        h('span', {}, order.drop_loc_name || '—'),
        h('span', { class: 'lobby-route-zone' }, zoneLabel(order.drop_zone))
      ),
      reasonChips(order.match_reasons),
      h(
        'div',
        { class: 'lobby-facts' },
        facts.map(([label, value, danger]) =>
          h(
            'div',
            { class: `lobby-fact${danger ? ' lobby-fact--danger' : ''}` },
            h('span', { class: 'lobby-fact-label' }, label),
            h('span', { class: 'lobby-fact-value' }, value)
          )
        )
      )
    ),
    h(
      'div',
      { class: 'lobby-side' },
      h(
        'div',
        { class: 'lobby-fee' },
        h('span', { class: 'lobby-fee-label' }, '托管总额'),
        h('span', { class: 'lobby-fee-value' }, fmtMoney(total)),
        h('span', { class: 'lobby-fee-sub' }, `预计到手 ${fmtMoney(estimate)}（抽成 ${ratePct(platformRate)} + 保障金 ${ratePct(insuranceRate)}）`)
      ),
      h(
        'div',
        { class: 'lobby-side-actions' },
        h('span', { class: 'lock-note' }, icon('lock', 13), '取件码抢单前隐藏'),
        btn('详情', {
          iconName: 'list',
          variant: 'outline',
          size: 'sm',
          testid: 'lobby-view-order',
          attrs: { 'data-order-id': String(order.id) },
          onClick: () => openOrderDetail(order.id),
        }),
        buildGrabButton(order)
      )
    )
  );
}

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M3 · 顺路大厅', title: '顺路大厅', iconName: 'zap' }),
      authRequired('请先登录认证骑手账号后进入顺路大厅。')
    );
    return;
  }
  if (!isApprovedRunner(user)) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M3 · 顺路大厅', title: '顺路大厅', iconName: 'zap' }),
      emptyState({
        iconName: 'lock',
        title: '仅认证骑手可进入顺路大厅',
        text: '你当前还不是认证骑手。可在「信用与认证」提交骑手实名申请，或切换为演示骑手 run_top / run_norm 体验抢单。',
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

  const rules = state.rules || {};
  const locations = state.locations || [];
  const prefPickup = locations.find((loc) => loc.id === user.preferred_pickup_id);
  const prefDrop = locations.find((loc) => loc.id === user.preferred_drop_id);
  const creditChip = h(
    'span',
    { class: 'balance-chip', 'data-testid': 'lobby-credit-chip' },
    icon('shield', 14),
    `信用 ${user.credit_score} 分 · ${user.credit_tier || '—'} · 在途 ${user.active_runner_orders != null ? user.active_runner_orders : 0}/${user.max_active_orders != null ? user.max_active_orders : '—'}`
  );
  const head = pageHead({
    eyebrow: 'M3 · 顺路大厅',
    title: '顺路大厅',
    subtitle: '按同驿站 +40、同楼栋 +30、同片区 +20、时窗 +10 的可解释匹配分降序排列；取件码在抢单前对所有人隐藏，抢单成功后订单进入「我的接单」。',
    iconName: 'zap',
    actions: [
      creditChip,
      btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'lobby-refresh', onClick: () => runtime.refreshView() }),
    ],
  });

  container.replaceChildren(head, viewLoading('正在加载顺路大厅…'));

  let orders;
  try {
    orders = await api('/api/orders/lobby');
  } catch (error) {
    if (!container.isConnected || error.status === 401) return;
    if (error.status === 403) {
      container.replaceChildren(
        head,
        emptyState({
          iconName: 'lock',
          title: '当前身份无法访问顺路大厅',
          text: error.message || '仅认证骑手可查看顺路大厅（普通用户与管理员返回 403）。',
          action: btn('切换为认证骑手（run_top）', { iconName: 'refresh', variant: 'teal', onClick: () => runtime.demoSwitch('run_top') }),
        })
      );
      return;
    }
    container.replaceChildren(head, errorPanel(error.message || '顺路大厅加载失败', () => runtime.refreshView(), '顺路大厅加载失败'));
    return;
  }
  if (!container.isConnected) return;

  const list = (Array.isArray(orders) ? orders : []).slice().sort((a, b) => {
    const scoreDiff = (Number(b.match_score) || 0) - (Number(a.match_score) || 0);
    if (scoreDiff !== 0) return scoreDiff;
    const feeDiff = (Number(b.total_fee) || 0) - (Number(a.total_fee) || 0);
    if (feeDiff !== 0) return feeDiff;
    return String(a.created_at || '').localeCompare(String(b.created_at || ''));
  });

  const notice = state.lobbyNotice;
  state.lobbyNotice = null;
  const nodes = [head];

  if (notice) {
    nodes.push(
      h(
        'div',
        { class: `alert ${notice.type === 'error' ? 'alert--danger' : 'alert--warning'}`, 'data-testid': 'lobby-notice', role: 'status' },
        icon('alert-triangle', 16),
        h('div', {}, notice.text)
      )
    );
  }

  const rulesStrip = h(
    'div',
    { class: 'score-rules', 'data-testid': 'lobby-score-rules' },
    h('span', { class: 'score-rules-title' }, icon('cpu', 15), '匹配分构成（满分 100）'),
    SCORE_RULES.map((r) => h('span', { class: `score-rule score-rule--${r.key}` }, h('span', {}, r.label), h('strong', {}, r.score))),
    h('span', { class: 'score-rules-note' }, '按 match_score 降序 · 并列时托管总额高者优先')
  );

  const prefText = prefPickup || prefDrop
    ? `你的顺路偏好：${prefPickup ? prefPickup.name : '未设置驿站'} → ${prefDrop ? prefDrop.name : '未设置楼栋'}`
    : '你尚未设置顺路偏好，可在「信用与认证」中设置常取驿站与常送楼栋提高匹配分。';
  const subStrip = h(
    'div',
    { class: 'lobby-substrip' },
    h('span', { class: 'lobby-total', 'data-testid': 'lobby-count' }, icon('inbox', 15), `待抢订单 ${list.length} 笔`),
    h('span', { class: 'lobby-pref' }, icon('map-pin', 14), prefText)
  );

  nodes.push(rulesStrip, subStrip);

  if (!list.length) {
    nodes.push(
      emptyState({
        iconName: 'inbox',
        title: '顺路大厅暂时没有待抢订单',
        text: '所有 PENDING 订单都已被抢走或还没有人发单。可以等待发单同学发布新订单，或稍后刷新大厅。',
        action: btn('刷新大厅', { iconName: 'refresh', variant: 'primary', size: 'sm', testid: 'lobby-empty-refresh', onClick: () => runtime.refreshView() }),
      })
    );
  } else {
    nodes.push(
      h(
        'div',
        { class: 'lobby-grid', 'data-testid': 'lobby-list' },
        list.map((order) => buildLobbyCard(order, user, rules))
      )
    );
  }

  container.replaceChildren(...nodes);
}
