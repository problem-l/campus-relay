/**
 * 发单页（shot_03）：表单 + 实时透明计价拆解。
 * 字段 id/data-testid：pickup-loc、drop-loc、package-size、is-peak、urgent-tip、
 * pickup-code、order-note、deadline-minutes、quote-total、submit-order。
 */

import { api } from '../api.js';
import { state, runtime, isAdmin } from '../state.js';
import {
  h,
  icon,
  toast,
  notifyError,
  errorPanel,
  emptyState,
  fmtMoney,
  minutesFromNowText,
  sizeLabel,
  zoneLabel,
} from '../ui.js';
import { openOrderSuccessModal } from '../order-actions.js';
import { pageHead, card, field, btn, setBtnBusy, round2 } from './common.js';

const SIZE_KEYS = ['SMALL', 'MEDIUM', 'LARGE', 'HEAVY'];
const DEADLINE_OPTIONS = [30, 45, 60, 90];
const TIP_PRESETS = [0, 1, 2, 3, 5];

function ratePct(rate) {
  return `${(Number(rate) * 100).toFixed(2).replace(/\.?0+$/, '')}%`;
}

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M2 · 需求发布与智能自动计价', title: '发布跑腿订单', iconName: 'plus' }),
      errorPanel('请先登录后再发布订单。', () => runtime.openAuth('login'), '需要登录')
    );
    return;
  }
  if (isAdmin(user)) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M2 · 需求发布与智能自动计价', title: '发布跑腿订单', iconName: 'plus' }),
      emptyState({
        iconName: 'lock',
        title: '平台管理员账号不可发布订单',
        text: '管理员账号仅用于骑手资质审核、纠纷仲裁、计价规则配置与看板；请切换到普通用户或认证骑手演示身份后发单。',
        action: btn('切换为发单同学（stu_zhang）', {
          iconName: 'refresh',
          variant: 'teal',
          onClick: () => {
            runtime.demoSwitch('stu_zhang');
          },
        }),
      })
    );
    return;
  }

  const locations = state.locations || [];
  const stations = locations.filter((loc) => loc.category === 'station');
  const drops = locations.filter((loc) => loc.category === 'dorm' || loc.category === 'teaching');
  if (!stations.length || !drops.length) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M2 · 需求发布与智能自动计价', title: '发布跑腿订单', iconName: 'plus' }),
      errorPanel(
        '校园点位数据尚未加载成功，请检查服务后重试。',
        async () => {
          if (typeof runtime.reloadRefData === 'function') await runtime.reloadRefData();
          runtime.refreshView();
        },
        '点位数据加载失败'
      )
    );
    return;
  }

  const rules = state.rules || {};
  const sizeFees = rules.size_fees || { SMALL: 0, MEDIUM: 1, LARGE: 2.5, HEAVY: 4 };
  const peakFee = Number(rules.peak_fee != null ? rules.peak_fee : 1);

  /* ---------------- 默认值 ---------------- */
  const prefPickup = stations.find((loc) => loc.id === user.preferred_pickup_id);
  const prefDrop = drops.find((loc) => loc.id === user.preferred_drop_id);
  const pickupDefault = prefPickup ? prefPickup.id : stations[0].id;
  let dropDefault = prefDrop ? prefDrop.id : drops[0].id;
  if (dropDefault === pickupDefault) {
    const alt = drops.find((loc) => loc.id !== pickupDefault);
    dropDefault = alt ? alt.id : drops[0].id;
  }

  /* ---------------- 表单控件 ---------------- */
  const pickupSel = h(
    'select',
    { class: 'select', id: 'pickup-loc', 'data-testid': 'pickup-loc', value: String(pickupDefault) },
    stations.map((loc) => h('option', { value: String(loc.id) }, `${loc.name} · ${zoneLabel(loc.zone)}`))
  );

  const dropOptions = [];
  const dormDrops = drops.filter((loc) => loc.category === 'dorm');
  const teachingDrops = drops.filter((loc) => loc.category === 'teaching');
  const otherDrops = drops.filter((loc) => loc.category !== 'dorm' && loc.category !== 'teaching');
  const dropOption = (loc) => h('option', { value: String(loc.id) }, `${loc.name} · ${zoneLabel(loc.zone)}`);
  if (dormDrops.length) dropOptions.push(h('optgroup', { label: '宿舍楼栋' }, dormDrops.map(dropOption)));
  if (teachingDrops.length) dropOptions.push(h('optgroup', { label: '教学楼' }, teachingDrops.map(dropOption)));
  if (otherDrops.length) dropOptions.push(...otherDrops.map(dropOption));
  const dropSel = h('select', { class: 'select', id: 'drop-loc', 'data-testid': 'drop-loc', value: String(dropDefault) }, dropOptions);

  const sizeSel = h(
    'select',
    { class: 'select', id: 'package-size', 'data-testid': 'package-size', value: 'MEDIUM' },
    SIZE_KEYS.map((key) => {
      const fee = Number(sizeFees[key] != null ? sizeFees[key] : 0);
      return h('option', { value: key }, `${sizeLabel(key)} · 规格费 ${fmtMoney(fee)}`);
    })
  );

  const peakCb = h('input', { type: 'checkbox', id: 'is-peak', 'data-testid': 'is-peak' });
  const peakControl = h(
    'label',
    { class: 'check-card', for: 'is-peak' },
    peakCb,
    h(
      'span',
      { class: 'check-card-main' },
      h('span', { class: 'check-card-title' }, `高峰 / 天气溢价（+${fmtMoney(peakFee)}）`),
      h('span', { class: 'check-card-text' }, '高峰时段或恶劣天气可选，费用计入托管总额。')
    )
  );

  const urgentInput = h('input', {
    type: 'number',
    class: 'input',
    id: 'urgent-tip',
    'data-testid': 'urgent-tip',
    min: '0',
    step: '0.5',
    inputmode: 'decimal',
    placeholder: '0.00',
    autocomplete: 'off',
  });
  const quickChips = TIP_PRESETS.map((tipValue) =>
    h(
      'button',
      {
        type: 'button',
        class: 'quick-chip',
        'data-value': String(tipValue),
        'data-testid': `urgent-tip-preset-${tipValue}`,
        onclick: () => {
          urgentInput.value = tipValue === 0 ? '0' : String(tipValue);
          syncUrgentChips();
          refreshQuote();
        },
      },
      tipValue === 0 ? '不加急' : `+¥${tipValue}`
    )
  );

  const pickupCode = h('input', {
    type: 'text',
    class: 'input',
    id: 'pickup-code',
    'data-testid': 'pickup-code',
    placeholder: '如 3-102-89',
    maxlength: 64,
    autocomplete: 'off',
    spellcheck: 'false',
  });

  const noteInput = h('textarea', {
    class: 'textarea',
    id: 'order-note',
    'data-testid': 'order-note',
    rows: 2,
    maxlength: 200,
    placeholder: '选填：包裹大小、包装特征、送达注意事项等',
  });

  const deadlineSel = h(
    'select',
    { class: 'select', id: 'deadline-minutes', 'data-testid': 'deadline-minutes', value: '60' },
    DEADLINE_OPTIONS.map((minutes) => h('option', { value: String(minutes) }, `${minutes} 分钟`))
  );
  const deadlineHint = h('p', { class: 'hint', 'data-testid': 'deadline-hint' }, '');

  const formError = h('div', { class: 'field-error', hidden: true, 'data-testid': 'create-order-error', role: 'alert' });

  /* ---------------- 计价面板 ---------------- */
  const quoteBreakdown = h('div', { class: 'quote-breakdown', id: 'quote-breakdown', 'data-testid': 'quote-breakdown' });
  const quoteTotalValue = h('span', { class: 'quote-total-value', id: 'quote-total', 'data-testid': 'quote-total' }, '¥—');
  const quoteNotes = h('div', { class: 'quote-notes', id: 'quote-notes' });
  let quoteSeq = 0;
  let quoteTimer = 0;
  let currentQuote = null;
  let submitting = false;

  function syncUrgentChips() {
    const raw = urgentInput.value.trim();
    const value = raw === '' ? 0 : Number(raw);
    for (const chip of quickChips) {
      chip.classList.toggle('is-active', Number(chip.dataset.value) === value);
    }
  }

  function updateDeadlineHint() {
    const minutes = Number(deadlineSel.value) || 60;
    deadlineHint.textContent = `预计送达截止 ${minutesFromNowText(minutes)}（现在起 ${minutes} 分钟内送达）`;
  }

  function setQuoteLoading() {
    quoteBreakdown.replaceChildren(
      h('div', { class: 'quote-loading' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), '正在试算…')
    );
    quoteTotalValue.textContent = '¥—';
    quoteNotes.replaceChildren();
  }

  function setQuoteProblem(message) {
    quoteBreakdown.replaceChildren(
      h('div', { class: 'quote-problem' }, icon('alert-triangle', 16), h('span', {}, message))
    );
    quoteTotalValue.textContent = '¥—';
    quoteNotes.replaceChildren();
  }

  function renderQuote(quote) {
    const fallback = [
      { key: 'base_fee', label: '起步价', amount: quote.base_fee },
      { key: 'cross_zone_fee', label: '跨区距离费', amount: quote.cross_zone_fee },
      { key: 'size_fee', label: '规格阶梯费', amount: quote.size_fee },
      { key: 'peak_fee', label: '高峰/天气溢价', amount: quote.peak_fee },
      { key: 'urgent_tip', label: '加急赏金', amount: quote.urgent_tip },
    ];
    const breakdown = Array.isArray(quote.breakdown) && quote.breakdown.length ? quote.breakdown : fallback;
    const rows = breakdown.map((item) =>
      h(
        'div',
        { class: 'quote-line', 'data-key': item.key },
        h('span', { class: 'quote-label' }, String(item.label || item.key)),
        h('strong', { class: 'quote-amount' }, fmtMoney(item.amount))
      )
    );
    quoteBreakdown.replaceChildren(...rows);

    const total = Number(quote.total_fee) || 0;
    quoteTotalValue.textContent = fmtMoney(total);

    const snap = quote.pricing_snapshot || {};
    const platformRate = Number(snap.platform_rate != null ? snap.platform_rate : 0.05);
    const highRate = Number(snap.high_credit_platform_rate != null ? snap.high_credit_platform_rate : 0.02);
    const insuranceRate = Number(snap.insurance_rate != null ? snap.insurance_rate : 0.02);
    const runnerEstimate = round2(total - round2(total * platformRate) - round2(total * insuranceRate));
    const crossZone = Number(quote.cross_zone_fee) > 0;
    const zoneText =
      quote.pickup_zone && quote.drop_zone
        ? `${zoneLabel(quote.pickup_zone)} → ${zoneLabel(quote.drop_zone)} · ${crossZone ? '跨区，已计跨区距离费' : '同区，无跨区费'}`
        : '';

    const notes = [];
    if (zoneText) notes.push(h('span', { class: 'quote-note' }, icon('map-pin', 13), zoneText));
    notes.push(
      h(
        'span',
        { class: 'quote-note' },
        icon('wallet', 13),
        `普通档骑手预计到手 ${fmtMoney(runnerEstimate)}（抽成 ${ratePct(platformRate)} + 保障金 ${ratePct(insuranceRate)}；优质骑手抽成 ${ratePct(highRate)}）`
      )
    );
    quoteNotes.replaceChildren(...notes);
  }

  async function refreshQuote() {
    const seq = ++quoteSeq;
    const pickupId = Number(pickupSel.value);
    const dropId = Number(dropSel.value);
    const packageSize = sizeSel.value;
    const isPeak = peakCb.checked;
    const rawTip = urgentInput.value.trim();
    const urgentTip = rawTip === '' ? 0 : Number(rawTip);

    let problem = '';
    if (!pickupId || !dropId) problem = '请选择取件驿站与送达地点';
    else if (pickupId === dropId) problem = '取件驿站与送达地点不能相同';
    else if (rawTip !== '' && !/^\d+(\.\d{1,2})?$/.test(rawTip)) problem = '加急赏金必须为不小于 0 的数字，且最多保留两位小数';
    else if (!Number.isFinite(urgentTip) || urgentTip < 0) problem = '加急赏金不能为负数';
    if (problem) {
      currentQuote = null;
      setQuoteProblem(problem);
      return;
    }

    setQuoteLoading();
    try {
      const quote = await api('/api/pricing/quote', {
        method: 'POST',
        body: {
          pickup_loc_id: pickupId,
          drop_loc_id: dropId,
          package_size: packageSize,
          is_peak: isPeak,
          urgent_tip: urgentTip,
        },
      });
      if (seq !== quoteSeq || !container.isConnected) return;
      currentQuote = quote;
      renderQuote(quote);
    } catch (error) {
      if (seq !== quoteSeq || !container.isConnected || error.status === 401) return;
      currentQuote = null;
      setQuoteProblem(error.message || '计价试算失败，请稍后重试');
    }
  }

  function scheduleQuote() {
    window.clearTimeout(quoteTimer);
    quoteTimer = window.setTimeout(() => refreshQuote(), 180);
  }

  pickupSel.addEventListener('change', () => refreshQuote());
  dropSel.addEventListener('change', () => refreshQuote());
  sizeSel.addEventListener('change', () => refreshQuote());
  peakCb.addEventListener('change', () => refreshQuote());
  urgentInput.addEventListener('input', () => {
    syncUrgentChips();
    scheduleQuote();
  });
  deadlineSel.addEventListener('change', updateDeadlineHint);

  /* ---------------- 提交 ---------------- */
  const submitBtn = btn('发布订单并冻结托管', { iconName: 'send', variant: 'primary', size: 'lg', type: 'submit', testid: 'submit-order' });

  function showFormError(message) {
    formError.textContent = message;
    formError.hidden = false;
    if (typeof formError.scrollIntoView === 'function') formError.scrollIntoView({ block: 'nearest' });
  }

  async function submitOrder() {
    if (submitting) return;
    const pickupId = Number(pickupSel.value);
    const dropId = Number(dropSel.value);
    const code = pickupCode.value.trim();
    const rawTip = urgentInput.value.trim();
    const urgentTip = rawTip === '' ? 0 : Number(rawTip);
    formError.hidden = true;

    let message = '';
    if (!pickupId || !dropId) message = '请选择取件驿站与送达地点';
    else if (pickupId === dropId) message = '取件驿站与送达地点不能相同';
    else if (!code) message = '请填写取件码（1～64 个字符）';
    else if (rawTip !== '' && !/^\d+(\.\d{1,2})?$/.test(rawTip)) message = '加急赏金必须为不小于 0 的数字，且最多保留两位小数';
    else if (!Number.isFinite(urgentTip) || urgentTip < 0) message = '加急赏金不能为负数';
    if (message) {
      showFormError(message);
      if (!code) pickupCode.focus();
      return;
    }

    submitting = true;
    setBtnBusy(submitBtn, true, '发布中…');
    let detail = null;
    try {
      detail = await api('/api/orders', {
        method: 'POST',
        body: {
          pickup_loc_id: pickupId,
          drop_loc_id: dropId,
          package_size: sizeSel.value,
          is_peak: peakCb.checked,
          urgent_tip: urgentTip,
          pickup_code: code,
          note: noteInput.value.trim(),
          deadline_minutes: Number(deadlineSel.value) || 60,
        },
      });
    } catch (error) {
      submitting = false;
      setBtnBusy(submitBtn, false);
      if (error.status !== 401) {
        showFormError(error.message || '发单失败，请稍后重试');
        notifyError(error, '发单失败');
      }
      return;
    }

    submitting = false;
    setBtnBusy(submitBtn, false);
    toast(`订单 ${detail.order_no || `#${detail.id}`} 已发布，托管金额 ${fmtMoney(detail.total_fee)} 已冻结`, 'success', '发单成功');
    openOrderSuccessModal(detail);
    try {
      await runtime.afterChange();
    } catch (error) {
      /* 页面刷新失败不阻断已成功的发单结果 */
    }
  }

  /* ---------------- 表单与布局 ---------------- */
  const form = h(
    'form',
    {
      class: 'order-form',
      id: 'create-order-form',
      novalidate: true,
      onsubmit: (event) => {
        event.preventDefault();
        submitOrder();
      },
    },
    h(
      'div',
      { class: 'form-section' },
      h('div', { class: 'form-section-title' }, icon('route', 16), '路线与送达时限'),
      h(
        'div',
        { class: 'form-grid-2' },
        field({
          label: '取件驿站',
          htmlFor: 'pickup-loc',
          required: true,
          control: pickupSel,
          hint: '仅可选择驿站（station）点位，抢单前取件码对骑手隐藏。',
        }),
        field({
          label: '送达地点',
          htmlFor: 'drop-loc',
          required: true,
          control: dropSel,
          hint: '宿舍楼栋或教学楼；与取件驿站同区不收取跨区距离费。',
        })
      ),
      h(
        'div',
        { class: 'form-grid-2' },
        field({
          label: '送达时限',
          htmlFor: 'deadline-minutes',
          required: true,
          control: [deadlineSel, deadlineHint],
          hint: '可选 30 / 45 / 60 / 90 分钟；后端按截止时间判定超时。',
        }),
        field({
          label: '包裹规格',
          htmlFor: 'package-size',
          required: true,
          control: sizeSel,
          hint: '规格阶梯费按当前计价规则实时计算并写入计价快照。',
        })
      )
    ),
    h(
      'div',
      { class: 'form-section' },
      h('div', { class: 'form-section-title' }, icon('box', 16), '取件凭证与增值服务'),
      field({
        label: '取件码',
        htmlFor: 'pickup-code',
        required: true,
        control: pickupCode,
        hint: '1～64 个字符；落库时仅保存脱敏摘要，明文仅对发单人、中标骑手与管理员在履约期间可见，终态自动销毁。',
      }),
      field({
        label: '加急赏金（元）',
        htmlFor: 'urgent-tip',
        required: false,
        control: [
          h('div', { class: 'input-affix' }, h('span', { class: 'affix' }, '¥'), urgentInput),
          h('div', { class: 'quick-chips' }, quickChips),
        ],
        hint: '可不填（默认 0），必须 ≥ 0 且最多两位小数；加急赏金全额计入托管总额。',
      }),
      peakControl,
      field({
        label: '订单备注',
        htmlFor: 'order-note',
        required: false,
        control: noteInput,
        hint: '最多 200 字，选填；将展示给中标骑手。',
      })
    ),
    formError,
    h(
      'div',
      { class: 'form-actions' },
      h(
        'div',
        { class: 'form-actions-note' },
        icon('lock', 14),
        h('span', {}, '发布订单即冻结托管金额；待接单阶段取消订单将全额退回余额并销毁取件码。')
      ),
      submitBtn
    )
  );

  const orderCard = card({
    title: '订单信息',
    subtitle: '带 * 为必填项 · 金额由后端重新计算，不信任前端金额',
    iconName: 'box',
    testid: 'create-order-form-card',
    body: form,
  });

  const quoteCard = card({
    title: '实时计价试算',
    subtitle: '五项明细随表单实时更新 · 下单时冻结计价快照',
    iconName: 'cpu',
    className: 'quote-card',
    testid: 'quote-card',
    body: [
      quoteBreakdown,
      h(
        'div',
        { class: 'quote-total-row' },
        h(
          'div',
          { class: 'quote-total-label' },
          h('span', {}, '托管总额'),
          h('span', { class: 'quote-total-sub' }, '下单时冻结，余额不足将拦截')
        ),
        quoteTotalValue
      ),
      quoteNotes,
      h(
        'ul',
        { class: 'quote-steps' },
        [
          '发布后托管金额立即冻结，并在订单详情中保存 pricing_snapshot。',
          '送达后输入 4 位核验码完成结算，平台抽成、保障金与骑手收益原子分账。',
          '金额均由 /api/pricing/quote 实时计算；规则修改仅影响之后创建的新订单。',
        ].map((text) => h('li', {}, icon('check', 13), h('span', {}, text)))
      ),
    ],
  });

  const lowCredit = Number(user.credit_score) < 60;
  const balanceChip = h(
    'span',
    { class: 'balance-chip', 'data-testid': 'create-order-balance', title: '当前可用余额' },
    icon('wallet', 14),
    '可用余额 ',
    h('strong', {}, fmtMoney(user.balance))
  );
  const creditChip = h(
    'span',
    { class: 'balance-chip', 'data-testid': 'create-order-credit' },
    icon('shield', 14),
    `信用 ${user.credit_score} 分 · ${user.credit_tier || '—'}`
  );

  const head = pageHead({
    eyebrow: 'M2 · 需求发布与智能自动计价',
    title: '发布跑腿订单',
    subtitle: '选择取件驿站、送达地点与时限，实时查看起步价、跨区费、规格阶梯、高峰溢价与加急赏金五项拆解；发布后托管金额立即冻结。',
    iconName: 'plus',
    actions: [creditChip, balanceChip],
  });

  const nodes = [head];
  if (lowCredit) {
    nodes.push(
      h(
        'div',
        { class: 'alert alert--warning' },
        icon('alert-triangle', 16),
        h(
          'div',
          {},
          h('strong', {}, '信用分低于 60 分：'),
          '同一时间仅允许 1 笔未完结发单；发起纠纷时举证说明须不少于 20 字（后端返回 EVIDENCE_TOO_SHORT）。'
        )
      )
    );
  }
  nodes.push(h('div', { class: 'quote-layout' }, orderCard, quoteCard));
  container.replaceChildren(...nodes);

  updateDeadlineHint();
  syncUrgentChips();
  refreshQuote();
}
