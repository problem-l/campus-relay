/**
 * 校顺达 CampusRelay 单页应用主入口。
 * 负责：启动引导、参考数据与登录态恢复、hash 路由与角色守卫、
 * 顶部演示身份切换 / 重置 / 登录注册弹窗、全局 401 处理、运行时钩子注入。
 * 视图模块位于 ./views/，仅通过 state.js 的 runtime 回调与主入口交互。
 */

import { api, getToken, setToken, clearToken, setUnauthorizedHandler, errorText } from './api.js';
import { state, runtime, roleLabel, shortRoleLabel, navItems, allowedRoutes, homeRoute, isApprovedRunner } from './state.js';
import {
  h,
  icon,
  toast,
  notifyError,
  openModal,
  closeAllModals,
  confirmDialog,
  errorPanel,
  fmtMoney,
} from './ui.js';
import { setBtnBusy } from './views/common.js';
import * as viewHome from './views/home.js';
import * as viewCreateOrder from './views/create-order.js';
import * as viewMyOrders from './views/my-orders.js';
import * as viewCredit from './views/credit.js';
import * as viewDashboard from './views/dashboard.js';
import * as viewLobby from './views/lobby.js';
import * as viewRunnerOrders from './views/runner-orders.js';
import * as viewAdminApplications from './views/admin-applications.js';
import * as viewAdminDisputes from './views/admin-disputes.js';
import * as viewPricingRules from './views/pricing-rules.js';
import * as viewAdminLedger from './views/admin-ledger.js';

const VIEWS = {
  home: viewHome,
  'create-order': viewCreateOrder,
  'my-orders': viewMyOrders,
  credit: viewCredit,
  dashboard: viewDashboard,
  lobby: viewLobby,
  'runner-orders': viewRunnerOrders,
  'admin-applications': viewAdminApplications,
  'admin-disputes': viewAdminDisputes,
  'pricing-rules': viewPricingRules,
  'admin-ledger': viewAdminLedger,
};

let authPromptEnabled = false;
let suppressUnauthorized = false;
let lastAuthPromptAt = 0;
let pendingRoute = null;
let authModal = null;
let switchingDemo = false;

/* ------------------------------------------------------------------ */
/* 工具与路由                                                           */
/* ------------------------------------------------------------------ */

function parseHash() {
  const raw = window.location.hash || '';
  if (!raw.startsWith('#/')) return 'home';
  const clean = raw.slice(2).split('?')[0].replace(/\/+$/, '');
  return clean || 'home';
}

function isRouteAllowed(route, user = state.user) {
  // 「信用与认证」是 /api/users/me/* 自助页面：任何已登录角色（含管理员）都可查看自己的信用页；
  // 其余路由严格遵循 state.js 的 allowedRoutes（导航项即权限集合）。
  if (route === 'credit') return !!user;
  return allowedRoutes(user).includes(route);
}

function updateShell() {
  renderDemoPicker();
  renderTopbarUser();
  renderTopbarActions();
  renderNav();
  updateTimeoutIndicator();
}

function renderDemoPicker() {
  const select = document.getElementById('demo-switch');
  if (!select) return;
  const user = state.user;
  const accounts = state.demoAccounts || [];
  const options = [h('option', { value: '' }, '游客（未登录）')];
  for (const acc of accounts) {
    const roleText = shortRoleLabel(acc);
    const label = acc.name === roleText ? `${acc.name} · 信用 ${acc.credit_score}` : `${acc.name} · ${roleText} · 信用 ${acc.credit_score}`;
    options.push(h('option', { value: acc.student_no }, label));
  }
  if (state.demoAccountsError) {
    options.push(h('option', { value: '__error__', disabled: true }, '演示账号加载失败 · 请刷新或重置'));
  }
  if (user && !accounts.some((acc) => acc.student_no === user.student_no)) {
    options.push(h('option', { value: user.student_no, disabled: true }, `${user.name} · ${shortRoleLabel(user)}（当前账号）`));
  }
  select.replaceChildren(...options);
  select.value = user ? user.student_no : '';
}

