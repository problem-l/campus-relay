/**
 * 视图层共享小组件：页头、卡片、按钮、路线块、筛选标签、统计条。
 * 所有内容通过 DOM API 构造，绝不拼接未转义 HTML。
 */

import { h, icon, zoneLabel, emptyState, errorPanel } from '../ui.js';
import { runtime } from '../state.js';

/** 四舍五入到两位小数 */
export function round2(value) {
  return Math.round((Number(value) + Number.EPSILON) * 100) / 100;
}

export function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

/** 页面头部：eyebrow + 标题 + 副标题 + 右侧操作区 */
export function pageHead({ eyebrow = '', title = '', subtitle = '', iconName = '', actions = null, testid = undefined } = {}) {
  const nodes = [];
  if (iconName) nodes.push(h('span', { class: 'page-icon', 'aria-hidden': 'true' }, icon(iconName, 24)));
  nodes.push(
    h(
      'div',
      { class: 'page-head-text' },
      eyebrow ? h('div', { class: 'page-eyebrow' }, eyebrow) : null,
      h('h1', { class: 'page-title' }, title),
      subtitle ? h('p', { class: 'page-subtitle' }, subtitle) : null
    )
  );
  return h(
    'header',
    { class: 'page-head', 'data-testid': testid },
    h('div', { class: 'page-head-main' }, nodes),
    actions ? h('div', { class: 'page-head-actions' }, actions) : null
  );
}

/** 区块小标题 */
export function sectionHead({ eyebrow = '', title = '', desc = '', actions = null, iconName = '', id = undefined } = {}) {
  return h(
    'div',
    { class: 'home-section-head', id },
    h(
      'div',
      {},
      eyebrow ? h('div', { class: 'page-eyebrow' }, eyebrow) : null,
      h('h2', { class: 'home-section-title' }, iconName ? icon(iconName, 20) : null, title),
      desc ? h('p', { class: 'home-section-desc' }, desc) : null
    ),
    actions ? h('div', { class: 'page-head-actions' }, actions) : null
  );
}

/** 通用卡片 */
export function card({ title = '', subtitle = '', iconName = '', actions = null, body = null, className = '', testid = undefined, flush = false } = {}) {
  return h(
    'section',
    { class: `card ${className}`.trim(), 'data-testid': testid },
    title || actions
      ? h(
          'div',
          { class: 'card-head' },
          h(
            'div',
            { class: 'card-head-main' },
            iconName ? h('span', { class: 'card-icon', 'aria-hidden': 'true' }, icon(iconName, 18)) : null,
            h(
              'div',
              {},
              title ? h('h2', { class: 'card-title' }, title) : null,
              subtitle ? h('p', { class: 'card-subtitle' }, subtitle) : null
            )
          ),
          actions ? h('div', { class: 'card-actions' }, actions) : null
        )
      : null,
    h('div', { class: `card-body${flush ? ' card-body--flush' : ''}` }, body)
  );
}

/** 按钮工厂：type=button，图标可选 */
export function btn(label, { iconName = '', variant = 'primary', testid = undefined, onClick = null, id = undefined, size = '', title = undefined, disabled = false, type = 'button', attrs = {} } = {}) {
  const classes = ['btn'];
  if (variant) classes.push(`btn-${variant}`);
  if (size) classes.push(`btn-${size}`);
  return h(
    'button',
    {
      type,
      class: classes.join(' '),
      id,
      'data-testid': testid,
      title,
      disabled: disabled || undefined,
      onclick: onClick || undefined,
      ...attrs,
    },
    iconName ? icon(iconName, size === 'sm' ? 14 : 15) : null,
    label
  );
}

/** 带加载态的自有按钮：完整保留原有子节点（含图标） */
export function setBtnBusy(button, busy, busyLabel = '处理中…') {
  if (!button) return;
  if (busy) {
    if (button.dataset.busy === '1') return;
    button.dataset.busy = '1';
    button.disabled = true;
    button.classList.add('is-busy');
    button.__idleNodes = Array.from(button.childNodes);
    button.replaceChildren(h('span', { class: 'btn-spinner', 'aria-hidden': 'true' }), document.createTextNode(busyLabel));
  } else {
    button.dataset.busy = '0';
    button.disabled = false;
    button.classList.remove('is-busy');
    if (button.__idleNodes) {
      button.replaceChildren(...button.__idleNodes);
      delete button.__idleNodes;
    }
  }
}

