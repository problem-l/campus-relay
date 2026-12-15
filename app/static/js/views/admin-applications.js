/**
 * 管理员 · 骑手资质审核（shot_02）：
 * 状态过滤 ?status=，PENDING 优先、低信用标签，通过 / 驳回（可填理由）。
 */

import { api } from '../api.js';
import { state, runtime } from '../state.js';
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
  fmtDateShort,
  fmtDateTime,
  creditTierBadge,
  badge,
  appStatusBadge,
  runnerStatusLabel,
} from '../ui.js';
import { pageHead, field, btn, setBtnBusy, filterTabs, authRequired } from './common.js';

const STATUS_FILTERS = [
  { value: 'ALL', label: '全部' },
  { value: 'PENDING', label: '待审核' },
  { value: 'APPROVED', label: '已通过' },
  { value: 'REJECTED', label: '已驳回' },
];

function countByStatus(list) {
  const counts = { ALL: list.length, PENDING: 0, APPROVED: 0, REJECTED: 0 };
  for (const app of list) {
    if (counts[app.status] != null) counts[app.status] += 1;
  }
  return counts;
}

function buildMeta(label, value) {
  return h('div', { class: 'meta-item' }, h('span', { class: 'meta-label' }, label), h('span', { class: 'meta-value' }, value));
}

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M1 · 管理员审核', title: '骑手资质审核', iconName: 'users' }),
      authRequired('请先使用平台管理员账号登录。')
    );
    return;
  }
  if (user.role !== 'admin') {
    container.replaceChildren(
      pageHead({ eyebrow: 'M1 · 管理员审核', title: '骑手资质审核', iconName: 'users' }),
      emptyState({
        iconName: 'lock',
        title: '仅平台管理员可访问审核页',
        text: '普通用户与认证骑手无法查看或处理骑手实名申请；请切换为管理员演示身份 admin01。',
        action: btn('切换为平台管理员（admin01）', { iconName: 'refresh', variant: 'primary', onClick: () => runtime.demoSwitch('admin01') }),
      })
    );
    return;
  }

  const head = pageHead({
    eyebrow: 'M1 · 实名认证与后台审核',
    title: '骑手资质审核',
    subtitle: '处理普通用户提交的校园骑手实名申请：待审核（PENDING）优先展示，通过后立即获得抢单资格，驳回可填写理由供申请人修改后重新提交。',
    iconName: 'users',
    actions: [
      btn('我的信用页', { iconName: 'shield', variant: 'outline', size: 'sm', testid: 'admin-open-credit', onClick: () => runtime.navigate('credit') }),
      btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'applications-refresh', onClick: () => runtime.refreshView() }),
    ],
  });

  const tabsHost = h('div');
  const metaHost = h('span', { class: 'list-count', 'data-testid': 'applications-count' }, '');
  const listHost = h('div', { class: 'applications-list', 'data-testid': 'applications-list' });

  const ruleBar = h(
    'div',
    { class: 'alert alert--info alert--compact' },
    icon('info', 16),
    h(
      'div',
      {},
      '审核口径：列表 PENDING 优先、其后按申请 ID 倒序；通过后用户 runner_status 变为 APPROVED，驳回后变为 REJECTED；重复审核将被后端拒绝（409）。信用分低于 60 的申请人会标记「低信用」，通过后也暂不可抢单。'
    )
  );

  container.replaceChildren(
    head,
    ruleBar,
    h('div', { class: 'list-toolbar' }, tabsHost, metaHost),
    listHost
  );

  let currentFilter = 'ALL';
  let counts = null;
  let applications = [];
  let loadSeq = 0;

  function renderTabs() {
    const items = STATUS_FILTERS.map((f) => ({
      value: f.value,
      label: f.label,
      count: counts ? counts[f.value] : null,
    }));
    tabsHost.replaceChildren(
      filterTabs(
        items,
        currentFilter,
        (value) => {
          currentFilter = value;
          load(value);
        },
        'application-filter'
      )
    );
  }

  async function refreshCounts() {
    try {
      const all = await api('/api/admin/runner-applications');
      counts = countByStatus(Array.isArray(all) ? all : []);
      renderTabs();
    } catch (error) {
      /* 计数刷新失败不影响主列表 */
    }
  }

  function openRejectModal(app) {
    const reasonInput = h('textarea', {
      class: 'textarea',
      id: 'reject-reason-input',
      'data-testid': 'reject-reason-input',
      rows: 3,
      maxlength: 200,
      placeholder: '选填：说明驳回原因，便于申请人修改后重新提交（留空时后端使用默认驳回理由）',
    });
    const quickReasons = ['证件信息不清晰', '申请说明不足', '暂不符合骑手条件'];
    const quick = h(
      'div',
      { class: 'reject-quick' },
      quickReasons.map((text) =>
        h(
          'button',
          {
            type: 'button',
            class: 'tag tag--button',
            onclick: () => {
              reasonInput.value = text;
              reasonInput.focus();
            },
          },
          `+ ${text}`
        )
      )
    );
    const errorEl = h('div', { class: 'field-error', hidden: true, 'data-testid': 'reject-error', role: 'alert' });
    const submitBtn = btn('确认驳回', { iconName: 'x', variant: 'danger', testid: 'reject-confirm' });
    let modal = null;
    modal = openModal({
      title: '驳回骑手申请',
      subtitle: `${app.user_name || '—'}（${app.student_no || '—'}） · 申请 #${app.id}`,
      size: 'md',
      testid: 'reject-application-modal',
      content: h(
        'div',
        { class: 'form-stack' },
        h(
          'div',
          { class: 'dispute-brief' },
          h('div', { class: 'dispute-brief-row' }, h('span', { class: 'info-label' }, '实名姓名'), app.real_name || '—'),
          h('div', { class: 'dispute-brief-row' }, h('span', { class: 'info-label' }, '脱敏证件/校园卡号'), app.id_card_masked || '—'),
          h('div', { class: 'dispute-brief-row' }, h('span', { class: 'info-label' }, '当前信用'), creditTierBadge(app.credit_score)),
          app.apply_note ? h('div', { class: 'statement' }, h('div', { class: 'statement-label' }, '申请说明'), h('p', { class: 'statement-text' }, app.apply_note)) : null
        ),
        field({
          label: '驳回理由（选填）',
          htmlFor: 'reject-reason-input',
          required: false,
          control: [reasonInput, quick],
          hint: '驳回后申请人可修改资料重新提交；驳回理由会展示在申请记录中。',
          errorEl,
        })
      ),
      footer: [
        btn('取消', { variant: 'outline', onClick: () => modal.close() }),
        submitBtn,
      ],
    });
    if (!modal) return;

    submitBtn.addEventListener('click', async () => {
      if (submitBtn.dataset.busy === '1') return;
      setBtnBusy(submitBtn, true, '提交中…');
      const reason = reasonInput.value.trim();
      const body = { decision: 'REJECTED' };
      if (reason) body.reject_reason = reason;
      try {
        await api(`/api/admin/runner-applications/${app.id}/review`, { method: 'POST', body });
        toast(`已驳回 ${app.user_name || '该用户'} 的骑手申请`, 'success', '审核已驳回');
        modal.close();
        await refreshCounts();
        await load(currentFilter);
      } catch (error) {
        setBtnBusy(submitBtn, false);
        if (error.status !== 401) {
          errorEl.textContent = error.message || '驳回失败，请重试';
          errorEl.hidden = false;
          notifyError(error, '驳回失败');
        }
      }
    });
  }

  function approveApplication(app) {
    confirmDialog({
      title: '通过骑手实名审核',
      message: `确认通过 ${app.user_name || '—'}（${app.student_no || '—'}）的校园骑手实名认证？通过后该用户立即成为认证骑手，可进入顺路大厅抢单。`,
      confirmText: '确认通过',
      cancelText: '取消',
      tone: 'teal',
      testid: 'approve-confirm-modal',
      iconName: 'check-circle',
      onConfirm: async () => {
        await api(`/api/admin/runner-applications/${app.id}/review`, { method: 'POST', body: { decision: 'APPROVED' } });
        toast(`已通过 ${app.user_name || '该用户'} 的骑手申请，其账号已升级为认证骑手`, 'success', '审核通过');
        await refreshCounts();
        await load(currentFilter);
      },
    });
  }

  function buildCard(app) {
    const lowCredit = Number(app.credit_score) < 60;
    const pending = app.status === 'PENDING';
    return h(
      'article',
      {
        class: 'application-card',
        'data-testid': 'application-card',
        'data-application-id': String(app.id),
        'data-status': app.status,
        'data-student-no': app.student_no || '',
      },
      h(
        'div',
        { class: 'application-head' },
        h(
          'div',
          { class: 'application-user' },
          h('span', { class: 'avatar avatar--teal', 'aria-hidden': 'true' }, String(app.user_name || '?').slice(0, 1)),
          h(
            'div',
            {},
            h('div', { class: 'application-name' }, app.user_name || '—', h('span', { class: 'application-stuno mono' }, app.student_no || '—')),
            h('div', { class: 'application-sub' }, `申请 #${app.id} · 提交于 ${fmtDateShort(app.created_at)} · 当前信用 ${app.credit_score != null ? app.credit_score : '—'} 分 · 骑手状态 ${runnerStatusLabel(app.runner_status)}`)
          )
        ),
        h(
          'div',
          { class: 'badge-row' },
          lowCredit ? badge('低信用 · 冻结禁接', 'low') : null,
          creditTierBadge(app.credit_score),
          appStatusBadge(app.status)
        )
      ),
      h(
        'div',
        { class: 'application-grid' },
        buildMeta('实名姓名', app.real_name || '—'),
        buildMeta('脱敏证件 / 校园卡号', h('span', { class: 'mono' }, app.id_card_masked || '—')),
        buildMeta('申请时间', fmtDateTime(app.created_at)),
        buildMeta('当前骑手状态', runnerStatusLabel(app.runner_status))
      ),
      app.apply_note ? h('div', { class: 'application-note' }, h('span', { class: 'note-label' }, '申请说明'), h('p', {}, app.apply_note)) : null,
      app.status !== 'PENDING'
        ? h(
            'div',
            { class: 'application-result' },
            h('span', {}, icon('check-circle', 14), h('strong', {}, '审核人：'), app.reviewed_by_name || '管理员'),
            app.reviewed_at ? h('span', {}, h('strong', {}, '审核时间：'), fmtDateTime(app.reviewed_at)) : null,
            app.status === 'REJECTED' && app.reject_reason
              ? h('span', {}, h('strong', {}, '驳回理由：'), app.reject_reason)
              : null
          )
        : null,
      pending
        ? h(
            'div',
            { class: 'application-actions' },
            btn('通过', {
              iconName: 'check-circle',
              variant: 'teal',
              size: 'sm',
              testid: 'approve-application',
              attrs: { 'data-application-id': String(app.id) },
              onClick: () => approveApplication(app),
            }),
            btn('驳回', {
              iconName: 'x',
              variant: 'outline',
              size: 'sm',
              testid: 'reject-application',
              attrs: { 'data-application-id': String(app.id) },
              onClick: () => openRejectModal(app),
            }),
            h('span', { class: 'hint' }, '待审核申请 · 通过后立即生效')
          )
        : null
    );
  }

  function renderList() {
    const label = (STATUS_FILTERS.find((f) => f.value === currentFilter) || STATUS_FILTERS[0]).label;
    metaHost.textContent = `当前筛选：${label} · 共 ${applications.length} 条`;
    if (!applications.length) {
      listHost.replaceChildren(
        emptyState({
          iconName: 'users',
          title: currentFilter === 'PENDING' ? '没有待审核的骑手申请' : '暂无骑手申请记录',
          text:
            currentFilter === 'PENDING'
              ? '所有骑手实名申请均已处理完毕；可切换「全部」查看历史审核记录。'
              : '当普通用户（如 stu_li）在「信用与认证」提交骑手实名申请后，会出现在这里等待审核。',
          action: btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', onClick: () => load(currentFilter) }),
        })
      );
      return;
    }
    listHost.replaceChildren(...applications.map((app) => buildCard(app)));
  }

  async function load(filter) {
    const seq = ++loadSeq;
    currentFilter = filter;
    renderTabs();
    metaHost.textContent = '';
    listHost.replaceChildren(viewLoading('正在加载骑手申请…'));
    try {
      const query = filter === 'ALL' ? '' : `?status=${encodeURIComponent(filter)}`;
      const data = await api(`/api/admin/runner-applications${query}`);
      if (seq !== loadSeq || !container.isConnected) return;
      applications = Array.isArray(data) ? data : [];
      if (filter === 'ALL') counts = countByStatus(applications);
      renderTabs();
      renderList();
    } catch (error) {
      if (seq !== loadSeq || !container.isConnected || error.status === 401) return;
      listHost.replaceChildren(errorPanel(error.message || '骑手申请加载失败', () => load(filter), '加载失败'));
    }
  }

  renderTabs();
  await load('ALL');
}