function renderTopbarUser() {
  const host = document.getElementById('topbar-user');
  if (!host) return;
  const user = state.user;
  if (!user) {
    host.replaceChildren(
      h(
        'div',
        { class: 'topbar-guest', 'data-testid': 'topbar-guest' },
        icon('user', 16),
        h('span', { class: 'topbar-guest-text' }, '游客模式'),
        h('span', { class: 'topbar-guest-hint' }, '登录后可发单 / 接单')
      )
    );
    return;
  }
  const initial = String(user.name || user.student_no || '?').trim().slice(0, 1) || '?';
  host.replaceChildren(
    h(
      'div',
      { class: 'user-chip', 'data-testid': 'topbar-user-info' },
      h('span', { class: 'user-avatar', 'aria-hidden': 'true' }, initial),
      h(
        'div',
        { class: 'user-meta' },
        h('span', { class: 'user-name', title: `${user.name}（${user.student_no}）` }, user.name || user.student_no),
        h('span', { class: 'user-role' }, shortRoleLabel(user))
      ),
      h('span', { class: 'user-pill user-pill--balance', title: '可用余额', 'data-testid': 'topbar-balance' }, icon('wallet', 13), fmtMoney(user.balance)),
      h('span', { class: 'user-pill user-pill--credit', title: '信用分', 'data-testid': 'topbar-credit' }, icon('shield', 13), `${user.credit_score} 分`)
    )
  );
}

function renderTopbarActions() {
  const host = document.getElementById('topbar-actions');
  if (!host) return;
  const nodes = [
    h(
      'button',
      {
        type: 'button',
        class: 'topbar-btn topbar-btn--ghost',
        'data-testid': 'reset-demo',
        title: '重置演示数据（清空并重建全部演示数据与会话）',
        'aria-label': '重置演示数据',
        onclick: resetDemo,
      },
      icon('refresh', 15),
      h('span', { class: 'topbar-btn-text' }, '重置演示数据')
    ),
  ];
  if (state.user) {
    nodes.push(
      h(
        'button',
        {
          type: 'button',
          class: 'topbar-btn topbar-btn--ghost',
          'data-testid': 'logout-btn',
          title: '退出登录',
          'aria-label': '退出登录',
          onclick: () => logoutFlow('已退出登录'),
        },
        icon('logout', 15),
        h('span', { class: 'topbar-btn-text' }, '退出登录')
      )
    );
  } else {
    nodes.push(
      h(
        'button',
        {
          type: 'button',
          class: 'topbar-btn topbar-btn--ghost',
          'data-testid': 'register-open',
          title: '注册新账号',
          'aria-label': '注册新账号',
          onclick: () => openAuth('register'),
        },
        icon('user', 15),
        h('span', { class: 'topbar-btn-text' }, '注册')
      ),
      h(
        'button',
        {
          type: 'button',
          class: 'topbar-btn topbar-btn--primary',
          'data-testid': 'login-open',
          title: '登录',
          'aria-label': '登录',
          onclick: () => openAuth('login'),
        },
        icon('login', 15),
        h('span', { class: 'topbar-btn-text' }, '登录')
      )
    );
  }
  host.replaceChildren(...nodes);
}

function renderNav() {
  const nav = document.getElementById('main-nav');
  const inner = document.getElementById('nav-inner');
  if (!nav || !inner) return;
  const items = navItems(state.user);
  nav.hidden = items.length === 0;
  inner.replaceChildren(
    ...items.map((item) =>
      h(
        'a',
        {
          class: `nav-link${state.route === item.route ? ' is-active' : ''}`,
          href: `#/${item.route}`,
          'data-testid': item.id,
          'data-route': item.route,
          'aria-current': state.route === item.route ? 'page' : undefined,
          onclick: (event) => {
            if (state.route === item.route) {
              event.preventDefault();
              runtime.refreshView();
            }
          },
        },
        h('span', { class: 'nav-icon', 'aria-hidden': 'true' }, icon(item.icon, 16)),
        h('span', {}, item.label)
      )
    )
  );
}

function updateTimeoutIndicator() {
  const el = document.getElementById('timeout-indicator');
  if (!el) return;
  const count = state.timeoutCount;
  if (!state.user || !count) {
    el.hidden = true;
    el.replaceChildren();
    delete el.dataset.count;
    return;
  }
  el.hidden = false;
  el.dataset.count = String(count);
  el.replaceChildren(icon('alert-triangle', 14), h('span', {}, `超时预警 ${count} 单`));
}

/* ------------------------------------------------------------------ */
/* 数据加载                                                             */
/* ------------------------------------------------------------------ */

