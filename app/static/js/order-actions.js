/**
 * 订单相关的弹窗与操作：详情、取件码水印、取件/送达/延时/弃单/取消、
 * 核验结算、评价、发起纠纷、纠纷回复、管理员裁决。
 */

import { api } from './api.js';
import { state, runtime } from './state.js';
import {
  h,
  icon,
  toast,
  notifyError,
  openModal,
  confirmDialog,
  viewLoading,
  errorPanel,
  emptyState,
  fmtMoney,
  fmtMoneySigned,
  fmtDateTime,
  fmtDateShort,
  deadlineState,
  statusLabel,
  statusBadge,
  timeoutBadge,
  sizeLabel,
  zoneLabel,
  reasonTypeLabel,
  decisionLabel,
  disputeStatusLabel,
  orderActionLabel,
  stars,
  deltaBadge,
  tag,
  watermarkLayer,
  creditTierFor,
  ACTIVE_RUNNER_STATUSES,
  ELIGIBLE_DISPUTE_STATUSES,
  PICKUP_VISIBLE_STATUSES,
  REASON_LABELS,
  ORDER_ACTION_LABELS,
} from './ui.js';

const round2 = (value) => Math.round((Number(value) + Number.EPSILON) * 100) / 100;

export async function applyMutation(onMutation, updatedOrder) {
  try {
    if (typeof onMutation === 'function') {
      await onMutation(updatedOrder);
    } else {
      await runtime.afterChange();
    }
  } catch (error) {
    if (!error || error.status !== 401) {
      /* 刷新失败不阻断主流程 */
    }
  }
}

/* ------------------------------------------------------------------ */
/* 取件码卡片（水印 + 防复制）                                           */
/* ------------------------------------------------------------------ */

function guardCopy(card, message = '取件码受动态水印保护，禁止复制；请本人履约使用。') {
  const prevent = (event) => {
    event.preventDefault();
    toast(message, 'warning', '禁止复制');
  };
  card.addEventListener('copy', prevent);
  card.addEventListener('cut', prevent);
  return card;
}

function buildPickupCodeCard(detail, user, { inline = true } = {}) {
  const code = detail.pickup_code;
  const card = h(
    'div',
    {
      class: `pickup-code-card pickup-code-card--inline`,
      'data-testid': 'pickup-code-card-inline',
    },
    h(
      'div',
      { class: 'pickup-code-head' },
      h('span', { class: 'pcc-label' }, icon('key', 15), '取件码'),
      h('span', { class: 'lock-chip' }, icon('lock', 12), '仅相关方可见')
    ),
    h('div', { class: 'pickup-code-value', 'data-testid': 'pickup-code-value-inline' }, code),
    h(
      'div',
      { class: 'pickup-code-meta' },
      `取件驿站：${detail.pickup_loc_name || '—'} · 订单状态：${statusLabel(detail.status)}`
    ),
    watermarkLayer(user, 'watermark-inline'),
    h(
      'div',
      { class: 'pickup-code-hint' },
      icon('shield', 13),
      `防复制提示：已叠加「${user ? user.student_no : ''} ${user ? user.name : ''}」动态水印，禁止复制、截图或转发；订单进入终态后明文自动销毁。`
    )
  );
  if (inline) card.classList.add('pickup-code-card--inline');
  guardCopy(card);
  return card;
}

function buildLockedCodeCard(detail) {
  const status = detail.status;
  const terminal = ['COMPLETED', 'CANCELLED', 'RESOLVED_REFUND', 'RESOLVED_RELEASE'].includes(status);
  let title = '取件码已隐藏';
  let text = '仅发单人、中标骑手与管理员在履约期间可查看明文取件码。';
  if (terminal) {
    title = '取件码明文已销毁';
    text = '订单已进入终态，明文取件码已在结算事务中清空销毁，仅保留脱敏摘要。';
  } else if (status === 'PENDING') {
    title = '订单待接单';
    text = '抢单前不向任何角色展示明文取件码，仅展示脱敏摘要。';
  }
  return h(
    'div',
    { class: 'code-locked-card', 'data-testid': 'pickup-code-locked' },
    h('div', { class: 'locked-icon' }, icon('lock', 20)),
    h('div', { class: 'locked-main' }, h('div', { class: 'locked-title' }, title), h('div', { class: 'locked-text' }, text)),
    h('div', { class: 'locked-masked' }, h('span', {}, '脱敏摘要'), h('span', { class: 'mono' }, detail.pickup_code_masked || '****'))
  );
}

function buildVerifyCard(detail, user) {
  if (detail.verify_code) {
    return h(
      'div',
      { class: 'verify-card', 'data-testid': 'verify-code-card' },
      h('div', { class: 'pcc-label' }, icon('check-circle', 15), '签收核验码'),
      h('div', { class: 'verify-code-value mono' }, detail.verify_code),
      h('div', { class: 'verify-code-hint' }, '仅发单人可见 · 送达后请告知骑手输入此码完成核验，请勿提前泄露。')
    );
  }
  const isRunner = user && detail.runner_id === user.id;
  if (isRunner && detail.status === 'DELIVERED') {
    return h(
      'div',
      { class: 'verify-card verify-card--locked' },
      h('div', { class: 'pcc-label' }, icon('lock', 15), '签收核验码'),
      h('div', { class: 'verify-code-hint' }, '核验码仅发单人可见。请向发单人索取 4 位核验码，点击下方「核验签收」输入。')
    );
  }
  return null;
}

/* ------------------------------------------------------------------ */
/* 订单详情弹窗                                                        */
/* ------------------------------------------------------------------ */

function infoItem(label, value, extraClass = '') {
  return h('div', { class: `info-item ${extraClass}`.trim() }, h('div', { class: 'info-label' }, label), h('div', { class: 'info-value' }, value));
}

function detailSection(title, iconName, bodyNodes, extraClass = '') {
  return h(
    'section',
    { class: `detail-section ${extraClass}`.trim() },
    h('div', { class: 'detail-section-head' }, h('span', { class: 'detail-section-title' }, iconName ? icon(iconName, 16) : null, title)),
    h('div', { class: 'detail-section-body' }, bodyNodes)
  );
}

function buildRouteCard(detail) {
  const route = h(
    'div',
    { class: 'detail-route' },
    h(
      'div',
      { class: 'detail-loc' },
      h('span', { class: 'loc-dot loc-dot--pickup', 'aria-hidden': 'true' }),
      h('div', {}, h('div', { class: 'detail-loc-role' }, '取件驿站'), h('div', { class: 'detail-loc-name' }, detail.pickup_loc_name || '—'), h('div', { class: 'detail-loc-zone' }, zoneLabel(detail.pickup_zone)))
    ),
    h('div', { class: 'detail-route-arrow', 'aria-hidden': 'true' }, icon('arrow-right', 20)),
    h(
      'div',
      { class: 'detail-loc' },
      h('span', { class: 'loc-dot loc-dot--drop', 'aria-hidden': 'true' }),
      h('div', {}, h('div', { class: 'detail-loc-role' }, '送达地点'), h('div', { class: 'detail-loc-name' }, detail.drop_loc_name || '—'), h('div', { class: 'detail-loc-zone' }, zoneLabel(detail.drop_zone)))
    )
  );
  const chips = [tag(sizeLabel(detail.package_size), 'size')];
  if (detail.is_peak) chips.push(tag('高峰溢价', 'peak'));
  if (Number(detail.urgent_tip) > 0) chips.push(tag(`加急赏金 +${fmtMoney(detail.urgent_tip)}`, 'tip'));
  if (Number(detail.delay_count) > 0) chips.push(tag('已延时 +20 分钟', 'delay'));
  return h(
    'div',
    { class: 'detail-route-card' },
    route,
    h('div', { class: 'detail-chips' }, chips),
    detail.note ? h('div', { class: 'detail-note' }, h('span', { class: 'detail-note-label' }, '备注'), detail.note) : null
  );
}

function buildMoneySection(detail) {
  const settled = ['COMPLETED', 'RESOLVED_REFUND', 'RESOLVED_RELEASE'].includes(detail.status);
  const snapshot = detail.pricing_snapshot || {};
  const amountGrid = h(
    'div',
    { class: 'money-grid' },
    infoItem('订单总额', h('strong', { class: 'money-strong' }, fmtMoney(detail.total_fee))),
    infoItem('平台抽成', settled ? fmtMoney(detail.platform_fee) : '待结算'),
    infoItem('保障金入账', settled ? fmtMoney(detail.insurance_fee) : '待结算'),
    infoItem('骑手净收益', settled ? fmtMoney(detail.runner_income) : '待结算')
  );
  const breakdownKeys = [
    ['base_fee', '起步价'],
    ['cross_zone_fee', '跨区距离费'],
    ['size_fee', '规格阶梯费'],
    ['peak_fee', '高峰/天气溢价'],
    ['urgent_tip', '加急赏金'],
  ];
  const breakdown = h(
    'div',
    { class: 'snapshot-lines' },
    breakdownKeys.map(([key, label]) => {
      const amount = Number(snapshot[key]);
      const display = Number.isFinite(amount) && snapshot[key] !== undefined ? fmtMoney(amount) : '—';
      return h('div', { class: `snapshot-line snapshot-line--${key}` }, h('span', {}, label), h('span', { class: 'snapshot-amount' }, display));
    })
  );
  const rates = [];
  if (snapshot.platform_rate !== undefined) rates.push(`普通骑手抽成 ${(Number(snapshot.platform_rate) * 100).toFixed(2).replace(/\.?0+$/, '')}%`);
  if (snapshot.high_credit_platform_rate !== undefined) rates.push(`优质骑手抽成 ${(Number(snapshot.high_credit_platform_rate) * 100).toFixed(2).replace(/\.?0+$/, '')}%`);
  if (snapshot.insurance_rate !== undefined) rates.push(`保障金率 ${(Number(snapshot.insurance_rate) * 100).toFixed(2).replace(/\.?0+$/, '')}%`);
  return h(
    'div',
    { 'data-testid': 'detail-pricing' },
    amountGrid,
    h('div', { class: 'snapshot-box' }, h('div', { class: 'snapshot-title' }, icon('lock', 13), '计价快照 pricing_snapshot（下单时冻结）'), breakdown, rates.length ? h('div', { class: 'snapshot-rates' }, rates.join(' · ')) : null),
    h(
      'p',
      { class: 'detail-footnote' },
      settled
        ? '订单已结算：分账金额与取件码销毁均已在同一原子事务内落库。'
        : '资金当前由平台托管冻结；最终分账以核验签收或仲裁裁决时的冻结快照为准。'
    )
  );
}

