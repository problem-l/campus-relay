/**
 * 首页（shot_01）：品牌主界面、5 大模块、演示流程引导、角色说明与一键切换。
 * 不依赖登录态，游客也可完整浏览。
 */

import { state, runtime, homeRoute, isApprovedRunner, roleLabel } from '../state.js';
import { h, icon, fmtMoney, sizeLabel, zoneLabel, tag } from '../ui.js';
import { btn, sectionHead, round2 } from './common.js';

const MODULES = [
  {
    tag: 'M1',
    icon: 'shield',
    accent: 'teal',
    title: '实名认证与双向信用分',
    desc: '四档信用分决定可接单量与平台抽成；骑手实名申请由管理员审核，信用变动全程留痕可审计。',
    bullets: ['骑手实名申请与后台审核', '四档信用权益（90 / 80 / 60 分）', '偏好驿站与楼栋设置'],
  },
  {
    tag: 'M2',
    icon: 'cpu',
    accent: 'blue',
    title: '透明计价与发单托管',
    desc: '起步价、跨区费、规格阶梯、高峰溢价、加急赏金五项实时试算，发单即冻结托管金额并生成核验码。',
    bullets: ['实时报价拆解与计价快照', '取件码脱敏落库、明文受控', '余额不足自动拦截'],
  },
  {
    tag: 'M3',
    icon: 'zap',
    accent: 'amber',
    title: '顺路大厅与履约',
    desc: '同驿站 +40、同楼栋 +30、同片区 +20、时窗 +10 的可解释匹配分排序，认证骑手一键抢单并履约。',
    bullets: ['match_score 可解释排序', '取件码学号姓名动态水印', '取件、送达、核验、评价全链路'],
  },
  {
    tag: 'M4',
    icon: 'scale',
    accent: 'orange',
    title: '超时监控与纠纷仲裁',
    desc: '超时独立预警且不改变订单状态；每单一次延时 +20 分钟；纠纷由管理员按三账资金公式原子裁决。',
    bullets: ['is_timeout 超时预警标红', '单次延时 +20 分钟', '全额 / 部分 / 驳回三档裁决'],
  },
  {
    tag: 'M5',
    icon: 'chart',
    accent: 'purple',
    title: '校园热力与保障金看板',
    desc: '24h 发单/完单趋势、驿站→楼栋热力矩阵、热门路线、骑手收益信用榜与三账资金流水一屏掌握。',
    bullets: ['24 小时趋势 SVG 图', '驿站 → 楼栋热力矩阵', '保障金池与平台抽成'],
  },
];

const FLOW_STEPS = [
  {
    kind: 'normal',
    title: '发布订单',
    role: '发单同学 · stu_zhang',
    text: '选择驿站与楼栋，输入取件码，实时查看五项报价拆解并发布订单，托管金额立即冻结。',
  },
  {
    kind: 'normal',
    title: '顺路抢单',
    role: '认证骑手 · run_top',
    text: '切换到认证骑手，在「顺路大厅」按匹配分 100 / 60 / 30 抢单，取件码在抢单前严格隐藏。',
  },
  {
    kind: 'normal',
    title: '水印取件',
    role: '认证骑手 · run_norm',
    text: '在「我的接单」打开取件码弹窗，明文取件码叠加当前骑手学号姓名平铺水印，禁止复制转发。',
  },
  {
    kind: 'normal',
    title: '核验结算与评价',
    role: '发单同学 · stu_zhang',
    text: '送达后输入 4 位核验码签收，托管资金原子分账并销毁取件码；随后给出 5 星好评，骑手信用 +1。',
  },
  {
    kind: 'alert',
    title: '模拟超时与单次延时',
    role: '认证骑手 / 管理员',
    text: '点击「演示·模拟超时」将截止时间拨回，is_timeout 标红但状态保留；骑手可申请一次延时 +20 分钟。',
  },
  {
    kind: 'alert',
    title: '纠纷仲裁与看板',
    role: '平台管理员 · admin01',
    text: '发单人发起纠纷、骑手抗辩，管理员在裁决弹窗预览三账资金与信用后原子裁决，再看板复盘热力与保障金池。',
  },
];