async function loadReferenceData() {
  const [accounts, locations, rules] = await Promise.allSettled([
    api('/api/auth/demo-accounts', { auth: false }),
    api('/api/locations', { auth: false }),
    api('/api/pricing/rules', { auth: false }),
  ]);
  if (accounts.status === 'fulfilled' && Array.isArray(accounts.value)) {
    state.demoAccounts = accounts.value;
    state.demoAccountsError = false;
  } else {
    state.demoAccountsError = true;
  }
  state.demoAccountsLoaded = true;

  const locationsOk = locations.status === 'fulfilled' && Array.isArray(locations.value);
  if (locationsOk) state.locations = locations.value;
  const rulesOk = rules.status === 'fulfilled' && !!rules.value;
  if (rulesOk) state.rules = rules.value;
  state.refDataError = !locationsOk || !rulesOk;
}

async function refreshSession({ silent = true } = {}) {
  if (!getToken()) {
    if (state.user) {
      state.user = null;
      state.timeoutCount = null;
      updateShell();
    }
    return null;
  }
  try {
    const user = await api('/api/auth/me');
    state.user = user;
    updateShell();
    return user;
  } catch (error) {
    if (error && error.status === 401) {
      // 若期间已获得新会话（如切换演示身份），旧请求的 401 不应清空当前用户。
      if (getToken()) return state.user;
      state.user = null;
      state.timeoutCount = null;
      updateShell();
      return null;
    }
    if (!silent) notifyError(error, '刷新登录信息失败');
    return state.user;
  }
}

async function refreshTimeoutCount() {
  const user = state.user;
  if (!user || user.role === 'admin') {
    state.timeoutCount = null;
    updateTimeoutIndicator();
    return null;
  }
  const path = isApprovedRunner(user) ? '/api/orders/runner' : '/api/orders/mine';
  try {
    const list = await api(path);
    if (state.user !== user) return null;
    state.timeoutCount = (Array.isArray(list) ? list : []).filter((o) => o && o.is_timeout).length;
  } catch (error) {
    if (error && error.status === 401) return null;
    state.timeoutCount = null;
  }
  updateTimeoutIndicator();
  return state.timeoutCount;
}

/* ------------------------------------------------------------------ */
/* 路由渲染                                                             */
/* ------------------------------------------------------------------ */

async function renderRoute(route) {
  const host = document.getElementById('view');
  if (!host) return;
  const def = VIEWS[route];
  const page = h('div', { class: 'container page', 'data-route': route });
  host.replaceChildren(page);
  if (!def) {
    page.appendChild(errorPanel('页面不存在', () => navigateTo('home'), '404'));
    return;
  }
  try {
    await def.render(page);
  } catch (error) {
    if (!page.isConnected) return;
    if (error && error.status === 401) return;
    page.replaceChildren(errorPanel(errorText(error) || '页面渲染失败，请刷新重试', () => renderRoute(route), '页面渲染失败'));
  }
}

async function handleRouteNavigation(route) {
  state.route = route;
  renderNav();
  await renderRoute(route);
  try {
    window.scrollTo({ top: 0, behavior: 'auto' });
  } catch (error) {
    /* 忽略滚动失败 */
  }
}

function navigateTo(route) {
  const target = VIEWS[route] ? route : 'home';
  if (!isRouteAllowed(target)) {
    if (!state.user) pendingRoute = target;
    const fallback = homeRoute(state.user);
    if (parseHash() !== fallback) history.replaceState(null, '', `#/${fallback}`);
    handleRouteNavigation(fallback);
    if (!state.user) openAuth('login');
    return;
  }
  const hash = `#/${target}`;
  if (window.location.hash === hash) {
    handleRouteNavigation(target);
  } else {
    window.location.hash = hash;
  }
}

async function onHashChange() {
  const raw = window.location.hash || '';
  if (raw && !raw.startsWith('#/')) {
    history.replaceState(null, '', '#/home');
    await handleRouteNavigation('home');
    return;
  }
  let route = parseHash();
  if (!VIEWS[route]) {
    history.replaceState(null, '', '#/home');
    route = 'home';
  }
  if (!isRouteAllowed(route)) {
    if (!state.user) {
      pendingRoute = route;
      const fallback = homeRoute(state.user);
      history.replaceState(null, '', `#/${fallback}`);
      await handleRouteNavigation(fallback);
      openAuth('login');
      return;
    }
    const fallback = homeRoute(state.user);
    history.replaceState(null, '', `#/${fallback}`);
    await handleRouteNavigation(fallback);
    return;
  }
  await handleRouteNavigation(route);
}