/** 字段标签 + 控件 + 提示 + 错误位 */
export function field({ label = '', htmlFor = undefined, required = false, control = null, hint = '', foot = null, errorEl = null, className = '', labelExtra = null } = {}) {
  return h(
    'div',
    { class: `field ${className}`.trim() },
    label
      ? h(
          'label',
          { class: 'field-label', for: htmlFor },
          label,
          required ? h('span', { class: 'req', 'aria-hidden': 'true' }, ' *') : null,
          labelExtra
        )
      : null,
    control,
    hint ? h('p', { class: 'hint' }, hint) : null,
    foot,
    errorEl
  );
}

/** 元信息小块（label 在上、value 在下） */
export function metaItem(label, value, className = '') {
  return h('div', { class: `meta-item ${className}`.trim() }, h('span', { class: 'meta-label' }, label), h('span', { class: 'meta-value' }, value));
}

/** 取件驿站 → 送达地点路线块 */
export function routeLine(order) {
  const pickupZone = zoneLabel(order.pickup_zone);
  const dropZone = zoneLabel(order.drop_zone);
  return h(
    'div',
    { class: 'route-line' },
    h(
      'div',
      { class: 'route-point' },
      h('span', { class: 'loc-dot loc-dot--pickup', 'aria-hidden': 'true' }),
      h(
        'div',
        { class: 'route-point-text' },
        h('span', { class: 'route-role' }, '取件驿站'),
        h('span', { class: 'route-name' }, order.pickup_loc_name || '—'),
        pickupZone ? h('span', { class: 'route-zone' }, pickupZone) : null
      )
    ),
    h('span', { class: 'route-arrow', 'aria-hidden': 'true' }, icon('arrow-right', 18)),
    h(
      'div',
      { class: 'route-point' },
      h('span', { class: 'loc-dot loc-dot--drop', 'aria-hidden': 'true' }),
      h(
        'div',
        { class: 'route-point-text' },
        h('span', { class: 'route-role' }, '送达地点'),
        h('span', { class: 'route-name' }, order.drop_loc_name || '—'),
        dropZone ? h('span', { class: 'route-zone' }, dropZone) : null
      )
    )
  );
}

/** 统计条：items = [{label, value, tone}] */
export function summaryStrip(items = []) {
  return h(
    'div',
    { class: 'summary-strip' },
    items.map((item) =>
      h(
        'div',
        { class: `summary-item${item.tone ? ` summary-item--${item.tone}` : ''}`, 'data-testid': item.testid },
        h('span', { class: 'summary-label' }, item.label),
        h('span', { class: 'summary-value' }, item.value)
      )
    )
  );
}

/** 筛选标签组：items = [{value, label, count}] */
export function filterTabs(items, activeValue, onSelect, testidPrefix = 'filter') {
  const wrap = h('div', { class: 'filter-tabs', role: 'tablist' });
  for (const item of items) {
    const active = item.value === activeValue;
    wrap.appendChild(
      h(
        'button',
        {
          type: 'button',
          class: `filter-tab${active ? ' is-active' : ''}`,
          role: 'tab',
          'aria-selected': active ? 'true' : 'false',
          'data-testid': `${testidPrefix}-${item.value}`,
          'data-filter': item.value,
          onclick: () => {
            if (item.value !== activeValue) onSelect(item.value);
          },
        },
        item.label,
        item.count !== undefined && item.count !== null ? h('span', { class: 'filter-count' }, String(item.count)) : null
      )
    );
  }
  return wrap;
}

/** 需要登录 / 无权限时的占位面板 */
export function authRequired(message = '请先登录后再访问该页面。', title = '需要登录') {
  return h(
    'div',
    { class: 'card' },
    h(
      'div',
      { class: 'card-body' },
      emptyState({
        iconName: 'lock',
        title,
        text: message,
        action: btn('去登录 / 切换演示身份', { iconName: 'login', variant: 'primary', testid: 'auth-required-login', onClick: () => runtime.openAuth('login') }),
      })
    )
  );
}

/** 空数据占位（带重试） */
export function emptyWithRetry({ iconName = 'inbox', title = '暂无数据', text = '', retry = null, retryLabel = '刷新' } = {}) {
  return emptyState({
    iconName,
    title,
    text,
    action: retry ? btn(retryLabel, { iconName: 'refresh', variant: 'outline', size: 'sm', onClick: retry }) : null,
  });
}

export { errorPanel };