const ROLES = [
  {
    key: 'guest',
    studentNo: '',
    title: '游客',
    icon: 'user',
    tagline: '先逛逛主界面与模块说明',
    perms: ['浏览品牌首页与 5 大模块', '顶部演示身份一键切换', '登录 / 注册后进入工作台'],
    account: '无需登录',
  },
  {
    key: 'user',
    studentNo: 'stu_zhang',
    title: '发单同学',
    icon: 'plus',
    tagline: '张同学 · 信用 88 分 · 余额 ¥120.00',
    perms: ['发布订单并冻结托管金额', '核验签收、评价与发起纠纷', '申请骑手认证、设置偏好'],
    account: 'stu_zhang',
  },
  {
    key: 'runner',
    studentNo: 'run_top',
    title: '认证骑手',
    icon: 'truck',
    tagline: '陈学长 · 优质骑手 · 信用 95 分',
    perms: ['顺路大厅按匹配分抢单', '查看水印取件码并履约', '延时、弃单与纠纷举证回复'],
    account: 'run_top',
  },
  {
    key: 'admin',
    studentNo: 'admin01',
    title: '平台管理员',
    icon: 'scale',
    tagline: '全量视角 · 审核 / 仲裁 / 规则 / 看板',
    perms: ['骑手实名资质审核', '纠纷仲裁与三账原子裁决', '计价规则配置、全量流水与看板'],
    account: 'admin01',
  },
];

function moduleTarget(mod, user) {
  const admin = !!user && user.role === 'admin';
  if (mod.tag === 'M1') return admin ? 'admin-applications' : 'credit';
  if (mod.tag === 'M2') return admin ? 'pricing-rules' : 'create-order';
  if (mod.tag === 'M3') {
    if (admin) return 'admin-disputes';
    return isApprovedRunner(user) ? 'lobby' : 'my-orders';
  }
  if (mod.tag === 'M4') return admin ? 'admin-disputes' : 'my-orders';
  return 'dashboard';
}