async function navigateAfterAuth(user) {
  const target = pendingRoute && isRouteAllowed(pendingRoute, user) ? pendingRoute : homeRoute(user);
  pendingRoute = null;
  if (parseHash() === target) {
    await handleRouteNavigation(target);
  } else {
    window.location.hash = `#/${target}`;
  }
}

/* ------------------------------------------------------------------ */
/* 会话与演示控制                                                        */
/* ------------------------------------------------------------------ */

function handleUnauthorized() {
  // api.js 仅在失效 Token 仍是当前 Token 时才清除本地 Token；
  // 因而此时仍存在 Token 说明 401 来自旧会话请求，直接忽略，避免误伤新登录用户。
  if (getToken()) return;
  const hadUser = !!state.user;
  clearToken();
  state.user = null;
  state.timeoutCount = null;
  state.lobbyNotice = null;
  updateShell();
  if (!authPromptEnabled || suppressUnauthorized) return;
  const now = Date.now();
  if (now - lastAuthPromptAt < 1200) return;
  lastAuthPromptAt = now;
  closeAllModals();
  authModal = null;
  if (hadUser) toast('登录状态已失效，请重新登录后继续操作', 'warning', '会话已失效');
  if (state.route !== 'home') pendingRoute = state.route;
  history.replaceState(null, '', '#/home');
  handleRouteNavigation('home');
  openAuth('login');
}

async function logoutFlow(message = '已退出登录') {
  const token = getToken();
  suppressUnauthorized = true;
  try {
    if (token) await api('/api/auth/logout', { method: 'POST' });
  } catch (error) {
    /* 退出接口失败不阻断本地清理 */
  } finally {
    suppressUnauthorized = false;
  }
  clearToken();
  state.user = null;
  state.timeoutCount = null;
  state.lobbyNotice = null;
  updateShell();
  if (message) toast(message, 'info');
  if (parseHash() !== 'home') {
    window.location.hash = '#/home';
  } else {
    await handleRouteNavigation('home');
  }
  return null;
}

async function demoSwitch(studentNo, options = {}) {
  const target = String(studentNo == null ? '' : studentNo).trim();
  if (!target) {
    if (!state.user) {
      updateShell();
      return null;
    }
    return logoutFlow('已切换为游客身份');
  }
  if (switchingDemo) return null;
  if (state.user && state.user.student_no === target) {
    updateShell();
    return state.user;
  }
  switchingDemo = true;
  const select = document.getElementById('demo-switch');
  if (select) select.disabled = true;
  try {
    const data = await api('/api/auth/demo-switch', { method: 'POST', body: { student_no: target }, auth: false });
    setToken(data.token);
    state.user = data.user;
    state.timeoutCount = null;
    state.lobbyNotice = null;
    updateShell();
    await refreshTimeoutCount();
    toast(`已切换为 ${data.user.name} · ${roleLabel(data.user)}`, 'success', '演示身份已切换');
    if (!options.deferRender) {
      const route = state.route;
      if (VIEWS[route] && isRouteAllowed(route, data.user)) {
        await renderRoute(route);
      } else {
        const fallback = homeRoute(data.user);
        if (parseHash() === fallback) await handleRouteNavigation(fallback);
        else window.location.hash = `#/${fallback}`;
      }
    }
    return data.user;
  } catch (error) {
    notifyError(error, '演示身份切换失败');
    updateShell();
    return null;
  } finally {
    switchingDemo = false;
    const sel = document.getElementById('demo-switch');
    if (sel) sel.disabled = false;
    updateShell();
  }
}