function buildDisputeSection(dispute) {
  const rows = [
    infoItem('工单状态', h('span', { class: 'tag tag--soft' }, `工单 #${dispute.id} · ${disputeStatusLabel(dispute.status)}`)),
    infoItem('纠纷理由', tag(reasonTypeLabel(dispute.reason_type), 'danger')),
    infoItem('发起人', `${dispute.claimant_name || '—'}（信用 ${dispute.claimant_credit_score != null ? dispute.claimant_credit_score : '—'}）`),
    infoItem('中标骑手', dispute.runner_name || '—'),
  ];
  if (dispute.low_credit_claimant) rows.push(infoItem('风险提示', h('span', { class: 'badge badge--low' }, '低信用发起方')));
  rowPush(rows, '发单人举证', h('p', { class: 'statement-text' }, dispute.evidence_text || '—'));
  rowPush(rows, '骑手回复', h('p', { class: 'statement-text' }, dispute.runner_reply || '骑手尚未回复'));
  if (dispute.status === 'RESOLVED') {
    rowPush(
      rows,
      '裁决结果',
      h(
        'div',
        { class: 'resolution' },
        `${decisionLabel(dispute.decision)} · 发单人获赔 ${fmtMoney(dispute.payout_amount)} · 裁决人 ${dispute.resolved_by_name || '管理员'} · ${fmtDateTime(dispute.resolved_at)}`
      )
    );
  }
  return h('div', { class: 'detail-dispute', 'data-testid': 'detail-dispute' }, h('div', { class: 'info-grid' }, rows));
}

function rowPush(rows, label, valueNode) {
  rows.push(h('div', { class: 'info-item info-item--wide' }, h('div', { class: 'info-label' }, label), h('div', { class: 'info-value' }, valueNode)));
}

function buildReviewSection(review) {
  return h(
    'div',
    { class: 'detail-review', 'data-testid': 'detail-review' },
    h('div', { class: 'review-stars-line' }, stars(review.rating, 18), h('span', { class: 'review-rating-text' }, `${review.rating}.0 分`), review.credit_delta ? h('span', { class: 'delta-badge delta-badge--plus' }, `骑手信用 +${review.credit_delta}`) : null),
    h('p', { class: 'statement-text' }, review.comment || '发单人未填写评语'),
    h('div', { class: 'review-time' }, `评价时间：${fmtDateTime(review.created_at)}`)
  );
}

function buildTimeline(logs) {
  const list = Array.isArray(logs) ? logs : [];
  if (!list.length) {
    return h('div', { class: 'timeline-empty' }, '暂无订单日志');
  }
  return h(
    'ol',
    { class: 'timeline', 'data-testid': 'order-timeline' },
    list.map((log) => {
      const from = log.from_status ? statusLabel(log.from_status) : '';
      const to = log.to_status ? statusLabel(log.to_status) : '';
      let transition = '';
      if (from && to) transition = from === to ? to : `${from} → ${to}`;
      else transition = from || to;
      return h(
        'li',
        { class: 'timeline-item' },
        h('span', { class: 'timeline-dot', 'aria-hidden': 'true' }),
        h(
          'div',
          { class: 'timeline-main' },
          h(
            'div',
            { class: 'timeline-head' },
            h('strong', { class: 'timeline-action' }, orderActionLabel(log.action)),
            transition ? h('span', { class: 'timeline-transition' }, transition) : null,
            h('span', { class: 'timeline-time' }, fmtDateTime(log.created_at))
          ),
          h('div', { class: 'timeline-sub' }, `${log.operator_name || '系统'}${log.remark ? ` · ${log.remark}` : ''}`)
        )
      );
    })
  );
}

function renderOrderDetailInto(modal, detail, reload) {
  const user = state.user;
  const isAdminUser = user && user.role === 'admin';
  const top = h(
    'div',
    { class: 'detail-top' },
    h(
      'div',
      { class: 'detail-top-main' },
      h('div', { class: 'detail-order-no mono' }, detail.order_no || `订单 #${detail.id}`),
      h('div', { class: 'detail-created' }, `创建于 ${fmtDateTime(detail.created_at)} · 版本 v${detail.version != null ? detail.version : 1}`)
    ),
    h(
      'div',
      { class: 'badge-row' },
      detail.is_timeout ? timeoutBadge() : null,
      statusBadge(detail.status),
      deadlineChip(detail)
    )
  );

  const codes = h('div', { class: 'detail-codes-grid' });
  const pickupNode = detail.pickup_code ? buildPickupCodeCard(detail, user) : buildLockedCodeCard(detail);
  codes.appendChild(pickupNode);
  const verifyNode = buildVerifyCard(detail, user);
  if (verifyNode) codes.appendChild(verifyNode);

  const people = h(
    'div',
    { class: 'info-grid' },
    infoItem('发单人', `${detail.creator ? `${detail.creator.name}（${detail.creator.student_no}）` : detail.creator_name || '—'}`),
    infoItem('中标骑手', detail.runner ? `${detail.runner.name}（${detail.runner.student_no}）` : detail.runner_name || '待接单'),
    infoItem('取件凭证 pickup_proof', detail.pickup_proof || '—', 'info-item--wide'),
    infoItem('延时次数', Number(detail.delay_count) > 0 ? '已申请延时 1 次（+20 分钟）' : '未申请延时'),
    infoItem('当前在途状态', detail.is_timeout ? '已超时（保留原状态）' : '正常'),
    infoItem('创建时间', fmtDateTime(detail.created_at)),
    infoItem('接单时间', fmtDateTime(detail.accepted_at)),
    infoItem('取件时间', fmtDateTime(detail.picked_up_at)),
    infoItem('送达时间', fmtDateTime(detail.delivered_at)),
    infoItem('送达截止', fmtDateTime(detail.deadline_at)),
    infoItem('完成时间', fmtDateTime(detail.completed_at))
  );

  const sections = [
    top,
    buildRouteCard(detail),
    detailSection('取件凭证与核验码', 'key', codes),
    detailSection('金额与分账', 'wallet', buildMoneySection(detail)),
    detailSection('参与方与履约时间', 'users', people),
  ];
  if (detail.dispute) sections.push(detailSection('纠纷摘要', 'scale', buildDisputeSection(detail.dispute), 'detail-section--dispute'));
  if (detail.review) sections.push(detailSection('评价摘要', 'star', buildReviewSection(detail.review)));
  sections.push(detailSection('订单时间线 order_logs', 'clock', buildTimeline(detail.order_logs)));

  modal.setHeader('订单详情', detail.order_no || `订单 #${detail.id}`);
  modal.setContent(sections);

  const closeBtn = h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '关闭');
  const actionBtns = orderActionButtons(detail, {
    user,
    source: 'detail',
    onMutation: async (updated) => {
      await runtime.afterChange();
      if (!modal.isOpen()) return;
      if (updated) {
        renderOrderDetailInto(modal, updated, reload);
      } else {
        await reload();
      }
    },
    runnerCredit: undefined,
  });
  if (isAdminUser && detail.dispute && detail.dispute.status === 'OPEN') {
    // 由 orderActionButtons 追加裁决按钮
  }
  modal.setFooter(actionBtns.length ? [closeBtn, ...actionBtns] : [closeBtn]);
}

function deadlineChip(detail) {
  if (!ACTIVE_RUNNER_STATUSES.includes(detail.status)) return null;
  const info = deadlineState(detail.deadline_at);
  return h('span', { class: `deadline-chip ${info.overdue ? 'deadline-chip--overdue' : ''}`.trim() }, icon('clock', 13), info.text);
}

export async function openOrderDetail(orderOrId, options = {}) {
  const orderId = orderOrId && typeof orderOrId === 'object' ? orderOrId.id : orderOrId;
  const modal = openModal({
    title: '订单详情',
    subtitle: `订单 #${orderId}`,
    size: 'lg',
    testid: 'order-detail-modal',
    content: h('div', { class: 'modal-loading' }, viewLoading('正在加载订单详情…')),
    footer: null,
  });
  if (!modal) return null;
  let seq = 0;
  async function load() {
    const current = ++seq;
    modal.setContent(h('div', { class: 'modal-loading' }, viewLoading('正在加载订单详情…')));
    try {
      const detail = await api(`/api/orders/${orderId}`);
      if (!modal.isOpen() || current !== seq) return;
      renderOrderDetailInto(modal, detail, load);
    } catch (error) {
      if (!modal.isOpen() || current !== seq || error.status === 401) return;
      modal.setContent(errorPanel(error.message || '订单加载失败', () => load(), '订单加载失败'));
    }
  }
  await load();
  return modal;
}

/* ------------------------------------------------------------------ */
/* 取件码弹窗（专属弹窗，水印 data-testid="watermark"）                  */
/* ------------------------------------------------------------------ */

