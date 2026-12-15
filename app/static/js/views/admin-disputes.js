/**
 * 管理员 · 纠纷仲裁（shot_08）+ 演示控制「模拟超时」（shot_07）。
 * 工单列表展示理由、举证、骑手回复、订单金额与低信用发起方标签；
 * OPEN 工单可打开裁决弹窗（三账资金 / 信用预览）。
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
  fmtDateTime,
  statusLabel,
  reasonTypeLabel,
  decisionLabel,
  tag,
  badge,
} from '../ui.js';
import { openDisputeResolveModal, openOrderDetail } from '../order-actions.js';
import { pageHead, btn, filterTabs, setBtnBusy, metaItem, authRequired } from './common.js';

const DISPUTE_FILTERS = [
  { value: 'ALL', label: '全部' },
  { value: 'OPEN', label: '待裁决' },
  { value: 'RESOLVED', label: '已裁决' },
];

function countByStatus(list) {
  return {
    ALL: list.length,
    OPEN: list.filter((d) => d.status === 'OPEN').length,
    RESOLVED: list.filter((d) => d.status === 'RESOLVED').length,
  };
}

function buildDisputeCard(dispute) {
  const open = dispute.status === 'OPEN';
  return h(
    'article',
    {
      class: `dispute-card${open ? ' dispute-card--open' : ''}`,
      'data-testid': 'dispute-card',
      'data-dispute-id': String(dispute.id),
      'data-status': dispute.status,
      'data-order-id': String(dispute.order_id ?? ''),
    },
    h(
      'div',
      { class: 'dispute-head' },
      h(
        'div',
        { class: 'dispute-id' },
        h('span', { class: 'dispute-no mono' }, `工单 #${dispute.id} · 订单 ${dispute.order_no || `#${dispute.order_id}`}`),
        h('span', { class: 'dispute-created' }, `发起于 ${fmtDateShort(dispute.created_at)} · 订单状态 ${statusLabel(dispute.order_status)}`)
      ),
      h(
        'div',
        { class: 'badge-row' },
        dispute.low_credit_claimant ? badge('低信用发起方', 'low') : null,
        h('span', { class: `status-badge ${open ? 'status-DISPUTED' : 'status-COMPLETED'}` }, open ? '待裁决 OPEN' : '已裁决 RESOLVED'),
        tag(reasonTypeLabel(dispute.reason_type), 'danger')
      )
    ),
    h(
      'div',
      { class: 'dispute-parties' },
      metaItem('发单人（索赔方）', `${dispute.claimant_name || '—'}（信用 ${dispute.claimant_credit_score != null ? dispute.claimant_credit_score : '—'} 分）`),
      metaItem('中标骑手（被索赔方）', dispute.runner_name || '—'),
      metaItem('订单金额 T', h('strong', { class: 'money-strong' }, fmtMoney(dispute.total_fee))),
      metaItem('订单号', h('span', { class: 'mono' }, dispute.order_no || `#${dispute.order_id}`))
    ),
    h(
      'div',
      { class: 'dispute-statements' },
      h(
        'div',
        { class: 'statement' },
        h('div', { class: 'statement-label' }, icon('user', 13), ' 发单人陈述与举证'),
        h('p', { class: 'statement-text' }, dispute.evidence_text || '—')
      ),
      h(
        'div',
        { class: 'statement statement--reply' },
        h('div', { class: 'statement-label' }, icon('truck', 13), ' 骑手抗辩与举证'),
        h('p', { class: `statement-text${dispute.runner_reply ? '' : ' statement-text--empty'}` }, dispute.runner_reply || '骑手尚未回复')
      )
    ),
    !open
      ? h(
          'div',
          { class: 'dispute-decision', 'data-testid': 'dispute-decision' },
          icon('check-circle', 15),
          h(
            'span',
            {},
            `裁决：${decisionLabel(dispute.decision)} · 发单人获赔 ${fmtMoney(dispute.payout_amount)} · 裁决人 ${dispute.resolved_by_name || '管理员'} · ${fmtDateTime(dispute.resolved_at)}`
          )
        )
      : null,
    h(
      'div',
      { class: 'dispute-actions' },
      open
        ? btn('裁决', {
            iconName: 'scale',
            variant: 'primary',
            testid: 'resolve-dispute',
            attrs: { 'data-dispute-id': String(dispute.id) },
            onClick: () => {
              openDisputeResolveModal(dispute, {
                onMutation: async () => {
                  await runtime.afterChange();
                },
              });
            },
          })
        : null,
      btn('查看订单详情', {
        iconName: 'list',
        variant: 'outline',
        size: open ? 'sm' : '',
        testid: 'dispute-view-order',
        attrs: { 'data-order-id': String(dispute.order_id ?? '') },
        onClick: () => openOrderDetail(dispute.order_id),
      }),
      h('span', { class: 'hint' }, open ? '提交裁决后资金分账、信用变动与取件码销毁在同一事务生效' : '已结案工单不可重复裁决（后端返回 409）')
    )
  );
}

function buildSimPanel() {
  const input = h('input', {
    type: 'number',
    class: 'input',
    id: 'simulate-order-id',
    'data-testid': 'simulate-timeout-input',
    min: '1',
    step: '1',
    inputmode: 'numeric',
    placeholder: '在途订单 ID，如 10',
    'aria-label': '要模拟超时的订单 ID',
  });
  const result = h('div', { class: 'sim-result', 'data-testid': 'simulate-timeout-result', hidden: true, role: 'status' });
  const button = btn('模拟超时', { iconName: 'zap', variant: 'demo', testid: 'simulate-timeout-submit' });

  const run = async () => {
    if (button.dataset.busy === '1') return;
    const raw = input.value.trim();
    const id = Number(raw);
    if (!raw || !Number.isInteger(id) || id <= 0) {
      result.hidden = false;
      result.className = 'sim-result sim-result--error';
      result.textContent = '请输入正整数订单 ID。';
      input.focus();
      return;
    }
    setBtnBusy(button, true, '处理中…');
    try {
      const data = await api(`/api/demo/orders/${id}/simulate-timeout`, { method: 'POST', auth: false });
      result.hidden = false;
      result.className = 'sim-result';
      result.textContent = `订单 #${data.order_id} 已模拟超时：状态保留「${statusLabel(data.status)}」，截止时间拨回至 ${fmtDateTime(data.deadline_at)}，is_timeout = ${data.is_timeout ? 'true' : 'false'}。`;
      toast(`订单 #${data.order_id} 已模拟超时：is_timeout = true，状态仍保留「${statusLabel(data.status)}」`, 'warning', '模拟超时成功');
    } catch (error) {
      if (error.status !== 401) {
        result.hidden = false;
        result.className = 'sim-result sim-result--error';
        result.textContent = error.message || '模拟超时失败，请确认订单处于 ACCEPTED / PICKED_UP / DELIVERED 状态。';
        notifyError(error, '模拟超时失败');
      }
    } finally {
      setBtnBusy(button, false);
    }
  };
  button.addEventListener('click', run);
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      run();
    }
  });

  return h(
    'div',
    { class: 'sim-panel', 'data-testid': 'simulate-timeout-panel' },
    h(
      'div',
      { class: 'sim-main' },
      h('span', { class: 'sim-icon', 'aria-hidden': 'true' }, icon('zap', 18)),
      h(
        'div',
        {},
        h('div', { class: 'sim-title' }, '演示控制 · 模拟超时（shot_07 异常订单）'),
        h('div', { class: 'sim-text' }, '输入处于 ACCEPTED / PICKED_UP / DELIVERED 状态的订单 ID，把送达截止时间拨回 10 分钟前：is_timeout 变为 true、订单状态保留，用于演示超时预警标红与单次延时。认证骑手也可在「我的接单」卡片上直接点击「演示·模拟超时」。')
      )
    ),
    h('div', { class: 'sim-form' }, input, button, result)
  );
}

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M4 · 管理员仲裁', title: '纠纷仲裁', iconName: 'scale' }),
      authRequired('请先使用平台管理员账号登录。')
    );
    return;
  }
  if (user.role !== 'admin') {
    container.replaceChildren(
      pageHead({ eyebrow: 'M4 · 管理员仲裁', title: '纠纷仲裁', iconName: 'scale' }),
      emptyState({
        iconName: 'lock',
        title: '仅平台管理员可访问纠纷仲裁页',
        text: '普通用户与认证骑手只能查看与自己相关的纠纷工单；请切换为管理员演示身份 admin01。',
        action: btn('切换为平台管理员（admin01）', { iconName: 'refresh', variant: 'primary', onClick: () => runtime.demoSwitch('admin01') }),
      })
    );
    return;
  }

  const head = pageHead({
    eyebrow: 'M4 · 异常处理与纠纷仲裁',
    title: '纠纷仲裁',
    subtitle: '查看发单人举证与骑手抗辩，对 OPEN 工单进行裁决：全额退款 / 部分赔付 / 驳回诉求三档决策，提交前实时预览三账资金流向与信用分变动。',
    iconName: 'scale',
    actions: [btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'disputes-refresh', onClick: () => runtime.refreshView() })],
  });

  const tabsHost = h('div');
  const metaHost = h('span', { class: 'list-count', 'data-testid': 'disputes-count' }, '');
  const listHost = h('div', { class: 'disputes-list', 'data-testid': 'disputes-list' });

  container.replaceChildren(
    head,
    buildSimPanel(),
    h('div', { class: 'list-toolbar' }, tabsHost, metaHost),
    listHost
  );

  let currentFilter = 'ALL';
  let counts = { ALL: 0, OPEN: 0, RESOLVED: 0 };
  let disputes = [];

  function renderTabs() {
    tabsHost.replaceChildren(
      filterTabs(
        DISPUTE_FILTERS.map((f) => ({ value: f.value, label: f.label, count: counts[f.value] })),
        currentFilter,
        (value) => {
          currentFilter = value;
          renderList();
        },
        'dispute-filter'
      )
    );
  }

  function renderList() {
    const filtered = disputes.filter((d) => (currentFilter === 'ALL' ? true : d.status === currentFilter));
    const label = (DISPUTE_FILTERS.find((f) => f.value === currentFilter) || DISPUTE_FILTERS[0]).label;
    metaHost.textContent = `当前筛选：${label} · 共 ${filtered.length} 条 · 涉及订单金额 ${fmtMoney(filtered.reduce((sum, d) => sum + (Number(d.total_fee) || 0), 0))}`;
    renderTabs();
    if (!filtered.length) {
      listHost.replaceChildren(
        emptyState({
          iconName: 'scale',
          title: currentFilter === 'OPEN' ? '没有待裁决的纠纷工单' : '暂无纠纷工单',
          text:
            currentFilter === 'OPEN'
              ? '所有纠纷均已结案；可切换「全部」查看历史裁决记录。'
              : '当发单人在「我的订单」对履约中的订单发起纠纷后，工单会出现在这里等待管理员裁决。',
        })
      );
      return;
    }
    listHost.replaceChildren(...filtered.map((d) => buildDisputeCard(d)));
  }

  listHost.replaceChildren(viewLoading('正在加载纠纷工单…'));
  try {
    const data = await api('/api/disputes');
    if (!container.isConnected) return;
    disputes = (Array.isArray(data) ? data : []).slice().sort((a, b) => {
      const openDiff = (a.status === 'OPEN' ? 0 : 1) - (b.status === 'OPEN' ? 0 : 1);
      if (openDiff !== 0) return openDiff;
      return String(b.created_at || '').localeCompare(String(a.created_at || ''));
    });
    counts = countByStatus(disputes);
    renderList();
  } catch (error) {
    if (!container.isConnected || error.status === 401) return;
    listHost.replaceChildren(errorPanel(error.message || '纠纷工单加载失败', () => runtime.refreshView(), '加载失败'));
  }
}