async function resetDemo() {
  if (state.resetting) return;
  const ok = await confirmDialog({
    title: '重置演示数据',
    message:
      '将清空并重新生成全部演示数据（8 个演示账号、10 个校园点位、16 笔订单、资金流水、信用审计与纠纷工单），所有登录会话同时失效。重置后当前页面回到游客首页，请重新登录或选择演示身份。',
    confirmText: '确认重置',
    cancelText: '取消',
    tone: 'danger',
    iconName: 'refresh',
    testid: 'reset-confirm-modal',
  });
  if (!ok) return;
  state.resetting = true;
  const btnEl = document.querySelector('[data-testid="reset-demo"]');
  if (btnEl) setBtnBusy(btnEl, true, '重置中…');
  try {
    const result = await api('/api/demo/reset', { method: 'POST', auth: false });
    suppressUnauthorized = true;
    clearToken();
    state.user = null;
    state.timeoutCount = null;
    state.lobbyNotice = null;
    pendingRoute = null;
    closeAllModals();
    authModal = null;
    await loadReferenceData();
    updateShell();
    const counts = result && result.counts ? result.counts : null;
    const countText = counts
      ? `（用户 ${counts.users} · 点位 ${counts.campus_locations} · 订单 ${counts.orders} · 流水 ${counts.fund_transactions}）`
      : '';
    toast(
      `${result && result.message ? result.message : '演示数据已重置'}${countText}，请重新登录或选择演示身份`,
      'success',
      '重置成功'
    );
    if (parseHash() !== 'home') {
      window.location.hash = '#/home';
    } else {
      await handleRouteNavigation('home');
    }
  } catch (error) {
    notifyError(error, '重置演示数据失败');
  } finally {
    suppressUnauthorized = false;
    state.resetting = false;
    const b2 = document.querySelector('[data-testid="reset-demo"]');
    if (b2) setBtnBusy(b2, false);
    updateShell();
  }
}

/* ------------------------------------------------------------------ */
/* 登录 / 注册弹窗                                                       */
/* ------------------------------------------------------------------ */

async function finishLogin(data, message, title = '登录成功') {
  setToken(data.token);
  state.user = data.user;
  state.booted = true;
  updateShell();
  await refreshTimeoutCount();
  toast(message || `欢迎，${data.user.name}`, 'success', title);
  await navigateAfterAuth(data.user);
}