export async function openPickupCodeModal(orderId, options = {}) {
  const modal = openModal({
    title: '取件码',
    subtitle: `订单 #${orderId}`,
    size: 'md',
    testid: 'pickup-code-modal',
    content: h('div', { class: 'modal-loading' }, viewLoading('正在加载取件码…')),
    footer: null,
  });
  if (!modal) return null;
  let seq = 0;
  async function load() {
    const current = ++seq;
    try {
      const detail = await api(`/api/orders/${orderId}`);
      if (!modal.isOpen() || current !== seq) return;
      modal.setHeader('取件码', detail.order_no || `订单 #${orderId}`);
      const user = state.user;
      const body = [
        h(
          'div',
          { class: 'pickup-brief' },
          h('div', { class: 'pickup-brief-main' }, h('span', { class: 'pickup-brief-route' }, `${detail.pickup_loc_name || '—'} → ${detail.drop_loc_name || '—'}`), h('span', { class: 'pickup-brief-sub' }, `截止 ${fmtDateTime(detail.deadline_at)} · 发单人 ${detail.creator_name || '—'}`)),
          h('div', { class: 'pickup-brief-badges' }, detail.is_timeout ? timeoutBadge() : null, statusBadge(detail.status))
        ),
      ];
      if (detail.pickup_code) {
        const card = h(
          'div',
          { class: 'pickup-code-card pickup-code-card--modal', 'data-testid': 'pickup-code-card' },
          h(
            'div',
            { class: 'pickup-code-head' },
            h('span', { class: 'pcc-label' }, icon('key', 16), '取件码'),
            h('span', { class: 'lock-chip' }, icon('lock', 12), '仅相关方可见')
          ),
          h('div', { class: 'pickup-code-value pickup-code-value--xl', 'data-testid': 'pickup-code-value' }, detail.pickup_code),
          h('div', { class: 'pickup-code-meta' }, `${detail.pickup_loc_name || '—'} · 状态：${statusLabel(detail.status)} · 截止 ${fmtDateTime(detail.deadline_at)}`),
          watermarkLayer(user, 'watermark'),
          h(
            'div',
            { class: 'pickup-code-hint' },
            icon('shield', 14),
            `防复制提示：本取件码已叠加当前用户「${user ? user.student_no : ''} ${user ? user.name : ''}」学号姓名动态平铺水印（不可选中、不拦截操作），禁止复制、截图或外传；泄露可溯源。`
          )
        );
        guardCopy(card);
        body.push(card);
        body.push(
          h(
            'div',
            { class: 'alert alert--warning alert--compact' },
            icon('alert-triangle', 16),
            h('div', {}, '取件码仅限本人履约使用，请到驿站核对包裹后使用；送达后由发单人核验，订单进入终态时明文自动销毁。')
          )
        );
      } else {
        body.push(buildLockedCodeCard(detail));
      }
      modal.setContent(body);
      modal.setFooter(
        h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '关闭'),
        h(
          'button',
          {
            type: 'button',
            class: 'btn btn-primary',
            'data-testid': 'pickup-code-open-detail',
            onclick: () => {
              modal.close();
              openOrderDetail(orderId);
            },
          },
          icon('list', 15),
          '查看订单详情'
        )
      );
    } catch (error) {
      if (!modal.isOpen() || current !== seq || error.status === 401) return;
      modal.setContent(errorPanel(error.message || '取件码加载失败', () => { modal.setContent(h('div', { class: 'modal-loading' }, viewLoading('正在加载取件码…'))); load(); }, '取件码加载失败'));
    }
  }
  await load();
  return modal;
}

/* ------------------------------------------------------------------ */
/* 取件凭证 / 核验 / 评价 / 纠纷 / 回复                                    */
/* ------------------------------------------------------------------ */

export function openPickupProofModal(order, options = {}) {
  const { onMutation } = options;
  const input = h('input', {
    type: 'text',
    class: 'input',
    id: 'pickup-proof-input',
    'data-testid': 'pickup-proof-input',
    placeholder: '如：已核对出库码 3-102-89，包裹外观完好',
    maxlength: 120,
    autocomplete: 'off',
    'data-autofocus': 'true',
  });
  const errorEl = h('div', { class: 'field-error', hidden: true });
  const modal = openModal({
    title: '确认取件',
    subtitle: order.order_no || `订单 #${order.id}`,
    size: 'md',
    testid: 'pickup-proof-modal',
    content: h(
      'div',
      { class: 'form-stack' },
      h(
        'div',
        { class: 'verify-order-brief' },
        h('div', { class: 'vob-route' }, `${order.pickup_loc_name || '取件驿站'} → ${order.drop_loc_name || '送达地点'}`),
        h('div', { class: 'vob-meta' }, `订单金额 ${fmtMoney(order.total_fee)} · 状态「${statusLabel(order.status)}」`)
      ),
      h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'pickup-proof-input' }, '取件凭证 ', h('span', { class: 'req' }, '*')), input, h('p', { class: 'hint' }, '请填写取件凭证说明或模拟凭证编号（如驿站出库码、包裹特征、拍照编号）。提交后订单进入「配送中」。'), errorEl)
    ),
    footer: [
      h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '取消'),
      h(
        'button',
        {
          type: 'button',
          class: 'btn btn-primary',
          id: 'pickup-submit',
          'data-testid': 'submit-pickup',
          onclick: async () => {
            const value = input.value.trim();
            if (!value) {
              errorEl.textContent = '取件凭证不能为空';
              errorEl.hidden = false;
              input.focus();
              return;
            }
            errorEl.hidden = true;
            const btn = document.getElementById('pickup-submit');
            if (btn.dataset.busy === '1') return;
            btn.dataset.busy = '1';
            btn.disabled = true;
            btn.classList.add('is-busy');
            btn.textContent = '提交中…';
            try {
              const updated = await api(`/api/orders/${order.id}/pickup`, { method: 'POST', body: { pickup_proof: value } });
              toast('已确认取件，订单进入「配送中」', 'success', '取件成功');
              modal.close();
              await applyMutation(onMutation, updated);
            } catch (error) {
              notifyError(error, '取件失败');
              errorEl.textContent = error.message || '取件失败';
              errorEl.hidden = false;
              btn.dataset.busy = '0';
              btn.disabled = false;
              btn.classList.remove('is-busy');
              btn.textContent = '确认取件';
            }
          },
        },
        icon('box', 15),
        '确认取件'
      ),
    ],
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      modal.footer.querySelector('[data-testid="submit-pickup"]').click();
    }
  });
  return modal;
}

