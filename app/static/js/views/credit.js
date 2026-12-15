/**
 * 信用与认证：四档信用权益、信用审计、骑手实名申请与历史、偏好设置。
 * 管理员也可查看自己的信用页（不显示骑手申请表单）。
 */

import { api } from '../api.js';
import { state, runtime, shortRoleLabel } from '../state.js';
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
  fmtDateTime,
  creditTierFor,
  creditTierBadge,
  deltaBadge,
  appStatusBadge,
} from '../ui.js';
import { pageHead, card, field, btn, setBtnBusy, sectionHead, clamp, authRequired } from './common.js';

const TIERS = [
  {
    key: 'excellent',
    tier: '优质骑手',
    range: '90 ～ 100',
    meta: ['在途上限 3 单', '平台抽成 2%', '优质骑手激励'],
    desc: '高信用激励档：抽成减半、可同时在途 3 单；仍需满足抢单接口的其它校验。',
  },
  {
    key: 'normal',
    tier: '正常骑手',
    range: '80 ～ 89',
    meta: ['在途上限 2 单', '平台抽成 5%', '常规结算'],
    desc: '绝大多数认证骑手的默认档位，按时送达核验 +1 分，可逐步升至优质骑手。',
  },
  {
    key: 'watch',
    tier: '观察骑手',
    range: '60 ～ 79',
    meta: ['在途上限 1 单', '平台抽成 5%', '观察期'],
    desc: '同时仅可持有 1 笔在途订单；超时送达核验 -8 分、弃单 -5 分，需谨慎履约。',
  },
  {
    key: 'frozen',
    tier: '冻结禁接',
    range: '0 ～ 59',
    meta: ['在途上限 0 单', '禁止抢单', '发单亦受限制'],
    desc: '信用低于 60 分不可抢单；作为发单人时同一时间仅允许 1 笔未完结订单，纠纷举证须不少于 20 字。',
  },
];