function openAuth(initialMode = 'login') {
  if (authModal && authModal.isOpen()) {
    try {
      authModal.close();
    } catch (error) {
      /* ignore */
    }
    authModal = null;
  }
  let mode = initialMode === 'register' ? 'register' : 'login';
  let busy = false;
  let modal = null;

  const tabLogin = h(
    'button',
    {
      type: 'button',
      role: 'tab',
      class: 'auth-tab',
      'data-testid': 'auth-tab-login',
      onclick: () => {
        if (mode !== 'login') {
          mode = 'login';
          renderMode();
        }
      },
    },
    icon('login', 15),
    '登录'
  );
  const tabRegister = h(
    'button',
    {
      type: 'button',
      role: 'tab',
      class: 'auth-tab',
      'data-testid': 'auth-tab-register',
      onclick: () => {
        if (mode !== 'register') {
          mode = 'register';
          renderMode();
        }
      },
    },
    icon('user', 15),
    '注册新账号'
  );
  const tabs = h('div', { class: 'auth-tabs', role: 'tablist', 'aria-label': '登录或注册' }, tabLogin, tabRegister);
  const bodyHost = h('div', { class: 'auth-body' });

  const cancelBtn = () =>
    h('button', { type: 'button', class: 'btn btn-outline', onclick: () => modal && modal.close() }, '取消');

  modal = openModal({
    title: '登录校顺达',
    subtitle: '使用学号与密码登录，或选择演示身份免密进入',
    size: 'md',
    testid: 'auth-modal',
    className: 'auth-modal',
    content: [tabs, bodyHost],
    footer: null,
    onClose: () => {
      if (authModal === modal) authModal = null;
    },
  });
  if (!modal) return;
  authModal = modal;

  function focusFirstInput() {
    window.setTimeout(() => {
      if (!modal.isOpen()) return;
      const first = bodyHost.querySelector('input, textarea, select');
      if (first && typeof first.focus === 'function') {
        try {
          first.focus({ preventScroll: true });
        } catch (error) {
          first.focus();
        }
      }
    }, 40);
  }

  function buildDemoSection() {
    const accounts = state.demoAccounts || [];
    const head = h(
      'div',
      { class: 'auth-demos-head' },
      h('span', { class: 'auth-demos-title' }, icon('users', 15), '演示账号一键登录（免密）'),
      h('span', { class: 'auth-demos-hint' }, '点击即可切换身份进入')
    );
    let content;
    if (state.demoAccountsError) {
      content = h(
        'div',
        { class: 'alert alert--warning alert--compact' },
        icon('alert-triangle', 15),
        h(
          'div',
          {},
          '演示账号加载失败。',
          h(
            'button',
            {
              type: 'button',
              class: 'btn btn-outline btn-sm',
              style: { marginLeft: '8px' },
              onclick: async () => {
                await runtime.refreshDemoAccounts();
                if (modal.isOpen()) renderMode();
              },
            },
            '重试加载'
          )
        )
      );
    } else if (accounts.length) {
      content = h(
        'div',
        { class: 'auth-demo-grid', 'data-testid': 'auth-demo-grid' },
        accounts.map((acc) =>
          h(
            'button',
            {
              type: 'button',
              class: 'auth-demo',
              'data-testid': `demo-login-${acc.student_no}`,
              onclick: async (event) => {
                if (busy) return;
                busy = true;
                const button = event.currentTarget;
                if (button) button.disabled = true;
                const user = await demoSwitch(acc.student_no, { deferRender: true });
                busy = false;
                if (!user) {
                  if (button && button.isConnected) button.disabled = false;
                  return;
                }
                if (modal.isOpen()) modal.close();
                authModal = null;
                await navigateAfterAuth(user);
              },
            },
            h('span', { class: 'auth-demo-avatar', 'aria-hidden': 'true' }, String(acc.name || '?').slice(0, 1)),
            h(
              'span',
              { class: 'auth-demo-info' },
              h('span', { class: 'auth-demo-name' }, acc.name, h('span', { class: 'auth-demo-stuno mono' }, acc.student_no)),
              h('span', { class: 'auth-demo-role' }, `${shortRoleLabel(acc)} · 信用 ${acc.credit_score} 分`)
            )
          )
        )
      );
    } else {
      content = h('div', { class: 'muted' }, '正在加载演示账号…');
    }
    return h('div', { class: 'auth-demos' }, head, content);
  }

  function buildLogin() {
    const studentNo = h('input', {
      type: 'text',
      class: 'input',
      id: 'login-student-no',
      'data-testid': 'login-student-no',
      placeholder: '学号 / 账号，如 stu_zhang',
      autocomplete: 'username',
      maxlength: 64,
      'data-autofocus': 'true',
    });
    const password = h('input', {
      type: 'password',
      class: 'input',
      id: 'login-password',
      'data-testid': 'login-password',
      placeholder: '密码',
      autocomplete: 'current-password',
      maxlength: 128,
    });
    const errorEl = h('div', { class: 'field-error', hidden: true, 'data-testid': 'auth-error', role: 'alert' });
    const submitBtn = h(
      'button',
      { type: 'submit', class: 'btn btn-primary', 'data-testid': 'login-submit', form: 'auth-login-form' },
      icon('login', 15),
      '登录校顺达'
    );

    const doLogin = async () => {
      if (busy) return;
      errorEl.hidden = true;
      const sno = studentNo.value.trim();
      const pwd = password.value;
      if (!sno || !pwd) {
        errorEl.textContent = '请输入学号与密码';
        errorEl.hidden = false;
        if (!sno) studentNo.focus();
        else password.focus();
        return;
      }
      busy = true;
      setBtnBusy(submitBtn, true, '登录中…');
      try {
        const data = await api('/api/auth/login', { method: 'POST', body: { student_no: sno, password: pwd }, auth: false });
        busy = false;
        setBtnBusy(submitBtn, false);
        if (modal.isOpen()) modal.close();
        authModal = null;
        await finishLogin(data, `欢迎回来，${data.user.name}（${roleLabel(data.user)}）`, '登录成功');
      } catch (error) {
        busy = false;
        setBtnBusy(submitBtn, false);
        errorEl.textContent = error.message || '登录失败，请检查学号与密码';
        errorEl.hidden = false;
        if (error.status !== 401 && error.status !== 400) notifyError(error, '登录失败');
      }
    };

    const form = h(
      'form',
      {
        class: 'auth-form',
        id: 'auth-login-form',
        novalidate: true,
        onsubmit: (event) => {
          event.preventDefault();
          doLogin();
        },
      },
      h(
        'div',
        { class: 'form-stack' },
        h(
          'div',
          { class: 'field' },
          h('label', { class: 'field-label', for: 'login-student-no' }, '学号 / 账号'),
          studentNo,
          h('p', { class: 'hint' }, '演示账号如 stu_zhang、run_top、admin01，统一演示密码 Demo@1234；新注册账号请使用注册时的密码。')
        ),
        h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'login-password' }, '密码'), password),
        errorEl
      )
    );

    bodyHost.replaceChildren(form, buildDemoSection(), h('p', { class: 'auth-note' }, '游客仅可浏览首页；登录后可发单、接单、参与纠纷仲裁与查看数据看板。演示账号免密登录由 /api/auth/demo-switch 签发会话。'));
    modal.setFooter(cancelBtn(), submitBtn);
  }

  function buildRegister() {
    const studentNo = h('input', {
      type: 'text',
      class: 'input',
      id: 'register-student-no',
      'data-testid': 'register-student-no',
      placeholder: '学号 / 用户名，如 24021017',
      autocomplete: 'username',
      maxlength: 64,
      'data-autofocus': 'true',
    });
    const name = h('input', {
      type: 'text',
      class: 'input',
      id: 'register-name',
      'data-testid': 'register-name',
      placeholder: '姓名或昵称',
      autocomplete: 'name',
      maxlength: 30,
    });
    const password = h('input', {
      type: 'password',
      class: 'input',
      id: 'register-password',
      'data-testid': 'register-password',
      placeholder: '密码长度至少 4 位',
      autocomplete: 'new-password',
      maxlength: 128,
    });
    const confirm = h('input', {
      type: 'password',
      class: 'input',
      id: 'register-confirm',
      'data-testid': 'register-confirm',
      placeholder: '再次输入密码',
      autocomplete: 'new-password',
      maxlength: 128,
    });
    const errorEl = h('div', { class: 'field-error', hidden: true, 'data-testid': 'auth-error', role: 'alert' });
    const submitBtn = h(
      'button',
      { type: 'submit', class: 'btn btn-teal', 'data-testid': 'register-submit', form: 'auth-register-form' },
      icon('user', 15),
      '注册并登录'
    );

    const doRegister = async () => {
      if (busy) return;
      errorEl.hidden = true;
      const sno = studentNo.value.trim();
      const nameValue = name.value.trim();
      const pwd = password.value;
      if (!sno || !nameValue) {
        errorEl.textContent = '学号与姓名不能为空';
        errorEl.hidden = false;
        if (!sno) studentNo.focus();
        else name.focus();
        return;
      }
      if (pwd.length < 4) {
        errorEl.textContent = '密码长度至少 4 位';
        errorEl.hidden = false;
        password.focus();
        return;
      }
      if (confirm.value !== pwd) {
        errorEl.textContent = '两次输入的密码不一致';
        errorEl.hidden = false;
        confirm.focus();
        return;
      }
      busy = true;
      setBtnBusy(submitBtn, true, '注册中…');
      try {
        const data = await api('/api/auth/register', {
          method: 'POST',
          body: { student_no: sno, name: nameValue, password: pwd },
          auth: false,
        });
        busy = false;
        setBtnBusy(submitBtn, false);
        if (modal.isOpen()) modal.close();
        authModal = null;
        await finishLogin(data, `注册成功，已自动登录：${data.user.name}（${roleLabel(data.user)}）`, '欢迎加入校顺达');
      } catch (error) {
        busy = false;
        setBtnBusy(submitBtn, false);
        errorEl.textContent = error.message || '注册失败，请稍后重试';
        errorEl.hidden = false;
        if (error.status !== 409 && error.status !== 400 && error.status !== 401) notifyError(error, '注册失败');
      }
    };

    const form = h(
      'form',
      {
        class: 'auth-form',
        id: 'auth-register-form',
        novalidate: true,
        onsubmit: (event) => {
          event.preventDefault();
          doRegister();
        },
      },
      h(
        'div',
        { class: 'form-stack' },
        h('div', { class: 'form-grid-2' }, h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'register-student-no' }, '学号 / 用户名'), studentNo), h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'register-name' }, '姓名 / 昵称'), name)),
        h('div', { class: 'form-grid-2' }, h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'register-password' }, '密码（至少 4 位）'), password), h('div', { class: 'field' }, h('label', { class: 'field-label', for: 'register-confirm' }, '确认密码'), confirm)),
        h('p', { class: 'hint' }, '注册即获初始信用 85 分与 ¥100.00 模拟余额；注册成功后自动登录并进入发单页。学号重复时返回 409。'),
        errorEl
      )
    );

    bodyHost.replaceChildren(form, h('p', { class: 'auth-note' }, '普通注册账号 is_demo = 0，不支持顶部演示身份免密切换；如需体验管理员 / 骑手视角，请退出后使用演示账号登录。'));
    modal.setFooter(cancelBtn(), submitBtn);
  }

  function renderMode() {
    tabLogin.classList.toggle('is-active', mode === 'login');
    tabRegister.classList.toggle('is-active', mode === 'register');
    tabLogin.setAttribute('aria-selected', mode === 'login' ? 'true' : 'false');
    tabRegister.setAttribute('aria-selected', mode === 'register' ? 'true' : 'false');
    if (mode === 'login') {
      modal.setHeader('登录校顺达', '使用学号与密码登录，或在下方选择演示身份免密进入');
      buildLogin();
    } else {
      modal.setHeader('注册新账号', '填写学号、姓名与密码，注册成功将自动登录（初始信用 85 分、余额 ¥100.00）');
      buildRegister();
    }
    focusFirstInput();
  }

  renderMode();
}