function buildHero(user, refs) {
  const primaryLabel = user ? '进入我的工作台' : '登录 / 注册，开始使用';
  const primary = btn(primaryLabel, {
    iconName: user ? 'arrow-right' : 'login',
    variant: 'primary',
    size: 'lg',
    testid: user ? 'home-start' : 'home-login',
    onClick: () => {
      if (user) runtime.navigate(homeRoute(user));
      else runtime.openAuth('login');
    },
  });
  const secondary = btn('查看演示流程', {
    iconName: 'list',
    variant: 'outline',
    size: 'lg',
    testid: 'home-flow-link',
    onClick: () => {
      const target = document.getElementById('home-flow');
      if (target && typeof target.scrollIntoView === 'function') {
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    },
  });
  const tertiary =
    user == null
      ? btn('注册新账号', {
          iconName: 'user',
          variant: 'outline',
          size: 'lg',
          testid: 'home-register',
          onClick: () => runtime.openAuth('register'),
        })
      : null;

  const stats = [
    { value: String(refs.demoCount), label: '演示账号' },
    { value: String(refs.locCount), label: '校园点位' },
    { value: fmtMoney(refs.baseFee), label: '起步价' },
    { value: '5', label: '业务模块' },
  ];

  const heroCard = h(
    'aside',
    { class: 'hero-card', 'data-testid': 'home-demo-card', 'aria-label': '演示订单示例' },
    h(
      'div',
      { class: 'hero-card-head' },
      h('span', { class: 'hero-card-title' }, '演示订单示例'),
      h('span', { class: 'hero-card-tag' }, icon('cpu', 12), '计价快照 · 实时试算')
    ),
    h(
      'div',
      { class: 'hero-route' },
      h('div', { class: 'hero-route-point' }, h('strong', {}, '东区菜鸟驿站'), h('span', {}, `${zoneLabel('EAST')} · 取件驿站`)),
      h('span', { class: 'hero-route-arrow', 'aria-hidden': 'true' }, icon('arrow-right', 18)),
      h('div', { class: 'hero-route-point' }, h('strong', {}, '梅园 3 栋'), h('span', {}, `${zoneLabel('EAST')} · 送达地点`))
    ),
    h(
      'div',
      { class: 'hero-quote' },
      [
        ['起步价', refs.baseFee],
        ['规格阶梯费（中件）', refs.mediumFee],
        ['加急赏金', refs.urgentTip],
      ].map(([label, amount]) => h('div', { class: 'hero-quote-row' }, h('span', {}, label), h('span', {}, fmtMoney(amount)))),
      h('div', { class: 'hero-quote-row' }, h('span', {}, '跨区距离费 / 高峰溢价'), h('span', {}, `${fmtMoney(0)} / ${fmtMoney(0)}`))
    ),
    h('div', { class: 'hero-quote-total' }, h('span', {}, '托管总额'), h('strong', {}, fmtMoney(refs.total))),
    h(
      'div',
      { class: 'badge-row' },
      tag(sizeLabel('MEDIUM'), 'size'),
      tag('60 分钟时限', 'soft'),
      h('span', { class: 'lock-chip' }, icon('lock', 11), '取件码抢单前隐藏'),
      h('span', { class: 'hero-card-tag' }, icon('check-circle', 12), '核验码仅发单人可见')
    ),
    h('span', { class: 'hero-match', 'aria-label': '顺路匹配 100 分' }, h('strong', {}, '100'), h('span', {}, '顺路匹配'))
  );

  return h(
    'section',
    { class: 'hero', 'data-testid': 'home-hero' },
    h(
      'div',
      { class: 'hero-main' },
      h('span', { class: 'hero-eyebrow' }, icon('route', 14), '校园顺路跑腿与快递代取众包调度平台'),
      h('h1', { class: 'hero-title' }, '校顺达 ', h('span', { class: 'hero-title-en' }, 'CampusRelay')),
      h(
        'p',
        { class: 'hero-lead' },
        '让每一次取快递，都顺路。五项透明计价、可解释顺路匹配、水印取件码与三账原子分账，把校园顺路跑腿做成一套可演示、可审计、可复现的完整闭环。'
      ),
      h('div', { class: 'hero-actions' }, primary, secondary, tertiary),
      h(
        'div',
        { class: 'hero-stats', 'data-testid': 'home-stats' },
        stats.map((s) => h('div', { class: 'hero-stat' }, h('span', { class: 'hero-stat-value' }, s.value), h('span', { class: 'hero-stat-label' }, s.label)))
      )
    ),
    heroCard
  );
}

function buildModules(user) {
  const cards = MODULES.map((mod) => {
    const allowed = !user || moduleRouteAllowed(mod, user);
    const target = moduleTarget(mod, user);
    let action;
    if (!user) {
      action = btn('登录后体验', { iconName: 'login', variant: 'soft', size: 'sm', testid: `home-module-${mod.tag}`, onClick: () => runtime.openAuth('login') });
    } else if (allowed) {
      action = btn('进入模块', { iconName: 'arrow-right', variant: 'soft', size: 'sm', testid: `home-module-${mod.tag}`, onClick: () => runtime.navigate(target) });
    } else {
      action = btn('当前身份不可用', { variant: 'outline', size: 'sm', disabled: true });
    }
    return h(
      'article',
      { class: `module-card module-card--${mod.accent}`, 'data-testid': `home-module-card-${mod.tag}` },
      h('div', { class: 'module-top' }, h('span', { class: 'module-icon' }, icon(mod.icon, 22)), h('span', { class: 'module-tag' }, mod.tag)),
      h('h3', { class: 'module-title' }, mod.title),
      h('p', { class: 'module-desc' }, mod.desc),
      h('ul', { class: 'module-list' }, mod.bullets.map((b) => h('li', {}, icon('check', 13), h('span', {}, b)))),
      h(
        'div',
        { class: 'module-footer' },
        h('span', { class: 'module-hint' }, user ? `对应路由 #/${moduleTarget(mod, user)}` : '登录后可进入'),
        action
      )
    );
  });
  return h(
    'section',
    { class: 'home-section', id: 'home-modules' },
    sectionHead({
      eyebrow: '五大业务模块',
      title: '从发单到仲裁，一屏看懂校顺达',
      desc: '每个模块既可在顶部导航直接进入，也可作为课程设计演示主线的一环；全部数据来自本地 SQLite 实时接口。',
      iconName: 'box',
    }),
    h('div', { class: 'modules-grid', 'data-testid': 'home-modules' }, cards)
  );
}

function moduleRouteAllowed(mod, user) {
  const target = moduleTarget(mod, user);
  const admin = user.role === 'admin';
  if (target === 'home') return false;
  if (admin) return ['admin-applications', 'pricing-rules', 'admin-disputes', 'dashboard'].includes(target);
  if (target === 'lobby') return isApprovedRunner(user);
  return ['credit', 'create-order', 'my-orders', 'dashboard', 'lobby', 'admin-applications', 'admin-disputes', 'pricing-rules', 'admin-ledger'].includes(target);
}

function buildFlow() {
  return h(
    'section',
    { class: 'home-section', id: 'home-flow' },
    sectionHead({
      eyebrow: '演示主线',
      title: '两笔正常订单 + 一笔异常订单，覆盖全部角色',
      desc: '建议先点击右上角「重置演示数据」恢复初始剧本，再按 1 → 6 的顺序切换演示身份体验。',
      iconName: 'route',
    }),
    h(
      'ol',
      { class: 'flow-steps', 'data-testid': 'home-flow' },
      FLOW_STEPS.map((step, index) =>
        h(
          'li',
          { class: `flow-step flow-step--${step.kind}` },
          h('span', { class: 'flow-index' }, String(index + 1)),
          h('span', { class: 'flow-role' }, step.role),
          h('div', { class: 'flow-title' }, step.title),
          h('p', { class: 'flow-text' }, step.text)
        )
      )
    )
  );
}

function buildRoles(user) {
  const cards = ROLES.map((role) => {
    const isCurrent = role.key === 'guest' ? !user : !!user && user.student_no === role.studentNo;
    const account = role.studentNo ? (state.demoAccounts || []).find((a) => a.student_no === role.studentNo) : null;
    const tagline = account ? `${account.name} · 信用 ${account.credit_score} 分 · 余额 ${fmtMoney(account.balance)}` : role.tagline;
    let action;
    if (isCurrent) {
      action = btn('当前身份', { iconName: 'check', variant: 'outline', size: 'sm', disabled: true, testid: `home-role-${role.key}` });
    } else {
      action = btn(role.key === 'guest' ? '切换为游客' : '切换为此身份', {
        iconName: 'refresh',
        variant: role.key === 'admin' ? 'primary' : 'teal',
        size: 'sm',
        testid: `home-role-${role.key}`,
        onClick: async (event) => {
          const button = event.currentTarget;
          if (button.dataset.busy === '1') return;
          button.dataset.busy = '1';
          button.disabled = true;
          button.classList.add('is-busy');
          try {
            await runtime.demoSwitch(role.studentNo);
          } finally {
            if (button.isConnected) {
              button.dataset.busy = '0';
              button.disabled = false;
              button.classList.remove('is-busy');
            }
          }
        },
      });
    }
    return h(
      'article',
      { class: `role-card role-card--${role.key}${isCurrent ? ' is-current' : ''}`, 'data-testid': `home-role-card-${role.key}` },
      h(
        'div',
        { class: 'role-head' },
        h('span', { class: 'role-avatar', 'aria-hidden': 'true' }, icon(role.icon, 21)),
        h('div', {}, h('div', { class: 'role-name' }, role.title, isCurrent ? h('span', { class: 'tier-current-tag' }, '当前') : null), h('div', { class: 'role-tagline' }, tagline))
      ),
      h('ul', { class: 'role-perms' }, role.perms.map((p) => h('li', {}, icon('check', 13), h('span', {}, p)))),
      h('div', { class: 'role-footer' }, h('span', { class: 'role-account' }, role.key === 'guest' ? '无需登录' : `演示账号 ${role.account}`), action)
    );
  });
  return h(
    'section',
    { class: 'home-section' },
    sectionHead({
      eyebrow: '角色说明',
      title: '四个身份，一键切换',
      desc: '顶部「演示身份」下拉框与下方卡片都可以免密切换；演示账号统一密码为 Demo@1234，普通注册账号需使用密码登录。',
      iconName: 'users',
    }),
    h('div', { class: 'role-cards', 'data-testid': 'home-roles' }, cards)
  );
}

export async function render(container) {
  const user = state.user;
  const rules = state.rules || {};
  const sizeFees = rules.size_fees || { SMALL: 0, MEDIUM: 1, LARGE: 2.5, HEAVY: 4 };
  const baseFee = Number(rules.base_fee != null ? rules.base_fee : 2);
  const mediumFee = Number(sizeFees.MEDIUM != null ? sizeFees.MEDIUM : 1);
  const urgentTip = 1;
  const total = round2(baseFee + mediumFee + urgentTip);
  const refs = {
    demoCount: (state.demoAccounts || []).length || 8,
    locCount: (state.locations || []).length || 10,
    baseFee,
    mediumFee,
    urgentTip,
    total,
  };

  const tip = h(
    'div',
    { class: 'home-tip', 'data-testid': 'home-tip' },
    icon('info', 17),
    h(
      'div',
      {},
      h('strong', {}, '演示小贴士：'),
      '顶部左侧「演示身份」可一键切换 8 个演示账号（游客 / 发单同学 / 认证骑手 / 平台管理员），右侧「重置演示数据」会清空并重建全部演示剧本；',
      user ? `当前已登录为 ${user.name}（${roleLabel(user)}）。` : '当前为游客身份，点击任意模块会引导登录。'
    )
  );

  container.replaceChildren(
    buildHero(user, refs),
    buildModules(user),
    buildFlow(),
    buildRoles(user),
    tip
  );
}
