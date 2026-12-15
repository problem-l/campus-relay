/**
 * 通用 UI 工具：DOM 构建器（防 XSS）、图标、弹窗、Toast、格式化与状态映射。
 * 所有来自 API 的文本都通过 textContent / 文本节点写入，绝不拼接未转义的 HTML。
 */

const SVG_NS = 'http://www.w3.org/2000/svg';

/* ------------------------------------------------------------------ */
/* DOM 构建                                                            */
/* ------------------------------------------------------------------ */

function appendNodes(parent, nodes) {
  for (const node of nodes) {
    if (node === null || node === undefined || node === false) continue;
    if (Array.isArray(node)) {
      appendNodes(parent, node);
    } else if (node instanceof Node) {
      parent.appendChild(node);
    } else {
      parent.appendChild(document.createTextNode(String(node)));
    }
  }
}

const PROP_KEYS = new Set(['value', 'checked', 'disabled', 'selected', 'readOnly', 'textContent']);

/**
 * 创建 HTML 元素。props: class/style(对象或字符串)/dataset/on*(事件)/其余属性。
 * 文本子节点一律以文本方式插入，天然防 XSS。
 */
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  const deferred = {};
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class' || key === 'className') {
      el.className = value;
    } else if (key === 'style' && typeof value === 'object') {
      Object.assign(el.style, value);
    } else if (key === 'style') {
      el.setAttribute('style', String(value));
    } else if (key === 'dataset' && typeof value === 'object') {
      Object.assign(el.dataset, value);
    } else if (key.startsWith('on') && typeof value === 'function') {
      el.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (PROP_KEYS.has(key)) {
      deferred[key] = value;
    } else if (value === true) {
      el.setAttribute(key, '');
    } else {
      el.setAttribute(key, String(value));
    }
  }
  appendNodes(el, children);
  for (const [key, value] of Object.entries(deferred)) {
    if (key === 'textContent') {
      el.textContent = value;
    } else {
      el[key] = value;
    }
  }
  return el;
}

export function frag(...children) {
  const fragment = document.createDocumentFragment();
  appendNodes(fragment, children);
  return fragment;
}

export function setChildren(parent, ...children) {
  parent.replaceChildren();
  appendNodes(parent, children);
  return parent;
}

export function svgEl(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    el.setAttribute(key, String(value));
  }
  appendNodes(el, children);
  return el;
}

/* ------------------------------------------------------------------ */
/* 图标（内联 SVG，无外部字体/依赖）                                     */
/* ------------------------------------------------------------------ */