/* ------------------------------------------------------------------ */
/* 启动                                                                 */
/* ------------------------------------------------------------------ */

function bindGlobalEvents() {
  const demoSelect = document.getElementById('demo-switch');
  if (demoSelect) {
    demoSelect.addEventListener('change', async (event) => {
      const value = event.target.value;
      if (!value || value === '__error__') {
        updateShell();
        return;
      }
      await demoSwitch(value);
    });
  }
  const timeoutBtn = document.getElementById('timeout-indicator');
  if (timeoutBtn) {
    timeoutBtn.addEventListener('click', () => {
      if (!state.user) return;
      navigateTo(isApprovedRunner() ? 'runner-orders' : 'my-orders');
    });
  }
  const skip = document.querySelector('.skip-link');
  if (skip) {
    skip.addEventListener('click', (event) => {
      event.preventDefault();
      const view = document.getElementById('view');
      if (view) view.focus();
    });
  }
  window.addEventListener('hashchange', onHashChange);
  setUnauthorizedHandler(handleUnauthorized);
}

/* 运行时钩子：供视图与 order-actions.js 调用 */
runtime.refreshView = async () => {
  if (!VIEWS[state.route] || !isRouteAllowed(state.route)) return renderRoute('home');
  return renderRoute(state.route);
};
runtime.refreshSession = async () => refreshSession({ silent: true });
runtime.afterChange = async () => {
  await refreshSession({ silent: true });
  await refreshTimeoutCount();
  updateShell();
  if (!VIEWS[state.route] || !isRouteAllowed(state.route)) {
    history.replaceState(null, '', '#/home');
    state.route = 'home';
    renderNav();
  }
  await renderRoute(state.route);
};
runtime.navigate = (route) => navigateTo(route);
runtime.openAuth = (mode) => openAuth(mode);
runtime.demoSwitch = (studentNo) => demoSwitch(studentNo);
runtime.refreshDemoAccounts = async () => {
  try {
    const accounts = await api('/api/auth/demo-accounts', { auth: false });
    state.demoAccounts = Array.isArray(accounts) ? accounts : [];
    state.demoAccountsError = false;
  } catch (error) {
    state.demoAccountsError = true;
  }
  state.demoAccountsLoaded = true;
  updateShell();
  return state.demoAccounts;
};
runtime.reloadRefData = async () => {
  await loadReferenceData();
  updateShell();
};
runtime.logout = (message) => logoutFlow(message || '已退出登录');

