/**
 * 管理员 · 计价规则配置：GET / PUT /api/pricing/rules。
 * 金额单位元、费率以百分比编辑（提交时换算为 0～1 小数），保存后仅影响之后创建的新订单。
 */

import { api } from '../api.js';
import { state, runtime } from '../state.js';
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
  sizeLabel,
} from '../ui.js';
import { pageHead, card, field, btn, setBtnBusy, round2, authRequired } from './common.js';

const SIZE_KEYS = ['SMALL', 'MEDIUM', 'LARGE', 'HEAVY'];

function pctValue(rate) {
  const num = Number(rate);
  if (!Number.isFinite(num)) return '0';
  return String(Number((num * 100).toFixed(4)));
}

function buildMoneyInput(id, value, step = '0.01') {
  return h('input', {
    type: 'number',
    class: 'input',
    id,
    'data-testid': id,
    min: '0',
    step,
    inputmode: 'decimal',
    value: value == null || value === '' ? '' : String(value),
    autocomplete: 'off',
  });
}

function buildRateInput(id, value) {
  return h('input', {
    type: 'number',
    class: 'input',
    id,
    'data-testid': id,
    min: '0',
    max: '100',
    step: '0.01',
    inputmode: 'decimal',
    value: value == null || value === '' ? '' : String(value),
    autocomplete: 'off',
  });
}

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M2 · 管理员规则配置', title: '计价规则配置', iconName: 'sliders' }),
      authRequired('请先使用平台管理员账号登录。')
    );
    return;
  }
  if (user.role !== 'admin') {
    container.replaceChildren(
      pageHead({ eyebrow: 'M2 · 管理员规则配置', title: '计价规则配置', iconName: 'sliders' }),
      emptyState({
        iconName: 'lock',
        title: '仅平台管理员可修改计价规则',
        text: '计价规则属于平台级配置，普通用户与认证骑手仅可在发单时查看实时试算；请切换为管理员演示身份 admin01。',
        action: btn('切换为平台管理员（admin01）', { iconName: 'refresh', variant: 'primary', onClick: () => runtime.demoSwitch('admin01') }),
      })
    );
    return;
  }

  const head = pageHead({
    eyebrow: 'M2 · 智能计价与规则管理',
    title: '计价规则配置',
    subtitle: '维护起步价、跨区距离费、规格阶梯费、高峰溢价与三项分账费率。保存后仅影响之后创建的新订单，已下单订单继续使用下单时冻结的 pricing_snapshot。',
    iconName: 'sliders',
    actions: [btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'rules-refresh', onClick: () => runtime.refreshView() })],
  });

  container.replaceChildren(head, viewLoading('正在加载计价规则…'));

  let rules;
  try {
    rules = await api('/api/pricing/rules');
  } catch (error) {
    if (!container.isConnected || error.status === 401) return;
    container.replaceChildren(head, errorPanel(error.message || '计价规则加载失败', () => runtime.refreshView(), '计价规则加载失败'));
    return;
  }
  if (!container.isConnected) return;
  state.rules = rules;
  const sizeFees = (rules && rules.size_fees) || {};

  /* ---------------- 控件 ---------------- */
  const baseFeeInput = buildMoneyInput('rule-base-fee', rules.base_fee);
  const crossFeeInput = buildMoneyInput('rule-cross-zone-fee', rules.cross_zone_fee);
  const peakFeeInput = buildMoneyInput('rule-peak-fee', rules.peak_fee);
  const sizeInputs = {};
  for (const key of SIZE_KEYS) {
    sizeInputs[key] = buildMoneyInput(`rule-size-${key}`, sizeFees[key] != null ? sizeFees[key] : 0);
  }
  const platformInput = buildRateInput('rule-platform-rate', pctValue(rules.platform_rate));
  const highInput = buildRateInput('rule-high-credit-rate', pctValue(rules.high_credit_platform_rate));
  const insuranceInput = buildRateInput('rule-insurance-rate', pctValue(rules.insurance_rate));

  const formError = h('div', { class: 'field-error', hidden: true, 'data-testid': 'rules-error', role: 'alert' });
  const previewHost = h('div', { class: 'rules-preview', 'data-testid': 'rules-preview' });
  const updatedChip = h(
    'span',
    { class: 'balance-chip', 'data-testid': 'rules-updated-at' },
    icon('clock', 14),
    `当前规则更新于 ${fmtDateShort(rules.updated_at)}`
  );

  /* ---------------- 预览 ---------------- */
  function numOr(input, fallback) {
    const raw = input.value.trim();
    if (raw === '') return fallback;
    const num = Number(raw);
    return Number.isFinite(num) && num >= 0 ? num : fallback;
  }

  function renderPreview() {
    const base = numOr(baseFeeInput, 0);
    const cross = numOr(crossFeeInput, 0);
    const medium = numOr(sizeInputs.MEDIUM, 0);
    const peak = numOr(peakFeeInput, 0);
    const urgent = 1;
    const platform = numOr(platformInput, 0) / 100;
    const high = numOr(highInput, 0) / 100;
    const insurance = numOr(insuranceInput, 0) / 100;
    const total = round2(base + cross + medium + peak + urgent);
    const normalTake = round2(total - round2(total * platform) - round2(total * insurance));
    const highTake = round2(total - round2(total * high) - round2(total * insurance));

    const rows = [
      ['起步价', base],
      ['跨区距离费（示例跨区）', cross],
      ['规格阶梯费（中件）', medium],
      ['高峰 / 天气溢价（示例高峰）', peak],
      ['加急赏金（示例）', urgent],
    ].map(([label, amount]) => h('div', { class: 'rules-preview-row' }, h('span', {}, label), h('strong', {}, fmtMoney(amount))));

    previewHost.replaceChildren(
      h('div', { class: 'rules-preview-note' }, '示例订单：跨区 · 中件 · 高峰 · 加急赏金 ¥1.00'),
      ...rows,
      h('div', { class: 'rules-preview-total' }, h('span', {}, '托管总额'), h('strong', { 'data-testid': 'pricing-preview-total' }, fmtMoney(total))),
      h(
        'div',
        { class: 'rules-preview-note' },
        `普通骑手（抽成 ${(numOr(platformInput, 0)).toFixed(2).replace(/\.?0+$/, '')}% + 保障金 ${(numOr(insuranceInput, 0)).toFixed(2).replace(/\.?0+$/, '')}%）预计到手 ${fmtMoney(normalTake)}；`
      ),
      h(
        'div',
        { class: 'rules-preview-note' },
        `优质骑手（抽成 ${(numOr(highInput, 0)).toFixed(2).replace(/\.?0+$/, '')}% + 保障金 ${(numOr(insuranceInput, 0)).toFixed(2).replace(/\.?0+$/, '')}%）预计到手 ${fmtMoney(highTake)}。`
      )
    );
  }

  for (const input of [baseFeeInput, crossFeeInput, peakFeeInput, ...Object.values(sizeInputs), platformInput, highInput, insuranceInput]) {
    input.addEventListener('input', renderPreview);
  }

  /* ---------------- 校验与保存 ---------------- */
  function readField(input, label, { min = 0, max = Infinity, unit = '' } = {}) {
    const raw = input.value.trim();
    if (raw === '') return { error: `${label}不能为空` };
    const num = Number(raw);
    if (!Number.isFinite(num)) return { error: `${label}必须为数字` };
    if (num < min) return { error: `${label}不能小于 ${min}${unit}` };
    if (num > max) return { error: `${label}不能大于 ${max}${unit}` };
    return { value: num };
  }

  function collectPayload() {
    const checks = [
      [baseFeeInput, '起步价 base_fee', { min: 0, unit: ' 元' }],
      [crossFeeInput, '跨区距离费 cross_zone_fee', { min: 0, unit: ' 元' }],
      [peakFeeInput, '高峰/天气溢价 peak_fee', { min: 0, unit: ' 元' }],
      ...SIZE_KEYS.map((key) => [sizeInputs[key], `${sizeLabel(key)}规格费 size_fees.${key}`, { min: 0, unit: ' 元' }]),
      [platformInput, '普通骑手平台抽成率 platform_rate', { min: 0, max: 100, unit: '%' }],
      [highInput, '优质骑手平台抽成率 high_credit_platform_rate', { min: 0, max: 100, unit: '%' }],
      [insuranceInput, '保障金率 insurance_rate', { min: 0, max: 100, unit: '%' }],
    ];
    const values = {};
    for (const [input, label, limits] of checks) {
      const result = readField(input, label, limits);
      if (result.error) return { error: result.error };
      values[input.id] = result.value;
    }
    const rate = (pct) => Number((pct / 100).toFixed(4));
    return {
      body: {
        base_fee: round2(values['rule-base-fee']),
        cross_zone_fee: round2(values['rule-cross-zone-fee']),
        peak_fee: round2(values['rule-peak-fee']),
        size_fees: {
          SMALL: round2(values['rule-size-SMALL']),
          MEDIUM: round2(values['rule-size-MEDIUM']),
          LARGE: round2(values['rule-size-LARGE']),
          HEAVY: round2(values['rule-size-HEAVY']),
        },
        platform_rate: rate(values['rule-platform-rate']),
        high_credit_platform_rate: rate(values['rule-high-credit-rate']),
        insurance_rate: rate(values['rule-insurance-rate']),
      },
    };
  }

  function resetToCurrent() {
    baseFeeInput.value = String(rules.base_fee);
    crossFeeInput.value = String(rules.cross_zone_fee);
    peakFeeInput.value = String(rules.peak_fee);
    for (const key of SIZE_KEYS) sizeInputs[key].value = String(sizeFees[key] != null ? sizeFees[key] : 0);
    platformInput.value = pctValue(rules.platform_rate);
    highInput.value = pctValue(rules.high_credit_platform_rate);
    insuranceInput.value = pctValue(rules.insurance_rate);
    formError.hidden = true;
    renderPreview();
  }

  const saveBtn = btn('保存计价规则', { iconName: 'check', variant: 'primary', testid: 'save-pricing-rules' });
  const resetBtn = btn('恢复当前生效值', { iconName: 'refresh', variant: 'outline', testid: 'reset-pricing-rules', onClick: resetToCurrent });

  saveBtn.addEventListener('click', async () => {
    if (saveBtn.dataset.busy === '1') return;
    formError.hidden = true;
    const { body, error } = collectPayload();
    if (error) {
      formError.textContent = error;
      formError.hidden = false;
      if (typeof formError.scrollIntoView === 'function') formError.scrollIntoView({ block: 'nearest' });
      return;
    }
    setBtnBusy(saveBtn, true, '保存中…');
    try {
      const updated = await api('/api/pricing/rules', { method: 'PUT', body });
      state.rules = updated;
      toast('计价规则已保存：仅影响之后创建的新订单，已有订单继续使用冻结快照', 'success', '保存成功');
      await runtime.refreshView();
    } catch (err) {
      setBtnBusy(saveBtn, false);
      if (err.status !== 401) {
        formError.textContent = err.message || '保存失败，请检查输入后重试';
        formError.hidden = false;
        notifyError(err, '保存计价规则失败');
      }
    }
  });

  /* ---------------- 表单 ---------------- */
  const moneyField = (label, input, hint) =>
    field({
      label,
      htmlFor: input.id,
      control: h('div', { class: 'input-affix' }, h('span', { class: 'affix' }, '¥'), input),
      hint,
    });
  const rateField = (label, input, hint) =>
    field({
      label,
      htmlFor: input.id,
      control: h('div', { class: 'input-affix' }, input, h('span', { class: 'affix affix--suffix' }, '%')),
      hint,
    });

  const form = h(
    'div',
    { class: 'rules-form' },
    h(
      'div',
      { class: 'rules-group' },
      h('div', { class: 'rules-group-title' }, icon('box', 15), '基础费用（元）'),
      h(
        'div',
        { class: 'rules-grid rules-grid--3' },
        moneyField('起步价 base_fee', baseFeeInput, '每笔订单必收的基础费用。'),
        moneyField('跨区距离费 cross_zone_fee', crossFeeInput, '取件驿站与送达地点片区不同时加收。'),
        moneyField('高峰 / 天气溢价 peak_fee', peakFeeInput, '发单勾选「高峰 / 天气」时加收。')
      )
    ),
    h(
      'div',
      { class: 'rules-group' },
      h('div', { class: 'rules-group-title' }, icon('box', 15), '规格阶梯费 size_fees（元）'),
      h(
        'div',
        { class: 'rules-grid rules-grid--4' },
        SIZE_KEYS.map((key) => moneyField(`${sizeLabel(key)} ${key}`, sizeInputs[key], ''))
      )
    ),
    h(
      'div',
      { class: 'rules-group' },
      h('div', { class: 'rules-group-title' }, icon('wallet', 15), '分账费率（百分比，0 ～ 100%）'),
      h(
        'div',
        { class: 'rules-grid rules-grid--3' },
        rateField('普通骑手平台抽成率 platform_rate', platformInput, '信用 < 90 分骑手结算时按冻结快照中的该费率抽成。'),
        rateField('优质骑手抽成率 high_credit_platform_rate', highInput, '信用 ≥ 90 分（优质骑手）结算时适用。'),
        rateField('保障金率 insurance_rate', insuranceInput, '每笔结算按托管总额计提进入保障金池。')
      ),
      h(
        'div',
        { class: 'alert alert--info alert--compact' },
        icon('info', 15),
        h('div', {}, '后端以 0～1 小数保存三项费率（如 5% 保存为 0.05）；本页以百分比编辑并自动换算。金额与费率均不得为负，费率不得超过 100%。')
      )
    ),
    formError,
    h(
      'div',
      { class: 'rules-actions' },
      h('span', { class: 'hint' }, '修改规则不会回算历史订单；历史订单详情展示下单时的 pricing_snapshot。'),
      resetBtn,
      saveBtn
    )
  );

  const formCard = card({
    title: '编辑计价规则',
    subtitle: 'GET / PUT /api/pricing/rules · 仅管理员可写',
    iconName: 'sliders',
    testid: 'rules-form-card',
    body: form,
  });

  const previewCard = card({
    title: '示例试算与公式',
    subtitle: '随表单输入实时更新，保存前即可预览',
    iconName: 'cpu',
    testid: 'rules-preview-card',
    body: [
      previewHost,
      h(
        'div',
        { class: 'rules-formula' },
        h('div', {}, '总价 = 起步价 + 跨区距离费 + 规格阶梯费 + 高峰溢价 + 加急赏金'),
        h('div', {}, h('code', {}, 'platform_fee = round(T × r, 2)'), ' · ', h('code', {}, 'insurance_fee = round(T × insurance_rate, 2)')),
        h('div', {}, h('code', {}, 'runner_income = round(T − platform_fee − insurance_fee, 2)')),
        h('div', {}, '其中 r 取结算时骑手信用档位：≥ 90 分用优质骑手费率，否则用普通骑手费率；两项费率均来自下单时冻结的 pricing_snapshot。')
      ),
    ],
  });

  container.replaceChildren(
    head,
    h('div', { class: 'rules-actions rules-actions--top' }, updatedChip),
    h('div', { class: 'rules-layout' }, formCard, previewCard)
  );
  renderPreview();
}