const ICONS = {
  box: [
    ['path', { d: 'M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z' }],
    ['path', { d: 'm3.3 7 8.7 5 8.7-5' }],
    ['path', { d: 'M12 22V12' }],
  ],
  zap: [['path', { d: 'M13 2 3 14h9l-1 8 10-12h-9l1-8Z' }]],
  plus: [['path', { d: 'M12 5v14M5 12h14' }]],
  list: [
    ['path', { d: 'M8 6h13M8 12h13M8 18h13' }],
    ['path', { d: 'M3.5 6h.01M3.5 12h.01M3.5 18h.01' }],
  ],
  shield: [
    ['path', { d: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z' }],
    ['path', { d: 'm9 12 2 2 4-4' }],
  ],
  star: [['path', { d: 'm12 2 3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2Z', fill: 'currentColor' }]],
  chart: [
    ['path', { d: 'M3 3v18h18' }],
    ['path', { d: 'M18 17V9M13 17V5M8 17v-3' }],
  ],
  scale: [
    ['path', { d: 'M12 3v18M5 21h14M7 6h10' }],
    ['path', { d: 'M7 6 4 12a3 3 0 0 0 6 0L7 6ZM17 6l-3 6a3 3 0 0 0 6 0l-3-6Z' }],
  ],
  sliders: [
    ['path', { d: 'M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3' }],
    ['path', { d: 'M1 14h6M9 8h6M17 16h6' }],
  ],
  users: [
    ['path', { d: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2' }],
    ['circle', { cx: 9, cy: 7, r: 4 }],
    ['path', { d: 'M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75' }],
  ],
  user: [
    ['path', { d: 'M20 21a8 8 0 0 0-16 0' }],
    ['circle', { cx: 12, cy: 8, r: 4 }],
  ],
  clock: [
    ['circle', { cx: 12, cy: 12, r: 9 }],
    ['path', { d: 'M12 7v5l3.2 2' }],
  ],
  refresh: [
    ['path', { d: 'M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8' }],
    ['path', { d: 'M21 3v5h-5' }],
    ['path', { d: 'M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16' }],
    ['path', { d: 'M3 21v-5h5' }],
  ],
  logout: [
    ['path', { d: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4' }],
    ['path', { d: 'm16 17 5-5-5-5M21 12H9' }],
  ],
  login: [
    ['path', { d: 'M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4' }],
    ['path', { d: 'm10 17 5-5-5-5M15 12H3' }],
  ],
  'alert-triangle': [
    ['path', { d: 'm21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z' }],
    ['path', { d: 'M12 9v4M12 17h.01' }],
  ],
  'alert-circle': [
    ['circle', { cx: 12, cy: 12, r: 9.5 }],
    ['path', { d: 'M12 8v5M12 16h.01' }],
  ],
  'check-circle': [
    ['circle', { cx: 12, cy: 12, r: 9.5 }],
    ['path', { d: 'm8.5 12.2 2.4 2.4 4.6-4.8' }],
  ],
  check: [['path', { d: 'm5 12.5 4.5 4.5L19 7.5' }]],
  x: [['path', { d: 'M6 6l12 12M18 6 6 18' }]],
  info: [
    ['circle', { cx: 12, cy: 12, r: 9.5 }],
    ['path', { d: 'M12 11v5M12 7.8h.01' }],
  ],
  wallet: [
    ['path', { d: 'M21 12V7H5a2 2 0 0 1 0-4h14v4' }],
    ['path', { d: 'M3 5v14a2 2 0 0 0 2 2h16v-5' }],
    ['path', { d: 'M18 12a2 2 0 0 0 0 4h4v-4Z' }],
  ],
  'map-pin': [
    ['path', { d: 'M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z' }],
    ['circle', { cx: 12, cy: 10, r: 2.8 }],
  ],
  'arrow-right': [['path', { d: 'M5 12h14m-6-6 6 6-6 6' }]],
  truck: [
    ['path', { d: 'M14 17H5a2 2 0 0 1-2-2V6a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v11Z' }],
    ['path', { d: 'M14 8h4l4 4v3a2 2 0 0 1-2 2h-1' }],
    ['circle', { cx: 7.5, cy: 17.5, r: 2 }],
    ['circle', { cx: 17.5, cy: 17.5, r: 2 }],
  ],
  lock: [
    ['rect', { x: 4, y: 11, width: 16, height: 10, rx: 2 }],
    ['path', { d: 'M8 11V7a4 4 0 0 1 8 0v4' }],
  ],
  key: [
    ['circle', { cx: 7.5, cy: 15.5, r: 4 }],
    ['path', { d: 'm10.5 12.5 8-8M15 8l2.5 2.5M18 5l2 2' }],
  ],
  copy: [
    ['rect', { x: 9, y: 9, width: 12, height: 12, rx: 2 }],
    ['path', { d: 'M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1' }],
  ],
  send: [
    ['path', { d: 'm22 2-7 20-4-9-9-4L22 2Z' }],
    ['path', { d: 'M22 2 11 13' }],
  ],
  'trending-up': [
    ['path', { d: 'M22 7 13.5 15.5 8.5 10.5 2 17' }],
    ['path', { d: 'M16 7h6v6' }],
  ],
  award: [
    ['circle', { cx: 12, cy: 8, r: 6 }],
    ['path', { d: 'M15.5 12.9 17 22l-5-3-5 3 1.5-9.1' }],
  ],
  inbox: [
    ['path', { d: 'M22 12h-6l-2 3h-4l-2-3H2' }],
    ['path', { d: 'M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11Z' }],
  ],
  cpu: [
    ['rect', { x: 6, y: 6, width: 12, height: 12, rx: 2 }],
    ['path', { d: 'M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4' }],
  ],
  route: [
    ['circle', { cx: 6, cy: 19, r: 2.5 }],
    ['circle', { cx: 18, cy: 5, r: 2.5 }],
    ['path', { d: 'M8.5 19H15a3.5 3.5 0 0 0 0-7H9a3.5 3.5 0 0 1 0-7h6.5' }],
  ],
  dot: [['circle', { cx: 12, cy: 12, r: 4 }]],
};

export function icon(name, size = 18) {
  const defs = ICONS[name] || ICONS.dot;
  const svg = svgEl('svg', {
    viewBox: '0 0 24 24',
    width: size,
    height: size,
    fill: 'none',
    stroke: 'currentColor',
    'stroke-width': '1.8',
    'stroke-linecap': 'round',
    'stroke-linejoin': 'round',
    'aria-hidden': 'true',
    focusable: 'false',
    class: 'icon',
  });
  for (const [tag, attrs] of defs) {
    svg.appendChild(svgEl(tag, attrs));
  }
  return svg;
}

/* ------------------------------------------------------------------ */
/* Toast                                                               */
/* ------------------------------------------------------------------ */

export function toast(message, type = 'info', title = '') {
  const container = document.getElementById('toast-container');
  if (!container) return () => {};
  const iconName = { success: 'check-circle', error: 'alert-circle', warning: 'alert-triangle', info: 'info' }[type] || 'info';
  let closed = false;
  const dismiss = () => {
    if (closed) return;
    closed = true;
    node.classList.remove('is-visible');
    window.setTimeout(() => node.remove(), 240);
  };
  const node = h(
    'div',
    { class: `toast toast--${type}`, role: type === 'error' ? 'alert' : 'status' },
    h('span', { class: 'toast-icon' }, icon(iconName, 18)),
    h(
      'div',
      { class: 'toast-content' },
      title ? h('div', { class: 'toast-title' }, title) : null,
      h('div', { class: 'toast-message' }, String(message == null ? '' : message))
    ),
    h('button', { type: 'button', class: 'toast-close', 'aria-label': '关闭提示', onclick: dismiss }, icon('x', 14))
  );
  container.appendChild(node);
  while (container.children.length > 4) {
    container.firstElementChild.remove();
  }
  window.requestAnimationFrame(() => node.classList.add('is-visible'));
  window.setTimeout(dismiss, type === 'error' || type === 'warning' ? 6500 : 4600);
  return dismiss;
}

export function notifyError(error, title = '操作失败') {
  if (error && error.status === 401) return;
  const message = error && error.message ? error.message : '操作失败，请稍后重试';
  toast(message, 'error', title);
}

/* ------------------------------------------------------------------ */
/* 弹窗系统（支持堆叠）                                                  */
/* ------------------------------------------------------------------ */

const modalStack = [];

function focusFirst(dialog) {
  const bodyTarget = dialog.querySelector(
    '.modal-body [data-autofocus], .modal-body input:not([disabled]), .modal-body select:not([disabled]), .modal-body textarea:not([disabled])'
  );
  const footerPrimary = dialog.querySelector('.modal-footer .btn-primary, .modal-footer .btn-teal, .modal-footer .btn-danger');
  const target = bodyTarget || footerPrimary || dialog.querySelector('.modal-close');
  if (target && typeof target.focus === 'function') {
    try {
      target.focus({ preventScroll: true });
    } catch (err) {
      target.focus();
    }
  }
}

/**
 * 打开弹窗。
 * @returns {{overlay:HTMLElement, dialog:HTMLElement, body:HTMLElement, close:Function, isOpen:Function,
 *   setHeader:Function, setContent:Function, setFooter:Function, setDismissible:Function}}
 */
export function openModal(options = {}) {
  const {
    title = '',
    subtitle = '',
    size = 'md',
    testid = '',
    dismissible = true,
    className = '',
    content = null,
    footer = null,
    onClose = null,
  } = options;

  const root = document.getElementById('modal-root');
  if (!root) return null;

  const previousFocus = document.activeElement;
  const titleEl = h('h2', { class: 'modal-title', id: `modal-title-${Date.now()}-${Math.floor(Math.random() * 1e4)}` }, title);
  const subtitleEl = h('p', { class: 'modal-subtitle' }, subtitle);
  const bodyEl = h('div', { class: 'modal-body' });
  const footerEl = h('div', { class: 'modal-footer' });

  let handle = null;

  const closeBtn = h(
    'button',
    { type: 'button', class: 'modal-close', 'aria-label': '关闭弹窗', 'data-testid': 'modal-close', onclick: () => handle && handle.close() },
    icon('x', 18)
  );

  const headerMain = h('div', { class: 'modal-headings' }, titleEl, subtitleEl);
  const header = h('div', { class: 'modal-header' }, headerMain, closeBtn);
  const dialog = h(
    'div',
    {
      class: `modal modal--${size} ${className}`.trim(),
      role: 'dialog',
      'aria-modal': 'true',
      'aria-labelledby': titleEl.id,
    },
    header,
    bodyEl,
    footerEl
  );
  if (testid) dialog.setAttribute('data-testid', testid);

  const overlay = h('div', { class: 'modal-overlay' }, dialog);
  const stackEntry = { close: () => {}, dismissible };

  const onOverlayClick = (event) => {
    if (event.target !== overlay) return;
    if (stackEntry.dismissible) handle.close();
  };
  overlay.addEventListener('mousedown', onOverlayClick);

  handle = {
    overlay,
    dialog,
    body: bodyEl,
    footer: footerEl,
    close() {
      if (!modalStack.includes(stackEntry)) return;
      const index = modalStack.indexOf(stackEntry);
      modalStack.splice(index, 1);
      overlay.remove();
      if (!modalStack.length) document.body.classList.remove('modal-open');
      if (typeof onClose === 'function') {
        try {
          onClose();
        } catch (err) {
          /* 忽略关闭回调中的异常 */
        }
      }
      if (previousFocus && previousFocus.isConnected && typeof previousFocus.focus === 'function') {
        try {
          previousFocus.focus({ preventScroll: true });
        } catch (err) {
          /* ignore */
        }
      }
    },
    isOpen() {
      return modalStack.includes(stackEntry);
    },
    setHeader(newTitle, newSubtitle) {
      if (newTitle !== undefined) {
        titleEl.textContent = newTitle;
        dialog.setAttribute('aria-label', newTitle || '对话框');
      }
      if (newSubtitle !== undefined) {
        subtitleEl.textContent = newSubtitle;
        subtitleEl.hidden = !newSubtitle;
      }
    },
    setContent(...nodes) {
      setChildren(bodyEl, ...nodes);
    },
    setFooter(...nodes) {
      setChildren(footerEl, ...nodes);
    },
    setDismissible(value) {
      stackEntry.dismissible = !!value;
    },
  };
  stackEntry.close = handle.close;
  stackEntry.dismissible = dismissible;

  if (subtitle) {
    subtitleEl.textContent = subtitle;
  } else {
    subtitleEl.hidden = true;
  }
  setChildren(bodyEl, content);
  setChildren(footerEl, footer);

  modalStack.push(stackEntry);
  root.appendChild(overlay);
  document.body.classList.add('modal-open');
  window.setTimeout(() => {
    if (handle.isOpen()) focusFirst(dialog);
  }, 40);
  return handle;
}

export function closeAllModals() {
  while (modalStack.length) {
    const top = modalStack[modalStack.length - 1];
    top.close();
  }
}

document.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return;
  const top = modalStack[modalStack.length - 1];
  if (top && top.dismissible) {
    event.preventDefault();
    top.close();
  }
});

/**
 * 确认对话框：onConfirm 可返回 Promise；抛错时保留弹窗并 Toast 错误。
 */
export function confirmDialog(options = {}) {
  const {
    title = '请确认',
    message = '',
    confirmText = '确认',
    cancelText = '取消',
    tone = 'primary',
    testid = 'confirm-modal',
    iconName = '',
  } = options;
  return new Promise((resolve) => {
    let busy = false;
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      resolve(value);
    };
    let modal = null;
    const cancelBtn = h(
      'button',
      {
        type: 'button',
        class: 'btn btn-outline',
        'data-testid': 'confirm-cancel',
        onclick: () => {
          modal.close();
        },
      },
      cancelText
    );
    const okBtn = h(
      'button',
      {
        type: 'button',
        class: `btn ${tone === 'danger' ? 'btn-danger' : tone === 'teal' ? 'btn-teal' : 'btn-primary'}`,
        'data-testid': 'confirm-ok',
        onclick: async () => {
          if (busy) return;
          busy = true;
          const original = okBtn.textContent;
          okBtn.disabled = true;
          cancelBtn.disabled = true;
          okBtn.classList.add('is-busy');
          okBtn.textContent = '处理中…';
          try {
            const result = await (typeof options.onConfirm === 'function' ? options.onConfirm() : true);
            // 先落定确认结果，再关闭弹窗：close() 会触发 onClose -> finish(false)，
            // 若先 close 再 finish(true)，Promise 将永远解析为 false。
            finish(result === undefined ? true : result);
            modal.close();
          } catch (error) {
            busy = false;
            okBtn.disabled = false;
            cancelBtn.disabled = false;
            okBtn.classList.remove('is-busy');
            okBtn.textContent = original;
            notifyError(error, '操作失败');
          }
        },
      },
      confirmText
    );
    const messageNode = h(
      'div',
      { class: 'confirm-message' },
      iconName ? h('div', { class: `confirm-icon confirm-icon--${tone}` }, icon(iconName, 22)) : null,
      typeof message === 'string' ? h('p', { class: 'confirm-text' }, message) : message
    );
    modal = openModal({
      title,
      size: 'sm',
      testid,
      dismissible: true,
      content: messageNode,
      footer: [cancelBtn, okBtn],
      onClose: () => finish(false),
    });
  });
}

/* ------------------------------------------------------------------ */
/* 格式化与枚举映射                                                     */
/* ------------------------------------------------------------------ */

export const STATUS_LABELS = {
  PENDING: '待接单',
  ACCEPTED: '已接单待取件',
  PICKED_UP: '配送中',
  DELIVERED: '已送达待核验',
  COMPLETED: '已完成',
  CANCELLED: '已取消',
  DISPUTED: '纠纷仲裁中',
  RESOLVED_REFUND: '退款结案',
  RESOLVED_RELEASE: '放款结案',
};

export const SIZE_LABELS = { SMALL: '小件', MEDIUM: '中件', LARGE: '大件', HEAVY: '重件' };
export const ZONE_LABELS = { EAST: '东区', WEST: '西区', SOUTH: '南区', NORTH: '北区' };
export const RUNNER_STATUS_LABELS = { NONE: '未申请', PENDING: '审核中', APPROVED: '已认证', REJECTED: '已驳回' };
export const APP_STATUS_LABELS = { PENDING: '待审核', APPROVED: '已通过', REJECTED: '已驳回' };
export const REASON_LABELS = { LOST: '包裹丢失', DAMAGED: '包裹破损', WRONG_ITEM: '错件/漏件', SEVERE_TIMEOUT: '严重超时' };
export const DECISION_LABELS = { FULL_REFUND: '全额退款/赔付', PARTIAL_PAYOUT: '部分赔付', REJECT_CLAIM: '驳回诉求' };
export const DISPUTE_STATUS_LABELS = { OPEN: '待裁决', RESOLVED: '已裁决' };
export const TX_TYPE_LABELS = {
  ESCROW_FREEZE: '托管冻结',
  ESCROW_REFUND: '托管退款',
  RUNNER_SETTLE: '骑手结算入账',
  PLATFORM_FEE: '平台抽成入账',
  INSURANCE_IN: '保障金入账',
  INSURANCE_PAYOUT: '保障金赔付支出',
};
export const ACCOUNT_SCOPE_LABELS = {
  escrow: '托管账户',
  user: '用户余额',
  platform: '平台抽成池',
  insurance: '保障金池',
};
export const ORDER_ACTION_LABELS = {
  create: '发单',
  cancel: '取消订单',
  grab: '抢单接单',
  abandon: '弃单',
  pickup: '确认取件',
  deliver: '确认送达',
  verify: '核验结算',
  review: '评价订单',
  delay: '申请延时',
  simulate_timeout: '模拟超时',
  open_dispute: '发起纠纷',
  reply_dispute: '骑手举证回复',
  resolve_refund: '裁决退款/赔付',
  resolve_release: '裁决放款',
};

export const ACTIVE_RUNNER_STATUSES = ['ACCEPTED', 'PICKED_UP', 'DELIVERED'];
export const ELIGIBLE_DISPUTE_STATUSES = ['ACCEPTED', 'PICKED_UP', 'DELIVERED'];
export const PICKUP_VISIBLE_STATUSES = ['ACCEPTED', 'PICKED_UP', 'DELIVERED', 'DISPUTED'];

export function statusLabel(status) {
  return STATUS_LABELS[status] || status || '未知状态';
}
export function sizeLabel(size) {
  return SIZE_LABELS[size] || size || '—';
}
export function zoneLabel(zone) {
  return ZONE_LABELS[zone] || zone || '';
}
export function runnerStatusLabel(status) {
  return RUNNER_STATUS_LABELS[status] || status || '—';
}
export function appStatusLabel(status) {
  return APP_STATUS_LABELS[status] || status || '—';
}
export function reasonTypeLabel(type) {
  return REASON_LABELS[type] || type || '—';
}
export function decisionLabel(decision) {
  return DECISION_LABELS[decision] || decision || '—';
}
export function disputeStatusLabel(status) {
  return DISPUTE_STATUS_LABELS[status] || status || '—';
}
export function txTypeLabel(type) {
  return TX_TYPE_LABELS[type] || type || '—';
}
export function accountScopeLabel(scope) {
  return ACCOUNT_SCOPE_LABELS[scope] || scope || '—';
}
export function orderActionLabel(action) {
  return ORDER_ACTION_LABELS[action] || action || '—';
}

export function creditTierFor(score) {
  const value = Number(score) || 0;
  if (value >= 90) return { tier: '优质骑手', range: '90～100', max_active_orders: 3, is_high_credit: true, rate: '2%', key: 'excellent' };
  if (value >= 80) return { tier: '正常骑手', range: '80～89', max_active_orders: 2, is_high_credit: false, rate: '5%', key: 'normal' };
  if (value >= 60) return { tier: '观察骑手', range: '60～79', max_active_orders: 1, is_high_credit: false, rate: '5%', key: 'watch' };
  return { tier: '冻结禁接', range: '0～59', max_active_orders: 0, is_high_credit: false, rate: '—', key: 'frozen' };
}

export function fmtMoney(value) {
  const num = Number(value);
  if (value === null || value === undefined || value === '' || Number.isNaN(num)) return '—';
  const sign = num < 0 ? '-' : '';
  return `${sign}¥${Math.abs(num).toFixed(2)}`;
}

export function fmtMoneySigned(value) {
  const num = Number(value);
  if (value === null || value === undefined || value === '' || Number.isNaN(num)) return '—';
  if (num > 0) return `+¥${num.toFixed(2)}`;
  if (num < 0) return `-¥${Math.abs(num).toFixed(2)}`;
  return '¥0.00';
}

export function fmtNumber(value, digits = 0) {
  const num = Number(value);
  if (value === null || value === undefined || Number.isNaN(num)) return '0';
  return num.toFixed(digits);
}

export function fmtPercent(value, digits = 1) {
  const num = Number(value);
  if (value === null || value === undefined || Number.isNaN(num)) return '0.0';
  return num.toFixed(digits);
}

export function parseDate(value) {
  if (!value) return null;
  if (value instanceof Date) return value;
  const match = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/.exec(String(value).trim());
  if (match) {
    return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), Number(match[4]), Number(match[5]), Number(match[6] || 0));
  }
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function fmtDateTime(value) {
  return value ? String(value) : '—';
}

export function fmtDateShort(value) {
  if (!value) return '—';
  const str = String(value);
  const match = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(str);
  if (match) return `${match[2]}-${match[3]} ${match[4]}:${match[5]}`;
  return str;
}

export function fmtTime(value) {
  if (!value) return '—';
  const match = /[ T](\d{2}:\d{2})/.exec(String(value));
  return match ? match[1] : String(value);
}

/** 返回 { minutes, text, overdue }：距截止时间的剩余/超时分钟数。 */
export function deadlineState(deadline) {
  const date = parseDate(deadline);
  if (!date) return { minutes: null, text: '—', overdue: false };
  const diffMs = date.getTime() - Date.now();
  if (diffMs >= 0) {
    const mins = Math.ceil(diffMs / 60000);
    const text = mins >= 120 ? `剩余 ${Math.floor(mins / 60)} 小时 ${mins % 60} 分钟` : `剩余 ${mins} 分钟`;
    return { minutes: mins, text, overdue: false };
  }
  const over = Math.max(1, Math.ceil(-diffMs / 60000));
  const text = over >= 120 ? `已超时 ${Math.floor(over / 60)} 小时 ${over % 60} 分钟` : `已超时 ${over} 分钟`;
  return { minutes: -over, text, overdue: true };
}

export function clockNow() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
}

/* ------------------------------------------------------------------ */
/* 小组件                                                              */
/* ------------------------------------------------------------------ */

export function badge(text, variant = 'neutral', extraClass = '') {
  return h('span', { class: `badge badge--${variant} ${extraClass}`.trim() }, text);
}

export function tag(text, variant = 'neutral') {
  return h('span', { class: `tag tag--${variant}` }, text);
}

export function statusBadge(status) {
  return h('span', { class: `status-badge status-${status}` }, statusLabel(status));
}

export function timeoutBadge(text = '超时预警') {
  return h('span', { class: 'timeout-badge' }, h('span', { class: 'timeout-badge-dot', 'aria-hidden': 'true' }), text);
}

export function runnerBadge(status) {
  const label = runnerStatusLabel(status);
  const cls = status === 'APPROVED' ? 'approved' : status === 'PENDING' ? 'pending' : status === 'REJECTED' ? 'rejected' : 'none';
  return h('span', { class: `runner-badge runner-badge--${cls}` }, label);
}

export function appStatusBadge(status) {
  return h('span', { class: `status-badge app-status-${status}` }, appStatusLabel(status));
}

export function creditTierBadge(score, extraClass = '') {
  const info = creditTierFor(score);
  return h('span', { class: `tier-badge tier-badge--${info.key} ${extraClass}`.trim() }, `${info.tier} · ${score} 分`);
}

export function deltaBadge(delta) {
  const num = Number(delta) || 0;
  const cls = num > 0 ? 'plus' : num < 0 ? 'minus' : 'zero';
  return h('span', { class: `delta-badge delta-badge--${cls}` }, num > 0 ? `+${num}` : String(num));
}

export function stars(rating, size = 14) {
  const value = Math.round(Number(rating) || 0);
  const wrap = h('span', { class: 'stars', 'aria-label': `${value} 星` });
  for (let i = 1; i <= 5; i += 1) {
    const star = icon('star', size);
    star.classList.add('star-icon');
    if (i > value) star.classList.add('star-icon--off');
    wrap.appendChild(star);
  }
  return wrap;
}

export function reasonChips(reasons) {
  const list = Array.isArray(reasons) ? reasons : [];
  if (!list.length) return h('div', { class: 'reason-chips' }, h('span', { class: 'reason-chip reason-chip--none' }, '暂未命中顺路维度'));
  return h(
    'div',
    { class: 'reason-chips', 'data-testid': 'match-reasons' },
    list.map((reason) => {
      let variant = 'default';
      if (reason.includes('驿站')) variant = 'station';
      else if (reason.includes('楼栋')) variant = 'drop';
      else if (reason.includes('片区')) variant = 'zone';
      else if (reason.includes('时窗')) variant = 'window';
      return h('span', { class: `reason-chip reason-chip--${variant}` }, reason);
    })
  );
}

/** 半透明平铺动态水印：当前登录用户的 学号 + 姓名，不可选中、不拦截鼠标事件。 */
export function watermarkLayer(user, testid = 'watermark-inline') {
  const studentNo = user && user.student_no ? user.student_no : 'guest';
  const name = user && user.name ? user.name : '';
  const text = `${studentNo} ${name}`.trim();
  const tiles = [];
  for (let i = 0; i < 40; i += 1) {
    tiles.push(h('span', {}, text));
  }
  return h(
    'div',
    {
      class: 'watermark-layer',
      'data-testid': testid,
      'aria-hidden': 'true',
      'data-watermark-text': text,
    },
    tiles
  );
}

export function viewLoading(text = '正在加载…') {
  return h(
    'div',
    { class: 'view-loading', role: 'status', 'aria-live': 'polite' },
    h('span', { class: 'spinner spinner--lg', 'aria-hidden': 'true' }),
    h('p', {}, text)
  );
}

export function skeletonCards(count = 3) {
  const items = [];
  for (let i = 0; i < count; i += 1) {
    items.push(
      h(
        'div',
        { class: 'skeleton-card' },
        h('div', { class: 'skeleton skeleton--title' }),
        h('div', { class: 'skeleton skeleton--line' }),
        h('div', { class: 'skeleton skeleton--line skeleton--short' })
      )
    );
  }
  return h('div', { class: 'skeleton-grid' }, items);
}

export function emptyState({ iconName = 'inbox', title = '暂无数据', text = '', action = null } = {}) {
  return h(
    'div',
    { class: 'empty-state' },
    h('div', { class: 'empty-icon' }, icon(iconName, 26)),
    h('div', { class: 'empty-title' }, title),
    text ? h('p', { class: 'empty-text' }, text) : null,
    action ? h('div', { class: 'empty-action' }, action) : null
  );
}

export function errorPanel(message, onRetry = null, title = '加载失败') {
  return h(
    'div',
    { class: 'error-panel', role: 'alert' },
    h('div', { class: 'error-panel-icon' }, icon('alert-triangle', 24)),
    h('div', { class: 'error-panel-main' }, h('div', { class: 'error-panel-title' }, title), h('p', { class: 'error-panel-text' }, message || '请稍后重试')),
    onRetry ? h('button', { type: 'button', class: 'btn btn-outline btn-sm', onclick: onRetry }, icon('refresh', 14), '重试') : null
  );
}

export function spinnerEl(size = 16) {
  const span = h('span', { class: 'spinner', 'aria-hidden': 'true' });
  if (size !== 16) span.style.width = `${size}px`;
  if (size !== 16) span.style.height = `${size}px`;
  return span;
}

/** 按钮加载态管理：返回 restore 函数 */
export function setButtonBusy(button, busy, busyText = '') {
  if (!button) return () => {};
  if (busy) {
    button.dataset.originalText = button.textContent;
    button.disabled = true;
    button.classList.add('is-busy');
    if (busyText) button.textContent = busyText;
  } else {
    button.disabled = false;
    button.classList.remove('is-busy');
    if (button.dataset.originalText) {
      button.textContent = button.dataset.originalText;
      delete button.dataset.originalText;
    }
  }
}

/** 估算某时间点距现在的剩余分钟文案（用于表单的预计截止时间） */
export function minutesFromNowText(minutes) {
  const target = new Date(Date.now() + Number(minutes || 0) * 60000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(target.getHours())}:${pad(target.getMinutes())}`;
}