async function boot() {
  bindGlobalEvents();
  await loadReferenceData();

  let user = null;
  if (getToken()) {
    try {
      user = await api('/api/auth/me');
    } catch (error) {
      user = null;
    }
  }
  state.user = user || null;
  state.booted = true;
  updateShell();
  await refreshTimeoutCount();

  window.setInterval(() => {
    if (!document.hidden && state.user && state.user.role !== 'admin') refreshTimeoutCount();
  }, 60000);

  const rawHash = window.location.hash || '';
  let route = parseHash();
  if (!rawHash || !rawHash.startsWith('#/') || !VIEWS[route]) {
    history.replaceState(null, '', '#/home');
    route = 'home';
  }

  if (!isRouteAllowed(route)) {
    if (!state.user) pendingRoute = route;
    const fallback = homeRoute(state.user);
    history.replaceState(null, '', `#/${fallback}`);
    await handleRouteNavigation(fallback);
    authPromptEnabled = true;
    if (!state.user && pendingRoute) openAuth('login');
    return;
  }

  authPromptEnabled = true;
  await handleRouteNavigation(route);
}

function renderBootError(error) {
  const host = document.getElementById('view');
  if (!host) return;
  const page = h('div', { class: 'container page' });
  page.appendChild(errorPanel(errorText(error) || '页面初始化失败，请刷新重试', () => window.location.reload(), '初始化失败'));
  host.replaceChildren(page);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => {
    boot().catch(renderBootError);
  });
} else {
  boot().catch(renderBootError);
}