export async function openVerifyModal(orderOrId, options = {}) {
  const orderId = orderOrId && typeof orderOrId === 'object' ? orderOrId.id : orderOrId;
  const { onMutation } = options;
  const modal = openModal({
    title: '核验签收',
    subtitle: `订单 #${orderId}`,
    size: 'md',
    testid: 'verify-modal',
    content: h('div', { class: 'modal-loading' }, viewLoading('正在加载订单信息…')),
    footer: null,
  });
  if (!modal) return null;
  let detail = null;

  async function loadAndShow() {
    modal.setContent(h('div', { class: 'modal-loading' }, viewLoading('正在加载订单信息…')));
    try {
      detail = await api(`/api/orders/${orderId}`);
      if (!modal.isOpen()) return;
      if (detail.status !== 'DELIVERED') {
        modal.setHeader('核验签收', detail.order_no || `订单 #${orderId}`);
        modal.setContent(
          h(
            'div',
            { class: 'notice-panel' },
            h('div', { class: 'notice-icon' }, icon('info', 24)),
            h('div', {}, h('div', { class: 'notice-title' }, '当前订单不可核验签收'), h('p', { class: 'notice-text' }, `订单当前状态为「${statusLabel(detail.status)}」，仅「已送达待核验」状态可提交核验码。`))
          )
        );
        modal.setFooter(h('button', { type: 'button', class: 'btn btn-primary', onclick: () => modal.close() }, '知道了'));
        return;
      }
      renderVerifyForm(detail);
    } catch (error) {
      if (!modal.isOpen() || error.status === 401) return;
      modal.setContent(errorPanel(error.message || '订单加载失败', () => loadAndShow(), '订单加载失败'));
    }
  }

  function renderVerifyForm(currentDetail) {
    const user = state.user;
    const isCreator = user && currentDetail.creator_id === user.id;
    modal.setHeader('核验签收', currentDetail.order_no || `订单 #${orderId}`);
    const input = h('input', {
      type: 'text',
      class: 'input verify-code-input',
      id: 'verify-code-input',
      'data-testid': 'verify-code-input',
      placeholder: '请输入 4 位数字核验码',
      inputmode: 'numeric',
      maxlength: 4,
      autocomplete: 'one-time-code',
      'aria-label': '4 位核验码',
      'data-autofocus': 'true',
    });
    const errorEl = h('div', { class: 'field-error', hidden: true, 'data-testid': 'verify-error' });
    const body = [
      h(
        'div',
        { class: 'verify-order-brief' },
        h('div', { class: 'vob-route' }, `${currentDetail.pickup_loc_name || '取件驿站'} → ${currentDetail.drop_loc_name || '送达地点'}`),
        h('div', { class: 'vob-meta' }, `托管总额 ${fmtMoney(currentDetail.total_fee)} · 骑手 ${currentDetail.runner_name || '—'} · 送达于 ${fmtDateTime(currentDetail.delivered_at)}`)
      ),
      currentDetail.is_timeout
        ? h('div', { class: 'alert alert--warning alert--compact' }, icon('alert-triangle', 16), h('div', {}, '该订单已超过送达截止时间，核验后骑手信用将按超时规则 -8 分；状态仍保留「已送达待核验」。'))
        : null,
    ];
    if (isCreator && currentDetail.verify_code) {
      body.push(
        h(
          'div',
          { class: 'verify-code-hint-card' },
          h('div', { class: 'vch-main' }, h('div', { class: 'vch-label' }, icon('key', 14), '您的签收核验码（仅发单人可见）'), h('div', { class: 'vch-code mono', 'data-testid': 'creator-verify-code-hint' }, currentDetail.verify_code)),
          h('div', { class: 'vch-text' }, '请告知骑手在送达后输入此码完成核验；提交后托管资金原子分账，取件码明文立即销毁。')
        )
      );
    } else if (!isCreator) {
      body.push(h('div', { class: 'alert alert--info alert--compact' }, icon('info', 16), h('div', {}, '核验码仅发单人可见，请向发单人索取 4 位核验码后输入。')));
    }
    body.push(h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'verify-code-input' }, '4 位核验码 ', h('span', { class: 'req' }, '*')), input, h('p', { class: 'hint' }, '输入发单人提供的 4 位数字核验码。核验通过后订单变为「已完成」，核验码防重复结算。'), errorEl));
    modal.setContent(body[0], body.slice(1));

    const cancelBtn = h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '取消');
    const submitBtn = h('button', { type: 'button', class: 'btn btn-teal', id: 'verify-submit', 'data-testid': 'verify-submit' }, icon('check-circle', 16), '验证并完成签收');
    modal.setFooter(cancelBtn, submitBtn);

    const submit = async () => {
      const code = input.value.replace(/\s+/g, '');
      if (!/^\d{4}$/.test(code)) {
        errorEl.textContent = '请输入 4 位数字核验码';
        errorEl.hidden = false;
        input.focus();
        return;
      }
      errorEl.hidden = true;
      if (submitBtn.dataset.busy === '1') return;
      submitBtn.dataset.busy = '1';
      submitBtn.disabled = true;
      cancelBtn.disabled = true;
      submitBtn.classList.add('is-busy');
      submitBtn.textContent = '核验中…';
      try {
        const updated = await api(`/api/orders/${orderId}/verify`, { method: 'POST', body: { verify_code: code } });
        if (!modal.isOpen()) return;
        await applyMutation(onMutation, updated);
        if (!modal.isOpen()) return;
        renderSettlement(updated);
      } catch (error) {
        if (error.status === 401) return;
        errorEl.textContent = error.message || '核验失败，请重试';
        errorEl.hidden = false;
        notifyError(error, '核验失败');
        submitBtn.dataset.busy = '0';
        submitBtn.disabled = false;
        cancelBtn.disabled = false;
        submitBtn.classList.remove('is-busy');
        submitBtn.textContent = '验证并完成签收';
        if (error.status === 409) {
          await applyMutation(onMutation, undefined);
        }
      }
    };
    submitBtn.addEventListener('click', submit);
    input.addEventListener('input', () => {
      input.value = input.value.replace(/[^\d]/g, '').slice(0, 4);
    });
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        submit();
      }
    });
  }

  function renderSettlement(order) {
    const onTime = order.delivered_at && order.deadline_at ? String(order.delivered_at) <= String(order.deadline_at) : true;
    const creditText = onTime ? '骑手信用 +1（按时送达核验结算）' : '骑手信用 -8（超时送达扣分）';
    const creditTone = onTime ? 'plus' : 'minus';
    modal.setHeader('核验结算', order.order_no || `订单 #${order.id}`);
    modal.setDismissible(true);
    modal.setContent(
      h(
        'div',
        { class: 'settle-wrap', 'data-testid': 'verify-settlement' },
        h(
          'div',
          { class: 'settle-hero' },
          h('div', { class: 'settle-hero-icon' }, icon('check-circle', 30)),
          h('div', {}, h('div', { class: 'settle-title' }, '核验成功，订单已完成结算'), h('p', { class: 'settle-sub' }, '托管资金已按冻结快照原子分账，取件码明文已销毁，订单状态更新为「已完成」。'))
        ),
        h(
          'div',
          { class: 'settle-grid' },
          infoItem('托管总额 total_fee', h('strong', { class: 'money-strong' }, fmtMoney(order.total_fee))),
          infoItem('平台抽成 platform_fee', fmtMoney(order.platform_fee)),
          infoItem('保障金入账 insurance_fee', fmtMoney(order.insurance_fee)),
          infoItem('骑手净收益 runner_income', fmtMoney(order.runner_income))
        ),
        h(
          'div',
          { class: `settle-credit settle-credit--${creditTone}`, 'data-testid': 'verify-credit-change' },
          icon('award', 18),
          h('div', {}, h('strong', {}, creditText), h('div', { class: 'settle-credit-sub' }, onTime ? '准时判定：delivered_at ≤ deadline_at' : '超时判定：delivered_at > deadline_at；状态仍保留已完成结算'))
        ),
        h(
          'div',
          { class: 'settle-meta' },
          statusBadge(order.status),
          h('span', { class: 'muted' }, `完成时间 ${fmtDateTime(order.completed_at)} · 取件码脱敏 ${order.pickup_code_masked || '****'}`)
        ),
        onTime
          ? h('div', { class: 'alert alert--info alert--compact' }, icon('star', 15), h('div', {}, '发单人给出 4～5 星好评后，骑手可再获得 +1 信用分（每单限评一次）。'))
          : null
      )
    );
    const creator = state.user && order.creator_id === state.user.id;
    const closeBtn = h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '完成');
    if (creator && !order.review) {
      const reviewBtn = h('button', { type: 'button', class: 'btn btn-primary', id: 'settlement-review-btn', 'data-testid': 'review-after-verify' }, icon('star', 15), '去评价');
      reviewBtn.addEventListener('click', () => {
        openReviewModal(order, {
          onMutation: async (res) => {
            await applyMutation(onMutation, res && res.order ? res.order : order);
            if (modal.isOpen()) modal.close();
          },
        });
      });
      modal.setFooter(closeBtn, reviewBtn);
    } else {
      modal.setFooter(closeBtn);
    }
  }

  await loadAndShow();
  return modal;
}

export function openReviewModal(order, options = {}) {
  const { onMutation } = options;
  let rating = 5;
  const ratingText = { 1: '1 星 · 很差', 2: '2 星 · 较差', 3: '3 星 · 一般', 4: '4 星 · 满意', 5: '5 星 · 非常满意' };
  const labelEl = h('span', { class: 'star-label', 'data-testid': 'review-rating-label' }, ratingText[rating]);
  const starBtns = [];
  for (let i = 1; i <= 5; i += 1) {
    const btn = h(
      'button',
      {
        type: 'button',
        class: 'star-btn',
        'data-testid': `review-star-${i}`,
        'aria-label': `${i} 星`,
        'data-value': i,
        onclick: () => {
          rating = i;
          updateStars();
        },
      },
      icon('star', 28)
    );
    starBtns.push(btn);
  }
  function updateStars() {
    starBtns.forEach((btn, index) => {
      btn.classList.toggle('is-on', index + 1 <= rating);
    });
    labelEl.textContent = ratingText[rating];
  }
  const comment = h('textarea', {
    class: 'textarea',
    id: 'review-comment',
    'data-testid': 'review-comment',
    placeholder: '说说骑手的取件速度、沟通与包装情况吧（选填）',
    maxlength: 200,
    rows: 3,
  });
  const errorEl = h('div', { class: 'field-error', hidden: true });
  const modal = openModal({
    title: '评价订单',
    subtitle: `${order.order_no || `订单 #${order.id}`} · 骑手 ${order.runner_name || '—'}`,
    size: 'md',
    testid: 'review-modal',
    content: h(
      'div',
      { class: 'form-stack' },
      h(
        'div',
        { class: 'field' },
        h('label', { class: 'field-label' }, '整体评分 ', h('span', { class: 'req' }, '*')),
        h('div', { class: 'star-picker', role: 'radiogroup', 'aria-label': '评分' }, starBtns, labelEl),
        h('p', { class: 'hint' }, '评分 4～5 星视为好评，骑手信用 +1；每笔订单仅可评价一次。')
      ),
      h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'review-comment' }, '评语'), comment, errorEl)
    ),
    footer: [
      h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '取消'),
      h(
        'button',
        {
          type: 'button',
          class: 'btn btn-primary',
          id: 'review-submit',
          'data-testid': 'review-submit',
          onclick: async () => {
            const btn = document.getElementById('review-submit');
            if (btn.dataset.busy === '1') return;
            btn.dataset.busy = '1';
            btn.disabled = true;
            btn.classList.add('is-busy');
            btn.textContent = '提交中…';
            try {
              const body = { rating };
              const text = comment.value.trim();
              if (text) body.comment = text;
              const res = await api(`/api/orders/${order.id}/review`, { method: 'POST', body });
              toast(
                rating >= 4 ? `评价成功：感谢你的 ${rating} 星好评，骑手信用 +1` : `评价成功：感谢你的 ${rating} 星反馈`,
                'success',
                '评价成功'
              );
              modal.close();
              const updated = res && res.order ? res.order : undefined;
              await applyMutation(onMutation, updated);
            } catch (error) {
              if (error.status === 401) return;
              errorEl.textContent = error.message || '评价失败，请重试';
              errorEl.hidden = false;
              notifyError(error, '评价失败');
              btn.dataset.busy = '0';
              btn.disabled = false;
              btn.classList.remove('is-busy');
              btn.textContent = '提交评价';
              if (error.code === 'DUPLICATE_REVIEW') {
                modal.close();
                await applyMutation(onMutation, undefined);
              }
            }
          },
        },
        icon('star', 15),
        '提交评价'
      ),
    ],
  });
  updateStars();
  return modal;
}

