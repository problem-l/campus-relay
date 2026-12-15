/**
 * 全局状态、角色判定、导航定义与运行时钩子。
 * 视图模块只依赖本文件，由 app.js 在启动时注入具体实现，避免循环依赖。
 */

export const state = {
  user: null,
  demoAccounts: [],
  demoAccountsLoaded: false,
  demoAccountsError: false,
  locations: [],
  rules: null,
  refDataError: false,
  route: 'home',
  viewSeq: 0,
  timeoutCount: null,
  lobbyNotice: null,
  resetting: false,
  booted: false,
};

/** app.js 启动后填充的运行时能力 */
export const runtime = {
  refreshView: () => {},
  refreshSession: async () => {},
  afterChange: async () => {},
  navigate: () => {},
  openAuth: () => {},
  demoSwitch: async () => {},
  refreshDemoAccounts: async () => {},
};

export function isAdmin(user = state.user) {
  return !!user && user.role === 'admin';
}

export function isApprovedRunner(user = state.user) {
  return !!user && user.role !== 'admin' && user.runner_status === 'APPROVED';
}

export function isRunnerPending(user = state.user) {
  return !!user && user.role !== 'admin' && user.runner_status === 'PENDING';
}

export function roleLabel(user) {
  if (!user) return '游客';
  if (user.role === 'admin') return '平台管理员';
  if (user.runner_status === 'APPROVED') return '认证骑手';
  if (user.runner_status === 'PENDING') return '普通用户 · 骑手审核中';
  if (user.runner_status === 'REJECTED') return '普通用户 · 审核未通过';
  return '普通用户';
}

export function shortRoleLabel(user) {
  if (!user) return '游客';
  if (user.role === 'admin') return '平台管理员';
  if (user.runner_status === 'APPROVED') return '认证骑手';
  if (user.runner_status === 'PENDING') return '骑手审核中';
  return '普通用户';
}

export function homeRoute(user = state.user) {
  if (!user) return 'home';
  if (user.role === 'admin') return 'dashboard';
  if (user.runner_status === 'APPROVED') return 'lobby';
  return 'create-order';
}

const USER_NAV = [
  { route: 'create-order', label: '发单', icon: 'plus', id: 'nav-create-order' },
  { route: 'my-orders', label: '我的订单', icon: 'list', id: 'nav-my-orders' },
  { route: 'credit', label: '信用与认证', icon: 'shield', id: 'nav-credit' },
  { route: 'dashboard', label: '看板', icon: 'chart', id: 'nav-dashboard' },
];

const RUNNER_NAV = [
  { route: 'lobby', label: '顺路大厅', icon: 'zap', id: 'nav-lobby' },
  { route: 'runner-orders', label: '我的接单', icon: 'truck', id: 'nav-runner-orders' },
];

const ADMIN_NAV = [
  { route: 'admin-applications', label: '管理审核', icon: 'users', id: 'nav-admin-applications' },
  { route: 'admin-disputes', label: '纠纷仲裁', icon: 'scale', id: 'nav-admin-disputes' },
  { route: 'pricing-rules', label: '规则配置', icon: 'sliders', id: 'nav-pricing-rules' },
  { route: 'admin-ledger', label: '全部流水', icon: 'wallet', id: 'nav-admin-ledger' },
  { route: 'dashboard', label: '看板', icon: 'chart', id: 'nav-dashboard' },
];

export function navItems(user = state.user) {
  if (!user) return [];
  if (user.role === 'admin') return ADMIN_NAV;
  if (user.runner_status === 'APPROVED') {
    return [
      RUNNER_NAV[0],
      RUNNER_NAV[1],
      USER_NAV[0],
      USER_NAV[1],
      USER_NAV[2],
      USER_NAV[3],
    ];
  }
  return USER_NAV;
}

export function allowedRoutes(user = state.user) {
  if (!user) return ['home'];
  return ['home', ...navItems(user).map((item) => item.route)];
}