function buildCreditHero(credit, user) {
  const score = Number(credit.credit_score != null ? credit.credit_score : user.credit_score) || 0;
  const tierInfo = credit.tier_info || {};
  const info = creditTierFor(score);
  const maxActive = tierInfo.max_active_orders != null ? tierInfo.max_active_orders : info.max_active_orders;
  const tierIndex = TIERS.findIndex((t) => t.tier === info.tier);
  const nextTier = tierIndex > 0 ? TIERS[tierIndex - 1] : null;
  let progress = 100;
  let nextText = '';
  if (score < 60) {
    progress = clamp((score / 60) * 100, 0, 100);
    nextText = `距离「观察骑手」还差 ${60 - score} 分；当前信用低于 60 分，暂不可接单。`;
  } else if (score < 80) {
    progress = clamp(((score - 60) / 20) * 100, 0, 100);
    nextText = `距离「正常骑手」还差 ${80 - score} 分（在途上限 1 → 2 单）。`;
  } else if (score < 90) {
    progress = clamp(((score - 80) / 10) * 100, 0, 100);
    nextText = `距离「优质骑手」还差 ${90 - score} 分（平台抽成 5% → 2%，在途上限 2 → 3 单）。`;
  } else {
    nextText = '已达最高信用档位「优质骑手」：平台抽成 2%，可同时在途 3 单。';
  }

  const stats = [
    { label: '可用余额', value: fmtMoney(user.balance) },
    { label: '在途订单 / 上限', value: `${user.active_runner_orders != null ? user.active_runner_orders : 0} / ${maxActive}` },
    { label: '平台抽成档位', value: info.rate === '—' ? '禁止接单' : info.rate },
    { label: '未完结发单', value: `${user.active_creator_orders != null ? user.active_creator_orders : 0} 笔` },
  ];

  return h(
    'section',
    { class: 'credit-hero', 'data-testid': 'credit-hero' },
    h(
      'div',
      { class: 'credit-score-block' },
      h('span', { class: 'credit-score-label' }, '当前信用分'),
      h('div', { class: 'credit-score', 'data-testid': 'credit-score' }, String(score), h('small', {}, ' / 100')),
      creditTierBadge(score, 'tier-badge--on-dark')
    ),
    h(
      'div',
      { class: 'credit-main' },
      h(
        'div',
        { class: 'credit-main-title' },
        icon('shield', 18),
        `${user.name} 的信用权益`,
        h('span', { class: 'credit-role-chip' }, shortRoleLabel(user))
      ),
      h('div', { class: 'credit-progress', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': String(Math.round(progress)) }, h('div', { class: 'credit-progress-fill', style: { width: `${progress}%` } })),
      h(
        'div',
        { class: 'credit-progress-labels' },
        h('span', {}, `当前档位：${info.tier}（${info.range}）`),
        h('span', {}, nextTier ? `下一档：${nextTier.tier}（${nextTier.range}）` : '已达最高信用档位')
      ),
      h('div', { class: 'credit-next' }, nextText),
      h(
        'div',
        { class: 'credit-hint' },
        '信用变更来源：按时送达核验 +1 · 超时送达核验 -8 · 弃单 -5 · 好评 +1 · 仲裁责任扣分（-10 / -20）· 恶意客诉 -10。'
      )
    ),
    h(
      'div',
      { class: 'credit-stats' },
      stats.map((s) => h('div', { class: 'credit-stat' }, h('span', { class: 'credit-stat-label' }, s.label), h('span', { class: 'credit-stat-value' }, s.value)))
    )
  );
}

function buildTierCards(credit) {
  const tierInfo = credit.tier_info || {};
  const currentTier = tierInfo.tier || creditTierFor(credit.credit_score).tier;
  return h(
    'section',
    { class: 'home-section' },
    sectionHead({
      eyebrow: '四档信用权益',
      title: '信用分决定可接单量、平台抽成与激励',
      desc: '四档规则由后端按当前信用分实时计算；每次变动均写入 credit_logs 审计日志，可在下方逐条核对。',
      iconName: 'shield',
    }),
    h(
      'div',
      { class: 'tier-grid', 'data-testid': 'tier-grid' },
      TIERS.map((t) =>
        h(
          'article',
          { class: `tier-card tier-card--${t.key}${t.tier === currentTier ? ' tier-card--active' : ''}`, 'data-testid': `tier-card-${t.key}` },
          h(
            'div',
            { class: 'tier-head' },
            h('span', { class: 'tier-name' }, t.tier),
            h('span', { class: 'tier-range' }, t.range),
            t.tier === currentTier ? h('span', { class: 'tier-current-tag' }, '当前档位') : null
          ),
          h(
            'div',
            { class: 'tier-meta' },
            t.meta.map((m) => h('span', {}, icon('check', 12), m))
          ),
          h('p', { class: 'tier-desc' }, t.desc)
        )
      )
    )
  );
}

function buildApplicationForm() {
  const realName = h('input', {
    type: 'text',
    class: 'input',
    id: 'apply-real-name',
    'data-testid': 'apply-real-name',
    placeholder: '请输入真实姓名',
    maxlength: 30,
    autocomplete: 'name',
  });
  const idCard = h('input', {
    type: 'text',
    class: 'input',
    id: 'apply-id-card',
    'data-testid': 'apply-id-card',
    placeholder: '如 3201********1024',
    maxlength: 40,
    autocomplete: 'off',
  });
  const applyNote = h('textarea', {
    class: 'textarea',
    id: 'apply-note',
    'data-testid': 'apply-note',
    rows: 2,
    maxlength: 200,
    placeholder: '选填：如每日中午往返东区驿站与梅园宿舍区',
  });
  const errorEl = h('div', { class: 'field-error', hidden: true, 'data-testid': 'apply-error', role: 'alert' });
  const submitBtn = btn('提交骑手认证申请', { iconName: 'send', variant: 'teal', testid: 'apply-submit' });

  submitBtn.addEventListener('click', async () => {
    if (submitBtn.dataset.busy === '1') return;
    const realNameValue = realName.value.trim();
    const idCardValue = idCard.value.trim();
    errorEl.hidden = true;
    let message = '';
    if (!realNameValue) message = '请填写实名姓名';
    else if (!idCardValue) message = '请填写脱敏证件号或校园卡号';
    if (message) {
      errorEl.textContent = message;
      errorEl.hidden = false;
      if (!realNameValue) realName.focus();
      else idCard.focus();
      return;
    }
    setBtnBusy(submitBtn, true, '提交中…');
    try {
      await api('/api/runner/applications', {
        method: 'POST',
        body: { real_name: realNameValue, id_card_masked: idCardValue, apply_note: applyNote.value.trim() },
      });
      toast('骑手认证申请已提交，等待管理员审核', 'success', '提交成功');
      await runtime.refreshSession();
      await runtime.refreshView();
    } catch (error) {
      setBtnBusy(submitBtn, false);
      if (error.status !== 401) {
        errorEl.textContent = error.message || '申请提交失败，请稍后重试';
        errorEl.hidden = false;
        notifyError(error, '申请提交失败');
      }
    }
  });

  return h(
    'div',
    { class: 'app-form' },
    field({ label: '实名姓名', htmlFor: 'apply-real-name', required: true, control: realName, hint: '仅用于骑手资质审核与取件码水印追溯，演示数据。' }),
    field({
      label: '脱敏证件号 / 校园卡号',
      htmlFor: 'apply-id-card',
      required: true,
      control: idCard,
      hint: '请仅填写脱敏号码（如 3201********1024），不要填写完整敏感证件号。',
    }),
    field({ label: '申请说明', htmlFor: 'apply-note', required: false, control: applyNote, hint: '可说明常驻片区、常跑时段与路线，便于管理员审核。' }),
    errorEl,
    h('div', { class: 'form-actions form-actions--plain' }, h('div', { class: 'form-actions-note' }, icon('info', 14), h('span', {}, '提交后状态变为「骑手审核中」，管理员通过后即可抢单。')), submitBtn)
  );
}

function buildHistory(apps) {
  return h(
    'div',
    { class: 'app-history', 'data-testid': 'application-history' },
    h('div', { class: 'app-history-title' }, `申请记录（${apps.length}）`),
    apps.map((app) =>
      h(
        'div',
        { class: 'app-history-item', 'data-testid': 'application-history-item', 'data-status': app.status },
        h(
          'div',
          { class: 'app-history-head' },
          h('span', { class: 'mono' }, `#${app.id}`),
          appStatusBadge(app.status),
          h('span', { class: 'muted' }, fmtDateShort(app.created_at))
        ),
        h(
          'div',
          { class: 'app-history-body' },
          `${app.real_name || '—'} · ${app.id_card_masked || '—'}`,
          app.apply_note ? h('div', {}, `说明：${app.apply_note}`) : null,
          app.status === 'REJECTED' && app.reject_reason ? h('div', { class: 'app-history-reject' }, `驳回理由：${app.reject_reason}`) : null,
          app.reviewed_at ? h('div', { class: 'muted' }, `审核人 ${app.reviewed_by_name || '管理员'} · ${fmtDateTime(app.reviewed_at)}`) : null
        )
      )
    )
  );
}

function buildApplicationCard(apps, user) {
  const status = user.runner_status;
  const latest = apps[0] || null;
  const nodes = [];
  if (user.role === 'admin') {
    nodes.push(
      h(
        'div',
        { class: 'alert alert--info' },
        icon('info', 16),
        h('div', {}, '管理员账号不参与骑手申请与接单；请前往「管理审核」处理骑手资质，或切换为普通用户演示身份（如 stu_li）提交申请。')
      )
    );
  } else if (status === 'APPROVED') {
    nodes.push(
      h(
        'div',
        { class: 'alert alert--success' },
        icon('check-circle', 16),
        h('div', {}, '你已通过校园骑手实名认证，可前往「顺路大厅」抢单并履约；信用分低于 60 分时即使认证通过也不可抢单。')
      )
    );
  } else if (status === 'PENDING') {
    nodes.push(
      h(
        'div',
        { class: 'alert alert--info' },
        icon('clock', 16),
        h('div', {}, '你的骑手实名申请正在审核中，请耐心等待管理员在「管理审核」中处理；审核结果会同步更新你的骑手状态。')
      )
    );
  } else {
    if (status === 'REJECTED' && latest && latest.reject_reason) {
      nodes.push(
        h(
          'div',
          { class: 'alert alert--warning' },
          icon('alert-triangle', 16),
          h('div', {}, `上次申请被驳回：${latest.reject_reason}。可修改资料后重新提交。`)
        )
      );
    }
    nodes.push(buildApplicationForm());
  }
  if (apps.length) nodes.push(buildHistory(apps));
  return card({
    title: '骑手实名认证',
    subtitle: '通过后可在顺路大厅抢单；当前状态会实时同步到顶部导航与信用权益。',
    iconName: 'award',
    testid: 'credit-application-card',
    body: nodes,
  });
}

function buildPreferencesCard(user) {
  const locations = state.locations || [];
  const stations = locations.filter((loc) => loc.category === 'station');
  const drops = locations.filter((loc) => loc.category === 'dorm' || loc.category === 'teaching');
  const pickupSel = h(
    'select',
    { class: 'select', id: 'pref-pickup', 'data-testid': 'pref-pickup', value: user.preferred_pickup_id != null ? String(user.preferred_pickup_id) : '' },
    h('option', { value: '' }, '暂不设置'),
    stations.map((loc) => h('option', { value: String(loc.id) }, loc.name))
  );
  const dropSel = h(
    'select',
    { class: 'select', id: 'pref-drop', 'data-testid': 'pref-drop', value: user.preferred_drop_id != null ? String(user.preferred_drop_id) : '' },
    h('option', { value: '' }, '暂不设置'),
    drops.map((loc) => h('option', { value: String(loc.id) }, loc.name))
  );
  const hint = h('p', { class: 'hint', 'data-testid': 'preferences-hint' }, '保存后：顺路大厅匹配参考你的偏好（同驿站 +40、同楼栋 +30）；发单表单会默认预选对应点位。');
  const saveBtn = btn('保存偏好', { iconName: 'check', variant: 'primary', testid: 'save-preferences' });

  saveBtn.addEventListener('click', async () => {
    if (saveBtn.dataset.busy === '1') return;
    setBtnBusy(saveBtn, true, '保存中…');
    try {
      const updated = await api('/api/users/me/preferences', {
        method: 'PUT',
        body: {
          preferred_pickup_id: pickupSel.value ? Number(pickupSel.value) : null,
          preferred_drop_id: dropSel.value ? Number(dropSel.value) : null,
        },
      });
      state.user = updated;
      hint.textContent = '偏好已保存：顺路大厅匹配与发单默认点位将参考你的偏好。';
      toast('顺路偏好已保存', 'success', '保存成功');
      await runtime.refreshSession();
    } catch (error) {
      if (error.status !== 401) notifyError(error, '保存偏好失败');
    } finally {
      setBtnBusy(saveBtn, false);
    }
  });

  return card({
    title: '顺路偏好设置',
    subtitle: '设置常取驿站与常送楼栋，帮助顺路匹配快速定位',
    iconName: 'map-pin',
    testid: 'credit-preferences-card',
    body: h(
      'div',
      { class: 'pref-form' },
      field({ label: '偏好取件驿站', htmlFor: 'pref-pickup', control: pickupSel }),
      field({ label: '偏好送达楼栋 / 教学楼', htmlFor: 'pref-drop', control: dropSel }),
      hint,
      h('div', { class: 'form-actions form-actions--plain' }, h('span', { class: 'form-actions-note' }, icon('info', 14), '留空保存即清空对应偏好。'), saveBtn)
    ),
  });
}

function buildLogsCard(logs) {
  let body;
  if (!logs.length) {
    body = emptyState({ iconName: 'shield', title: '暂无信用变动记录', text: '核验结算、弃单、评价或仲裁裁决后，信用分变动会记录在此。' });
  } else {
    body = h(
      'div',
      { class: 'table-wrap table-scroll' },
      h(
        'table',
        { class: 'data-table', 'data-testid': 'credit-logs-table' },
        h('thead', {}, h('tr', {}, h('th', {}, '时间'), h('th', {}, '变动'), h('th', {}, '变动后'), h('th', {}, '原因'), h('th', {}, '关联订单'))),
        h(
          'tbody',
          {},
          logs.map((log) =>
            h(
              'tr',
              { 'data-testid': 'credit-log-row', 'data-log-id': String(log.id ?? '') },
              h('td', { class: 'nowrap' }, fmtDateShort(log.created_at)),
              h('td', {}, deltaBadge(log.delta)),
              h('td', { class: 'nowrap' }, `${log.score_after} 分`),
              h('td', {}, log.reason || '—'),
              h('td', { class: 'mono nowrap' }, log.order_no || '—')
            )
          )
        )
      )
    );
  }
  return card({
    title: '信用审计 credit_logs',
    subtitle: `共 ${logs.length} 条 · 按时间倒序 · 最新一条 score_after 与当前信用分一致`,
    iconName: 'clock',
    testid: 'credit-logs-card',
    body,
  });
}

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M1 · 实名认证与信用分', title: '信用与认证', iconName: 'shield' }),
      authRequired('请先登录后查看信用分、骑手认证与偏好设置。')
    );
    return;
  }

  const head = pageHead({
    eyebrow: 'M1 · 实名认证与双向信用分',
    title: '信用与认证',
    subtitle: '查看四档信用权益与信用审计，提交骑手实名认证申请，并设置常取驿站与常送楼栋偏好。管理员账号也可查看本页。',
    iconName: 'shield',
    actions: [btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'credit-refresh', onClick: () => runtime.refreshView() })],
  });

  container.replaceChildren(head, viewLoading('正在加载信用信息…'));

  let credit;
  let apps = [];
  try {
    const [creditRes, appsRes] = await Promise.all([
      api('/api/users/me/credit-logs'),
      api('/api/runner/applications/mine').catch(() => []),
    ]);
    credit = creditRes;
    apps = Array.isArray(appsRes) ? appsRes : [];
  } catch (error) {
    if (!container.isConnected || error.status === 401) return;
    container.replaceChildren(head, errorPanel(error.message || '信用信息加载失败', () => runtime.refreshView(), '信用信息加载失败'));
    return;
  }
  if (!container.isConnected) return;

  const logs = Array.isArray(credit && credit.logs) ? credit.logs : [];
  container.replaceChildren(
    head,
    buildCreditHero(credit || {}, user),
    buildTierCards(credit || {}),
    h('div', { class: 'credit-columns' }, buildApplicationCard(apps, user), buildPreferencesCard(user)),
    buildLogsCard(logs)
  );
}