export function openDisputeModal(order, options = {}) {
  const { onMutation } = options;
  const user = state.user || {};
  const lowCredit = Number(user.credit_score) < 60;
  const reasonSelect = h(
    'select',
    { class: 'select', id: 'dispute-reason', 'data-testid': 'dispute-reason' },
    Object.entries(REASON_LABELS).map(([value, label]) => h('option', { value }, label))
  );
  const evidence = h('textarea', {
    class: 'textarea',
    id: 'dispute-evidence',
    'data-testid': 'dispute-evidence',
    rows: 4,
    placeholder: lowCredit ? '信用分低于 60：请填写不少于 20 字的详细举证说明' : '请描述包裹问题、与骑手沟通情况与你的诉求（建议不少于 20 字）',
  });
  const counter = h('span', { class: 'char-counter', 'data-testid': 'dispute-evidence-count' }, '已输入 0 字');
  const errorEl = h('div', { class: 'field-error', hidden: true });
  const updateCounter = () => {
    const length = evidence.value.trim().length;
    counter.textContent = `已输入 ${length} 字`;
    counter.classList.toggle('char-counter--ok', lowCredit && length >= 20);
    counter.classList.toggle('char-counter--warn', lowCredit && length < 20);
  };
  evidence.addEventListener('input', updateCounter);
  const modal = openModal({
    title: '发起纠纷',
    subtitle: `${order.order_no || `订单 #${order.id}`} · 订单金额 ${fmtMoney(order.total_fee)}`,
    size: 'md',
    testid: 'dispute-modal',
    content: h(
      'div',
      { class: 'form-stack' },
      h(
        'div',
        { class: 'alert alert--warning alert--compact' },
        icon('alert-triangle', 16),
        h('div', {}, '发起纠纷后订单将进入「纠纷仲裁中」，托管资金冻结，由平台管理员裁决；仅可在核验结算前发起，每单仅可发起一次。')
      ),
      h(
        'div',
        { class: 'field' },
        h('label', { class: 'field-label', for: 'dispute-reason' }, '纠纷理由 ', h('span', { class: 'req' }, '*')),
        reasonSelect
      ),
      h(
        'div',
        { class: 'field' },
        h('label', { class: 'field-label', for: 'dispute-evidence' }, '举证说明 ', h('span', { class: 'req' }, '*')),
        evidence,
        h('div', { class: 'field-foot' }, h('span', { class: 'hint' }, lowCredit ? '你的信用分低于 60，举证说明须不少于 20 字，否则后端返回 EVIDENCE_TOO_SHORT。' : '请尽可能提供细节（包装、物品、时间、沟通记录等），便于管理员裁决。'), counter),
        errorEl
      )
    ),
    footer: [
      h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '取消'),
      h(
        'button',
        {
          type: 'button',
          class: 'btn btn-danger',
          id: 'dispute-submit',
          'data-testid': 'submit-dispute',
          onclick: async () => {
            const text = evidence.value.trim();
            if (!text) {
              errorEl.textContent = '请填写举证说明';
              errorEl.hidden = false;
              evidence.focus();
              return;
            }
            if (lowCredit && text.length < 20) {
              errorEl.textContent = `信用分低于 60 的发单人须填写不少于 20 字的举证说明（当前 ${text.length} 字）`;
              errorEl.hidden = false;
              evidence.focus();
              return;
            }
            errorEl.hidden = true;
            const btn = document.getElementById('dispute-submit');
            if (btn.dataset.busy === '1') return;
            btn.dataset.busy = '1';
            btn.disabled = true;
            btn.classList.add('is-busy');
            btn.textContent = '提交中…';
            try {
              await api('/api/disputes', {
                method: 'POST',
                body: { order_id: order.id, reason_type: reasonSelect.value, evidence_text: text },
              });
              toast('纠纷已发起，订单进入「纠纷仲裁中」，等待管理员裁决', 'success', '发起纠纷成功');
              modal.close();
              await applyMutation(onMutation, undefined);
            } catch (error) {
              if (error.status === 401) return;
              errorEl.textContent = error.message || '发起纠纷失败';
              errorEl.hidden = false;
              notifyError(error, '发起纠纷失败');
              btn.dataset.busy = '0';
              btn.disabled = false;
              btn.classList.remove('is-busy');
              btn.textContent = '提交纠纷申请';
              if (error.status === 409) {
                await applyMutation(onMutation, undefined);
              }
            }
          },
        },
        icon('scale', 15),
        '提交纠纷申请'
      ),
    ],
  });
  updateCounter();
  return modal;
}

export function openReplyDisputeModal(dispute, order, options = {}) {
  const { onMutation } = options;
  if (!dispute) return null;
  const replyInput = h('textarea', {
    class: 'textarea',
    id: 'reply-input',
    'data-testid': 'reply-input',
    rows: 4,
    placeholder: '请填写骑手抗辩与举证说明，如取件时的包裹状态、交付地点、拍照编号等',
  });
  replyInput.value = dispute.runner_reply || '';
  const errorEl = h('div', { class: 'field-error', hidden: true });
  const modal = openModal({
    title: '纠纷回复（骑手举证）',
    subtitle: `工单 #${dispute.id} · ${order && order.order_no ? order.order_no : dispute.order_no || ''}`,
    size: 'md',
    testid: 'reply-dispute-modal',
    content: h(
      'div',
      { class: 'form-stack' },
      h(
        'div',
        { class: 'dispute-brief' },
        h('div', { class: 'dispute-brief-row' }, h('span', { class: 'info-label' }, '纠纷理由'), tag(reasonTypeLabel(dispute.reason_type), 'danger')),
        h('div', { class: 'dispute-brief-row' }, h('span', { class: 'info-label' }, '发单人'), `${dispute.claimant_name || '—'}（信用 ${dispute.claimant_credit_score != null ? dispute.claimant_credit_score : '—'}）`),
        h('div', { class: 'statement' }, h('div', { class: 'statement-label' }, '发单人陈述与举证'), h('p', { class: 'statement-text' }, dispute.evidence_text || '—')),
        h('div', { class: 'dispute-brief-row' }, h('span', { class: 'info-label' }, '订单金额'), fmtMoney(dispute.total_fee))
      ),
      h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'reply-input' }, '骑手抗辩与举证 ', h('span', { class: 'req' }, '*')), replyInput, h('p', { class: 'hint' }, '回复仅在本工单待裁决期间可提交；管理员将结合双方陈述进行裁决。'), errorEl)
    ),
    footer: [
      h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '取消'),
      h(
        'button',
        {
          type: 'button',
          class: 'btn btn-primary',
          id: 'reply-submit',
          'data-testid': 'reply-submit',
          onclick: async () => {
            const text = replyInput.value.trim();
            if (!text) {
              errorEl.textContent = '纠纷回复不能为空';
              errorEl.hidden = false;
              replyInput.focus();
              return;
            }
            errorEl.hidden = true;
            const btn = document.getElementById('reply-submit');
            if (btn.dataset.busy === '1') return;
            btn.dataset.busy = '1';
            btn.disabled = true;
            btn.classList.add('is-busy');
            btn.textContent = '提交中…';
            try {
              await api(`/api/disputes/${dispute.id}/reply`, { method: 'POST', body: { runner_reply: text } });
              toast('纠纷回复已提交，管理员裁决时将参考你的举证', 'success', '回复成功');
              modal.close();
              await applyMutation(onMutation, undefined);
            } catch (error) {
              if (error.status === 401) return;
              errorEl.textContent = error.message || '提交失败';
              errorEl.hidden = false;
              notifyError(error, '回复失败');
              btn.dataset.busy = '0';
              btn.disabled = false;
              btn.classList.remove('is-busy');
              btn.textContent = '提交回复';
              if (error.status === 409) {
                await applyMutation(onMutation, undefined);
              }
            }
          },
        },
        icon('send', 15),
        '提交回复'
      ),
    ],
  });
  return modal;
}

/* ------------------------------------------------------------------ */
/* 下单成功弹窗                                                        */
/* ------------------------------------------------------------------ */

export function openOrderSuccessModal(detail, options = {}) {
  const modal = openModal({
    title: '下单成功',
    subtitle: detail.order_no || '',
    size: 'md',
    testid: 'order-success-modal',
    content: h(
      'div',
      { class: 'success-wrap' },
      h(
        'div',
        { class: 'settle-hero' },
        h('div', { class: 'settle-hero-icon settle-hero-icon--teal' }, icon('check-circle', 30)),
        h('div', {}, h('div', { class: 'settle-title', 'data-testid': 'created-order-no' }, detail.order_no), h('p', { class: 'settle-sub' }, '订单已发布并冻结托管金额，正在等待认证骑手顺路抢单。'))
      ),
      h(
        'div',
        { class: 'success-verify-card' },
        h('div', { class: 'svc-label' }, icon('key', 14), '签收核验码（仅发单人可见）'),
        h('div', { class: 'svc-code mono', 'data-testid': 'created-verify-code' }, detail.verify_code || '****'),
        h('div', { class: 'svc-hint' }, '送达后请将 4 位核验码告知骑手完成签收；请勿提前泄露。发单人也可在订单详情中查看此码。')
      ),
      h(
        'div',
        { class: 'info-grid' },
        infoItem('订单号', detail.order_no || '—'),
        infoItem('托管金额', h('strong', { class: 'money-strong', 'data-testid': 'created-total-fee' }, fmtMoney(detail.total_fee))),
        infoItem('送达截止', fmtDateTime(detail.deadline_at)),
        infoItem('订单状态', statusBadge(detail.status)),
        infoItem('取件驿站', detail.pickup_loc_name || '—'),
        infoItem('送达地点', detail.drop_loc_name || '—'),
        infoItem('取件码（脱敏）', h('span', { class: 'mono' }, detail.pickup_code_masked || '****')),
        infoItem('包裹规格', sizeLabel(detail.package_size))
      )
    ),
    footer: [
      h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '继续发单'),
      h(
        'button',
        {
          type: 'button',
          class: 'btn btn-primary',
          'data-testid': 'success-view-detail',
          onclick: () => {
            modal.close();
            openOrderDetail(detail.id);
          },
        },
        icon('list', 15),
        '查看订单详情'
      ),
    ],
  });
  return modal;
}

/* ------------------------------------------------------------------ */
/* 直接动作：取消 / 弃单 / 送达 / 延时 / 模拟超时                          */
/* ------------------------------------------------------------------ */

async function handleCancel(order, onMutation) {
  await confirmDialog({
    title: '取消订单',
    message: `取消后订单将关闭并全额退还托管金额 ${fmtMoney(order.total_fee)} 至你的余额，取件码同步销毁；此操作不可撤销。`,
    confirmText: '确认取消订单',
    cancelText: '再想想',
    tone: 'danger',
    testid: 'cancel-confirm-modal',
    onConfirm: async () => {
      const updated = await api(`/api/orders/${order.id}/cancel`, { method: 'POST' });
      toast(`订单 ${order.order_no || `#${order.id}`} 已取消，托管金额 ${fmtMoney(order.total_fee)} 已退回余额`, 'success', '取消成功');
      await applyMutation(onMutation, updated);
    },
  });
}

async function handleAbandon(order, onMutation) {
  await confirmDialog({
    title: '确认弃单？',
    message: `弃单后订单将释放回顺路大厅，你的信用分将被扣 5 分，且仅「已接单待取件」阶段允许弃单。此操作不可撤销。`,
    confirmText: '确认弃单（信用 -5）',
    cancelText: '继续履约',
    tone: 'danger',
    testid: 'abandon-confirm-modal',
    onConfirm: async () => {
      const updated = await api(`/api/orders/${order.id}/abandon`, { method: 'POST' });
      toast('已弃单，订单已释放回顺路大厅，信用分 -5', 'warning', '弃单成功');
      await applyMutation(onMutation, updated);
    },
  });
}

async function handleDeliver(btn, order, onMutation) {
  if (btn.dataset.busy === '1') return;
  btn.dataset.busy = '1';
  btn.disabled = true;
  btn.classList.add('is-busy');
  try {
    const updated = await api(`/api/orders/${order.id}/deliver`, { method: 'POST' });
    toast('已确认送达，订单进入「已送达待核验」，请提醒发单人核验签收', 'success', '送达成功');
    await applyMutation(onMutation, updated);
  } catch (error) {
    notifyError(error, '送达失败');
    if (error.status === 409 || error.status === 403) await applyMutation(onMutation, undefined);
  } finally {
    btn.dataset.busy = '0';
    btn.disabled = false;
    btn.classList.remove('is-busy');
  }
}

async function handleDelay(btn, order, onMutation) {
  if (btn.dataset.busy === '1') return;
  btn.dataset.busy = '1';
  btn.disabled = true;
  btn.classList.add('is-busy');
  try {
    const updated = await api(`/api/orders/${order.id}/delay`, { method: 'POST' });
    toast('延时申请成功：送达截止时间已顺延 20 分钟（每单仅可申请一次）', 'success', '申请延时成功');
    await applyMutation(onMutation, updated);
  } catch (error) {
    notifyError(error, '申请延时失败');
    if (error.status === 409 || error.status === 403) await applyMutation(onMutation, undefined);
  } finally {
    btn.dataset.busy = '0';
    btn.disabled = false;
    btn.classList.remove('is-busy');
  }
}

async function handleSimulateTimeout(btn, order, onMutation) {
  if (btn.dataset.busy === '1') return;
  btn.dataset.busy = '1';
  btn.disabled = true;
  btn.classList.add('is-busy');
  try {
    const data = await api(`/api/demo/orders/${order.id}/simulate-timeout`, { method: 'POST', auth: false });
    toast(`订单 #${data.order_id} 已模拟超时：状态仍保留「${statusLabel(data.status)}」，is_timeout = true，截止时间已拨回 ${fmtDateTime(data.deadline_at)}`, 'warning', '模拟超时成功');
    await applyMutation(onMutation, undefined);
  } catch (error) {
    notifyError(error, '模拟超时失败');
    if (error.status === 409 || error.status === 404) await applyMutation(onMutation, undefined);
  } finally {
    btn.dataset.busy = '0';
    btn.disabled = false;
    btn.classList.remove('is-busy');
  }
}

/* ------------------------------------------------------------------ */
/* 操作按钮构建（列表与详情共用）                                         */
/* ------------------------------------------------------------------ */

export function orderActionButtons(order, opts = {}) {
  const user = opts.user || state.user;
  if (!user || !order) return [];
  const source = opts.source || 'list';
  const idp = opts.prefix || (source === 'detail' ? 'detail-' : '');
  const onMutation = opts.onMutation;
  const status = order.status;
  const isCreator = order.creator_id === user.id;
  const isRunner = order.runner_id === user.id;
  const isAdminUser = user.role === 'admin';
  const disputeInfo = 'dispute' in opts ? opts.dispute : order.dispute || null;
  const reviewInfo = 'review' in opts ? opts.review : order.review || null;
  const buttons = [];

  const add = (testid, label, cls, iconName, handler) => {
    const btn = h(
      'button',
      {
        type: 'button',
        class: `btn btn-sm ${cls}`.trim(),
        id: `${idp}${testid}-${order.id}`,
        'data-testid': testid,
        'data-order-id': String(order.id),
      },
      iconName ? icon(iconName, 15) : null,
      label
    );
    btn.addEventListener('click', async (event) => {
      event.stopPropagation();
      try {
        await handler(btn);
      } catch (error) {
        if (!error || error.status !== 401) notifyError(error, '操作失败');
      }
    });
    buttons.push(btn);
    return btn;
  };

  const addDisabled = (testid, label, cls, iconName) => {
    const btn = h(
      'button',
      {
        type: 'button',
        class: `btn btn-sm ${cls}`.trim(),
        id: `${idp}${testid}-${order.id}`,
        'data-testid': testid,
        disabled: true,
        title: '每单仅可申请延时一次',
      },
      iconName ? icon(iconName, 15) : null,
      label
    );
    buttons.push(btn);
    return btn;
  };

  if (source !== 'detail') {
    add('view-order', '查看详情', 'btn-outline', 'list', () => openOrderDetail(order.id));
  }

  /* ---- 认证骑手（中标骑手）动作 ---- */
  if (isRunner) {
    if (PICKUP_VISIBLE_STATUSES.includes(status)) {
      add('open-pickup-code', '取件码', 'btn-soft', 'key', () => openPickupCodeModal(order.id));
    }
    if (status === 'ACCEPTED') {
      add('pickup-order', '确认取件', 'btn-primary', 'box', () => openPickupProofModal(order, { onMutation }));
      if (Number(order.delay_count) > 0) {
        addDisabled('delay-used', '已申请延时', 'btn-outline', 'clock');
      } else {
        add('delay-order', '申请延时 +20 分钟', 'btn-outline', 'clock', (btn) => handleDelay(btn, order, onMutation));
      }
      add('abandon-order', '弃单', 'btn-outline btn-danger-text', 'x', () => handleAbandon(order, onMutation));
    } else if (status === 'PICKED_UP') {
      add('deliver-order', '确认送达', 'btn-teal', 'truck', (btn) => handleDeliver(btn, order, onMutation));
      if (Number(order.delay_count) > 0) {
        addDisabled('delay-used', '已申请延时', 'btn-outline', 'clock');
      } else {
        add('delay-order', '申请延时 +20 分钟', 'btn-outline', 'clock', (btn) => handleDelay(btn, order, onMutation));
      }
    } else if (status === 'DELIVERED') {
      add('verify-order', '核验签收', 'btn-teal', 'check-circle', () => openVerifyModal(order, { onMutation }));
    } else if (status === 'DISPUTED') {
      if (disputeInfo && disputeInfo.status === 'OPEN') {
        add('reply-dispute', disputeInfo.runner_reply ? '更新纠纷回复' : '纠纷回复', 'btn-primary', 'send', () => openReplyDisputeModal(disputeInfo, order, { onMutation }));
      }
    }
  }

  /* ---- 发单人动作 ---- */
  if (isCreator) {
    if (status === 'PENDING') {
      add('cancel-order', '取消订单', 'btn-outline btn-danger-text', 'x', () => handleCancel(order, onMutation));
    }
    if (status === 'DELIVERED') {
      add('verify-order', '核验签收', 'btn-primary', 'check-circle', () => openVerifyModal(order, { onMutation }));
    }
    if (status === 'COMPLETED' && !reviewInfo) {
      add('review-order', '评价订单', 'btn-primary', 'star', () => openReviewModal(order, { onMutation }));
    }
    const canDispute = ELIGIBLE_DISPUTE_STATUSES.includes(status) && !disputeInfo;
    if (canDispute) {
      add('dispute-order', '发起纠纷', 'btn-outline btn-warn-text', 'alert-triangle', () => openDisputeModal(order, { onMutation }));
    }
  }

  /* ---- 管理员动作 ---- */
  if (isAdminUser) {
    if (status === 'DISPUTED' && disputeInfo && disputeInfo.status === 'OPEN') {
      add('resolve-dispute', '裁决纠纷', 'btn-primary', 'scale', () =>
        openDisputeResolveModal(disputeInfo, { onMutation, detail: source === 'detail' ? order : undefined })
      );
    }
  }

  /* ---- 演示控制：模拟超时（公开接口，仅对管理员或本单中标骑手展示） ---- */
  if ((isAdminUser || isRunner) && ACTIVE_RUNNER_STATUSES.includes(status)) {
    add('simulate-timeout', '演示·模拟超时', 'btn-demo', 'zap', (btn) => handleSimulateTimeout(btn, order, onMutation));
  }

  return buttons;
}

/* ------------------------------------------------------------------ */
/* 管理员：纠纷裁决弹窗                                                 */
/* ------------------------------------------------------------------ */

export async function openDisputeResolveModal(dispute, options = {}) {
  const { onMutation } = options;
  const modal = openModal({
    title: '裁决纠纷工单',
    subtitle: `工单 #${dispute.id} · ${dispute.order_no || ''}`,
    size: 'lg',
    testid: 'dispute-resolve-modal',
    content: h('div', { class: 'modal-loading' }, viewLoading('正在加载订单快照与结算参数…')),
    footer: null,
  });
  if (!modal) return null;

  let runnerCredit = options.runnerCredit;
  let insurancePool = options.insurancePool != null ? options.insurancePool : null;
  let seq = 0;

  async function load() {
    const current = ++seq;
    modal.setContent(h('div', { class: 'modal-loading' }, viewLoading('正在加载订单快照与结算参数…')));
    try {
      const detailPromise = options.detail ? Promise.resolve(options.detail) : api(`/api/orders/${dispute.order_id}`);
      const overviewPromise =
        runnerCredit === undefined || runnerCredit === null || insurancePool === null
          ? api('/api/dashboard/overview').catch(() => null)
          : Promise.resolve(null);
      const [detail, overview] = await Promise.all([detailPromise, overviewPromise]);
      if (!modal.isOpen() || current !== seq) return;
      if (overview) {
        const row = (overview.rider_top || []).find((r) => r.user_id === dispute.runner_id);
        if (runnerCredit === undefined || runnerCredit === null) {
          runnerCredit = row ? row.credit_score : null;
        }
        if (insurancePool === null && overview.kpis) {
          insurancePool = overview.kpis.insurance_pool_balance;
        }
      }
      renderResolveForm(detail);
    } catch (error) {
      if (!modal.isOpen() || current !== seq || error.status === 401) return;
      modal.setContent(errorPanel(error.message || '加载裁决上下文失败', () => load(), '无法加载裁决上下文'));
    }
  }

  function renderResolveForm(detail) {
    const T = round2(Number(dispute.total_fee != null ? dispute.total_fee : detail.total_fee) || 0);
    const snapshot = detail.pricing_snapshot || {};
    const platformRate = Number(snapshot.platform_rate != null ? snapshot.platform_rate : 0.05);
    const highRate = Number(snapshot.high_credit_platform_rate != null ? snapshot.high_credit_platform_rate : 0.02);
    const insuranceRate = Number(snapshot.insurance_rate != null ? snapshot.insurance_rate : 0.02);
    const runnerHigh = runnerCredit !== null && runnerCredit !== undefined && Number(runnerCredit) >= 90;
    const rate = runnerHigh ? highRate : platformRate;
    const rateKnown = runnerCredit !== null && runnerCredit !== undefined;
    const rateNote = !rateKnown
      ? '骑手信用档位未知，资金预览按普通骑手费率预估（实际以结算时骑手信用档位为准）'
      : runnerHigh
        ? `骑手当前信用 ${runnerCredit} 分（优质骑手），按 ${(rate * 100).toFixed(2).replace(/\.?0+$/, '')}% 抽成预估`
        : `骑手当前信用 ${runnerCredit} 分（非优质档），按 ${(rate * 100).toFixed(2).replace(/\.?0+$/, '')}% 抽成预估`;
    const pct = (v) => `${(Number(v) * 100).toFixed(2).replace(/\.?0+$/, '')}%`;

    const radioName = `dispute-decision-${dispute.id}`;
    const decisionDefs = [
      { value: 'FULL_REFUND', title: '全额退款/赔付', desc: `P ≥ T，骑手信用 -20`, testid: 'decision-FULL_REFUND' },
      { value: 'PARTIAL_PAYOUT', title: '部分赔付', desc: `0 < P < T，骑手信用 -10`, testid: 'decision-PARTIAL_PAYOUT' },
      { value: 'REJECT_CLAIM', title: '驳回诉求', desc: `按 T 全额结算，可扣发单人 -10`, testid: 'decision-REJECT_CLAIM' },
    ];
    let defaultChecked = true;
    const decisionRadios = decisionDefs.map((def) => {
      const input = h('input', {
        type: 'radio',
        name: radioName,
        value: def.value,
        id: `decision-${def.value}-${dispute.id}`,
        'data-testid': def.testid,
        checked: defaultChecked,
      });
      if (defaultChecked) defaultChecked = false;
      return { ...def, input };
    });
    const decisionCards = decisionRadios.map((def) =>
      h(
        'label',
        { class: `decision-card decision-card--${def.value}`, for: def.input.id },
        def.input,
        h('span', { class: 'dc-title' }, def.title),
        h('span', { class: 'dc-desc' }, def.desc)
      )
    );

    const payoutInput = h('input', {
      type: 'number',
      class: 'input',
      id: 'payout-amount',
      'data-testid': 'payout-amount',
      min: '0',
      step: '0.01',
      inputmode: 'decimal',
      placeholder: `留空默认全额（T = ${fmtMoney(T)}）`,
    });
    const payoutHint = h('p', { class: 'hint', id: 'payout-hint' });
    const penalizeCheckbox = h('input', { type: 'checkbox', id: 'penalize-claimant', 'data-testid': 'penalize-claimant', disabled: true });
    const previewBox = h('div', { class: 'resolve-preview', id: 'resolve-preview', 'data-testid': 'resolve-preview' });
    const formError = h('div', { class: 'field-error', hidden: true });

    function getDecision() {
      const checked = decisionRadios.find((def) => def.input.checked);
      return checked ? checked.value : 'FULL_REFUND';
    }

    function computePreview() {
      const decision = getDecision();
      const raw = payoutInput.value.trim();
      if (decision === 'FULL_REFUND') {
        let P = raw === '' ? T : round2(Number(raw));
        if (!Number.isFinite(P)) return { valid: false, message: '请输入有效的赔付金额数字' };
        if (P < T) return { valid: false, message: `全额退款/赔付要求 P ≥ T（当前订单总额 T = ${fmtMoney(T)}）` };
        const extra = round2(Math.max(0, P - T));
        const poolShort = insurancePool != null && extra > Number(insurancePool) + 1e-9;
        return {
          valid: true,
          decision,
          payout: raw === '' ? null : P,
          funds: [
            { label: '发单人获赔总额 P', value: fmtMoney(P), tone: 'plus' },
            { label: '其中：托管退款', value: fmtMoney(T) },
            { label: '其中：保障金追加赔付', value: fmtMoney(extra), tone: extra > 0 ? 'warn' : '' },
            { label: '骑手到账 / 平台抽成 / 保障金入账', value: fmtMoney(0) },
          ],
          credits: [{ label: '骑手信用', value: '-20（主要责任）', tone: 'minus' }],
          orderText: '订单 → 退款结案（RESOLVED_REFUND），取件码明文销毁',
          notes: [rateNote],
          warning: poolShort
            ? `保障金池当前余额 ${fmtMoney(insurancePool)}，不足以支付追加赔付 ${fmtMoney(extra)}，后端将返回 INSUFFICIENT_INSURANCE_POOL。`
            : extra > 0
              ? `超出托管总额的 ${fmtMoney(extra)} 将从保障金池支出${insurancePool != null ? `（当前保障金池 ${fmtMoney(insurancePool)}）` : ''}。`
              : '',
        };
      }
      if (decision === 'PARTIAL_PAYOUT') {
        if (raw === '') return { valid: false, message: `部分赔付必填 P，且须满足 0 < P < T（T = ${fmtMoney(T)}）` };
        const P = round2(Number(raw));
        if (!Number.isFinite(P) || !(P > 0 && P < T)) return { valid: false, message: `部分赔付须满足 0 < P < T（当前 T = ${fmtMoney(T)}）` };
        const R = round2(T - P);
        const pf = round2(R * rate);
        const ins = round2(R * insuranceRate);
        const income = round2(R - pf - ins);
        return {
          valid: true,
          decision,
          payout: P,
          funds: [
            { label: '发单人获赔总额 P', value: fmtMoney(P), tone: 'plus' },
            { label: '托管余款 R = T − P', value: fmtMoney(R) },
            { label: '骑手到账 runner_income', value: fmtMoney(income), tone: 'plus' },
            { label: '平台抽成 platform_fee', value: fmtMoney(pf) },
            { label: '保障金入账 insurance_fee', value: fmtMoney(ins) },
          ],
          credits: [{ label: '骑手信用', value: '-10（部分责任）', tone: 'minus' }],
          orderText: '订单 → 退款结案（RESOLVED_REFUND），取件码明文销毁',
          notes: [`余款按 ${pct(rate)} 抽成、${pct(insuranceRate)} 保障金率分账；${rateNote}`],
          warning: '',
        };
      }
      // REJECT_CLAIM
      const pf = round2(T * rate);
      const ins = round2(T * insuranceRate);
      const income = round2(T - pf - ins);
      const penalize = !!penalizeCheckbox.checked;
      return {
        valid: true,
        decision,
        payout: 0,
        funds: [
          { label: '发单人获赔', value: fmtMoney(0) },
          { label: '骑手到账 runner_income', value: fmtMoney(income), tone: 'plus' },
          { label: '平台抽成 platform_fee', value: fmtMoney(pf) },
          { label: '保障金入账 insurance_fee', value: fmtMoney(ins) },
        ],
        credits: [{ label: '骑手信用', value: '不变' }].concat(penalize ? [{ label: '发单人信用', value: '-10（恶意客诉）', tone: 'minus' }] : []),
        orderText: '订单 → 放款结案（RESOLVED_RELEASE），取件码明文销毁',
        notes: [`按订单总额 T 全额正常结算；${rateNote}`],
        warning: '',
      };
    }

    function updatePreview() {
      const preview = computePreview();
      const head = h(
        'div',
        { class: 'preview-head' },
        h('div', { class: 'preview-title' }, icon('trending-up', 16), '三账资金 / 信用预览'),
        h('span', { class: 'preview-badge' }, decisionLabel(getDecision()))
      );
      if (!preview.valid) {
        previewBox.replaceChildren(head, h('div', { class: 'preview-error' }, icon('alert-circle', 16), preview.message));
        return;
      }
      const fundRows = preview.funds.map((row) =>
        h('div', { class: 'preview-row' }, h('span', { class: 'preview-label' }, row.label), h('span', { class: `preview-value ${row.tone ? `preview-value--${row.tone}` : ''}`.trim() }, row.value))
      );
      const creditRows = preview.credits.map((row) =>
        h('div', { class: 'preview-row' }, h('span', { class: 'preview-label' }, row.label), h('span', { class: `preview-value ${row.tone ? `preview-value--${row.tone}` : ''}`.trim() }, row.value))
      );
      const previewNodes = [
        head,
        h('div', { class: 'preview-cols' }, h('div', { class: 'preview-col' }, h('div', { class: 'preview-col-title' }, '资金流向'), fundRows), h('div', { class: 'preview-col preview-col--credit' }, h('div', { class: 'preview-col-title' }, '信用与订单'), creditRows, h('div', { class: 'preview-order' }, preview.orderText))),
        ...preview.notes.map((note) => h('div', { class: 'preview-note' }, note)),
      ];
      if (preview.warning) {
        previewNodes.push(h('div', { class: 'preview-warning' }, icon('alert-triangle', 15), preview.warning));
      }
      previewBox.replaceChildren(...previewNodes);
    }

    function syncDecisionUI() {
      const decision = getDecision();
      payoutInput.value = '';
      if (decision === 'REJECT_CLAIM') {
        payoutInput.value = '0';
        payoutInput.disabled = true;
        payoutInput.placeholder = '驳回诉求固定为 0';
        payoutHint.textContent = '驳回诉求：发单人获赔 0（payout_amount = 0 或缺省），按 T 全额正常结算给骑手与平台；可勾选认定发布人恶意客诉，扣发单人信用 10 分。';
      } else if (decision === 'PARTIAL_PAYOUT') {
        payoutInput.disabled = false;
        payoutInput.placeholder = `0 < P < ${fmtMoney(T)}`;
        payoutHint.textContent = `P 为发单人最终获赔总额，必填且必须满足 0 < P < T（T = ${fmtMoney(T)}）；托管余款 R = T − P 按核验口径分账。`;
      } else {
        payoutInput.disabled = false;
        payoutInput.placeholder = `留空默认全额（T = ${fmtMoney(T)}）`;
        payoutHint.textContent = `P 为发单人最终获赔总额（含保障金追加赔付），缺省等于 T；若 P > T，超出部分由保障金池追加赔付；P 不得低于 T。`;
      }
      if (decision !== 'REJECT_CLAIM') penalizeCheckbox.checked = false;
      penalizeCheckbox.disabled = decision !== 'REJECT_CLAIM';
      formError.hidden = true;
      updatePreview();
    }

    decisionRadios.forEach((def) => def.input.addEventListener('change', syncDecisionUI));
    payoutInput.addEventListener('input', () => {
      formError.hidden = true;
      updatePreview();
    });
    penalizeCheckbox.addEventListener('change', updatePreview);

    const summary = h(
      'div',
      { class: 'resolve-summary' },
      h(
        'div',
        { class: 'resolve-parties' },
        h(
          'div',
          { class: 'resolve-party' },
          h('div', { class: 'party-label' }, '发单人（索赔方）'),
          h('div', { class: 'party-name' }, dispute.claimant_name || '—'),
          h('div', { class: 'party-sub' }, `信用 ${dispute.claimant_credit_score != null ? dispute.claimant_credit_score : '—'} 分${dispute.low_credit_claimant ? ' · 低信用发起方' : ''}`)
        ),
        h(
          'div',
          { class: 'resolve-party' },
          h('div', { class: 'party-label' }, '中标骑手（被索赔方）'),
          h('div', { class: 'party-name' }, dispute.runner_name || '—'),
          h('div', { class: 'party-sub' }, rateNote)
        ),
        h(
          'div',
          { class: 'resolve-party resolve-party--amount' },
          h('div', { class: 'party-label' }, '订单金额 T'),
          h('div', { class: 'party-amount' }, fmtMoney(T)),
          h('div', { class: 'party-sub' }, `${dispute.order_no || ''} · ${reasonTypeLabel(dispute.reason_type)}`)
        )
      ),
      h(
        'div',
        { class: 'resolve-statements' },
        h('div', { class: 'statement' }, h('div', { class: 'statement-label' }, '发单人陈述与举证'), h('p', { class: 'statement-text' }, dispute.evidence_text || '—')),
        h('div', { class: 'statement statement--reply' }, h('div', { class: 'statement-label' }, '骑手抗辩与举证'), h('p', { class: 'statement-text' }, dispute.runner_reply || '骑手尚未回复'))
      )
    );

    const submitBtn = h('button', { type: 'button', class: 'btn btn-primary', id: 'resolve-submit', 'data-testid': 'submit-resolve' }, icon('scale', 16), '提交裁决');
    const cancelBtn = h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal.close() }, '取消');

    const form = h(
      'form',
      {
        class: 'form-stack resolve-form',
        id: 'dispute-resolve-form',
        novalidate: true,
        onsubmit: (event) => event.preventDefault(),
      },
      summary,
      h(
        'div',
        { class: 'field' },
        h('label', { class: 'field-label' }, '裁决决定 ', h('span', { class: 'req' }, '*')),
        h('div', { class: 'decision-cards' }, decisionCards)
      ),
      h(
        'div',
        { class: 'field' },
        h('label', { class: 'field-label', for: 'payout-amount' }, '发单人最终获赔总额 P（元）', h('span', { class: 'req', id: 'payout-required-mark' }, '*')),
        h('div', { class: 'input-affix' }, h('span', { class: 'affix' }, '¥'), payoutInput),
        payoutHint,
        formError
      ),
      h('label', { class: 'check-line', for: 'penalize-claimant' }, penalizeCheckbox, h('span', {}, '认定发单人恶意客诉，扣减发单人信用 10 分（仅在「驳回诉求」时可用）')),
      previewBox
    );

    modal.setHeader('裁决纠纷工单', `工单 #${dispute.id} · ${dispute.order_no || ''}`);
    modal.setContent(form);
    modal.setFooter(cancelBtn, submitBtn);

    const submit = async () => {
      const preview = computePreview();
      if (!preview.valid) {
        formError.textContent = preview.message;
        formError.hidden = false;
        return;
      }
      if (submitBtn.dataset.busy === '1') return;
      submitBtn.dataset.busy = '1';
      submitBtn.disabled = true;
      cancelBtn.disabled = true;
      submitBtn.classList.add('is-busy');
      submitBtn.textContent = '裁决中…';
      try {
        const decision = preview.decision;
        const body = { decision, penalize_claimant: decision === 'REJECT_CLAIM' ? !!penalizeCheckbox.checked : false };
        if (decision === 'PARTIAL_PAYOUT') body.payout_amount = preview.payout;
        else if (decision === 'REJECT_CLAIM') body.payout_amount = 0;
        else if (preview.payout !== null) body.payout_amount = preview.payout;
        const result = await api(`/api/admin/disputes/${dispute.id}/resolve`, { method: 'POST', body });
        if (!modal.isOpen()) return;
        renderResolveResult(result, detail);
        await applyMutation(onMutation, undefined);
      } catch (error) {
        if (error.status === 401) return;
        notifyError(error, '裁决失败');
        formError.textContent = error.message || '裁决失败';
        formError.hidden = false;
        submitBtn.dataset.busy = '0';
        submitBtn.disabled = false;
        cancelBtn.disabled = false;
        submitBtn.classList.remove('is-busy');
        submitBtn.textContent = '提交裁决';
        if (error.status === 409) await applyMutation(onMutation, undefined);
      }
    };
    submitBtn.addEventListener('click', submit);

    syncDecisionUI();
  }

  function renderResolveResult(result, fallbackDetail) {
    const settlement = (result && result.settlement) || {};
    const order = (result && result.order) || fallbackDetail || {};
    const creditChanges = Array.isArray(result && result.credit_changes) ? result.credit_changes : [];
    modal.setHeader('裁决完成', `工单 #${dispute.id} · ${order.order_no || dispute.order_no || ''}`);
    const body = [
      h(
        'div',
        { class: 'settle-hero' },
        h('div', { class: 'settle-hero-icon settle-hero-icon--teal' }, icon('check-circle', 30)),
        h(
          'div',
          {},
          h('div', { class: 'settle-title' }, `裁决完成：${decisionLabel(settlement.decision || (result && result.dispute && result.dispute.decision))}`),
          h('p', { class: 'settle-sub' }, '资金分账、信用变动与取件码销毁已在同一事务内完成；纠纷已结案，不可重复裁决。')
        )
      ),
      h(
        'div',
        { class: 'settle-grid', 'data-testid': 'settlement-result' },
        infoItem('发单人获赔总额 payout_amount', h('strong', { class: 'money-strong' }, fmtMoney(settlement.payout_amount))),
        infoItem('保障金追加赔付 extra_from_insurance', fmtMoney(settlement.extra_from_insurance)),
        infoItem('平台抽成 platform_fee', fmtMoney(settlement.platform_fee)),
        infoItem('保障金入账 insurance_fee', fmtMoney(settlement.insurance_fee)),
        infoItem('骑手净收益 runner_income', fmtMoney(settlement.runner_income)),
        infoItem('订单状态', statusBadge(order.status || (result && result.dispute && result.dispute.order_status) || 'RESOLVED_REFUND'))
      ),
      h(
        'div',
        { class: 'credit-changes', 'data-testid': 'credit-changes' },
        h('div', { class: 'credit-changes-title' }, icon('award', 16), '信用分变动 credit_changes'),
        creditChanges.length
          ? h(
              'ul',
              { class: 'credit-change-list' },
              creditChanges.map((item) =>
                h(
                  'li',
                  { class: 'credit-change-item' },
                  h('span', { class: 'cc-name' }, item.user_name || `用户 #${item.user_id}`),
                  deltaBadge(item.delta),
                  h('span', { class: 'cc-score' }, `→ ${item.score_after} 分`),
                  h('span', { class: 'cc-reason' }, item.reason || '')
                )
              )
            )
          : h('div', { class: 'muted' }, '本次裁决无信用分变动')
      ),
      h(
        'div',
        { class: 'alert alert--info alert--compact' },
        icon('info', 16),
        h('div', {}, '纠纷状态已置为 RESOLVED，裁决人记录为当前管理员；如需再次裁决，后端将返回 409 DISPUTE_ALREADY_RESOLVED。')
      ),
    ];
    modal.setContent(body);
    modal.setFooter(h('button', { type: 'button', class: 'btn btn-primary', 'data-testid': 'resolve-done', onclick: () => modal.close() }, '完成'));
  }

  await load();
  return modal;
}
