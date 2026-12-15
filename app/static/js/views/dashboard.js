/**
 * 数据看板（shot_09）：KPI、24h 趋势 SVG、驿站→楼栋热力矩阵、热门路线、
 * 骑手收益信用榜与按角色资金流水。零外部依赖，全部使用内联 SVG 与 DOM API。
 */

import { api } from '../api.js';
import { state, runtime } from '../state.js';
import {
  h,
  svgEl,
  icon,
  viewLoading,
  errorPanel,
  emptyState,
  fmtMoney,
  fmtPercent,
  fmtDateShort,
  zoneLabel,
  creditTierBadge,
} from '../ui.js';
import { buildFundTable } from './fund-table.js';
import { pageHead, card, btn, authRequired } from './common.js';

/* ------------------------------------------------------------------ */
/* KPI                                                                 */
/* ------------------------------------------------------------------ */

function kpiCard({ testid, label, value, sub = '', iconName, tone = 'teal' }) {
  return h(
    'div',
    { class: `kpi-card kpi-card--${tone}`, 'data-testid': testid },
    h('span', { class: 'kpi-icon', 'aria-hidden': 'true' }, icon(iconName, 20)),
    h(
      'div',
      { class: 'kpi-main' },
      h('div', { class: 'kpi-label' }, label),
      h('div', { class: 'kpi-value' }, value),
      sub ? h('div', { class: 'kpi-sub' }, sub) : null
    )
  );
}

function buildKpis(kpis) {
  const k = kpis || {};
  return h(
    'div',
    { class: 'kpi-grid', 'data-testid': 'kpi-grid' },
    kpiCard({
      testid: 'kpi-total-orders',
      label: '累计订单',
      value: String(k.total_orders != null ? k.total_orders : 0),
      sub: `在途 / 未完结 ${k.active_orders != null ? k.active_orders : 0} 单`,
      iconName: 'box',
      tone: 'blue',
    }),
    kpiCard({
      testid: 'kpi-completed',
      label: '已完成订单',
      value: String(k.completed_orders != null ? k.completed_orders : 0),
      sub: '核验签收完成结算',
      iconName: 'check-circle',
      tone: 'green',
    }),
    kpiCard({
      testid: 'kpi-on-time',
      label: '准时率',
      value: `${fmtPercent(k.on_time_rate, 1)}%`,
      sub: 'delivered_at ≤ deadline_at',
      iconName: 'clock',
      tone: 'teal',
    }),
    kpiCard({
      testid: 'kpi-disputes',
      label: '待裁决纠纷',
      value: String(k.active_disputes != null ? k.active_disputes : 0),
      sub: 'OPEN 状态工单',
      iconName: 'scale',
      tone: 'orange',
    }),
    kpiCard({
      testid: 'kpi-insurance',
      label: '保障金池余额',
      value: fmtMoney(k.insurance_pool_balance != null ? k.insurance_pool_balance : 0),
      sub: 'insurance 账户累计',
      iconName: 'shield',
      tone: 'violet',
    }),
    kpiCard({
      testid: 'kpi-platform',
      label: '平台抽成累计',
      value: fmtMoney(k.platform_fee_total != null ? k.platform_fee_total : 0),
      sub: 'platform 账户累计',
      iconName: 'wallet',
      tone: 'slate',
    })
  );
}

/* ------------------------------------------------------------------ */
/* 24h 趋势图                                                           */
/* ------------------------------------------------------------------ */

function buildTrendChart(trends) {
  const data = Array.isArray(trends) ? trends : [];
  const W = 760;
  const H = 250;
  const pad = { top: 18, right: 10, bottom: 30, left: 38 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;
  const maxRaw = data.reduce(
    (max, d) => Math.max(max, Number(d.created_count) || 0, Number(d.completed_count) || 0),
    0
  );

  let maxY;
  let tickStep;
  let tickCount;
  if (maxRaw <= 0) {
    maxY = 1;
    tickStep = 1;
    tickCount = 1;
  } else if (maxRaw <= 3) {
    maxY = maxRaw;
    tickStep = 1;
    tickCount = maxRaw;
  } else {
    tickStep = Math.ceil(maxRaw / 4);
    tickCount = 4;
    maxY = tickStep * tickCount;
  }

  const children = [];
  for (let i = 0; i <= tickCount; i += 1) {
    const value = i * tickStep;
    const y = pad.top + plotH - (value / maxY) * plotH;
    children.push(
      svgEl('line', {
        x1: pad.left,
        y1: y.toFixed(2),
        x2: pad.left + plotW,
        y2: y.toFixed(2),
        class: i === 0 ? 'axis-line' : 'grid-line',
      })
    );
    children.push(
      svgEl(
        'text',
        { x: pad.left - 7, y: (y + 3.5).toFixed(2), 'text-anchor': 'end', class: 'axis-text' },
        String(value)
      )
    );
  }

  const slots = data.length || 1;
  const slotW = plotW / slots;
  const barW = Math.max(4, Math.min(11, slotW * 0.28));
  data.forEach((d, index) => {
    const center = pad.left + slotW * (index + 0.5);
    const created = Number(d.created_count) || 0;
    const completed = Number(d.completed_count) || 0;
    const hour = d.hour || '';

    const addBar = (value, x, cls, seriesName) => {
      const hgt = value > 0 ? Math.max(2, (value / maxY) * plotH) : 0;
      const y = pad.top + plotH - hgt;
      const rect = svgEl('rect', {
        x: x.toFixed(2),
        y: y.toFixed(2),
        width: barW.toFixed(2),
        height: hgt.toFixed(2),
        rx: 2.5,
        class: cls,
      });
      rect.appendChild(svgEl('title', {}, `${hour} ${seriesName}：${value} 单`));
      children.push(rect);
    };
    addBar(created, center - barW - 1, 'bar-created', '发单');
    addBar(completed, center + 1, 'bar-completed', '完单');

    if (index % 3 === 0 || index === slots - 1) {
      children.push(
        svgEl(
          'text',
          { x: center.toFixed(2), y: H - 9, 'text-anchor': 'middle', class: 'axis-text' },
          String(hour).slice(0, 5)
        )
      );
    }
  });

  return svgEl(
    'svg',
    {
      viewBox: `0 0 ${W} ${H}`,
      class: 'trend-svg',
      role: 'img',
      'aria-label': '最近 24 小时发单与完单趋势柱状图',
      preserveAspectRatio: 'xMidYMid meet',
    },
    children
  );
}

function buildTrendCard(trends) {
  const data = Array.isArray(trends) ? trends : [];
  const createdTotal = data.reduce((sum, d) => sum + (Number(d.created_count) || 0), 0);
  const completedTotal = data.reduce((sum, d) => sum + (Number(d.completed_count) || 0), 0);
  const legend = h(
    'div',
    { class: 'chart-legend' },
    h('span', { class: 'legend-item' }, h('span', { class: 'legend-dot legend-dot--created' }), `发单 ${createdTotal} 单`),
    h('span', { class: 'legend-item' }, h('span', { class: 'legend-dot legend-dot--completed' }), `完单 ${completedTotal} 单`)
  );
  return card({
    title: '24 小时发单 / 完单趋势',
    subtitle: '固定 24 个小时桶：从前 23 小时整点到当前整点（含）',
    iconName: 'chart',
    actions: legend,
    testid: 'trend-card',
    body: [buildTrendChart(data), h('p', { class: 'chart-note' }, '悬停柱形可查看该小时发单 / 完单数量；完单仅统计 status = COMPLETED 且 completed_at 落在区间内的订单。')],
  });
}

/* ------------------------------------------------------------------ */
/* 驿站 → 楼栋热力矩阵                                                   */
/* ------------------------------------------------------------------ */

function buildHeatmap(routeMatrix) {
  const pickups = routeMatrix && Array.isArray(routeMatrix.pickups) ? routeMatrix.pickups : [];
  const drops = routeMatrix && Array.isArray(routeMatrix.drops) ? routeMatrix.drops : [];
  const matrix = routeMatrix && Array.isArray(routeMatrix.matrix) ? routeMatrix.matrix : [];
  if (!pickups.length || !drops.length) {
    return emptyState({ iconName: 'map-pin', title: '暂无路线数据', text: '需要先有校园点位与订单，热力矩阵才会生成。' });
  }
  let maxCell = 0;
  for (let i = 0; i < pickups.length; i += 1) {
    const row = Array.isArray(matrix[i]) ? matrix[i] : [];
    for (let j = 0; j < drops.length; j += 1) {
      maxCell = Math.max(maxCell, Number(row[j]) || 0);
    }
  }
  const denom = Math.max(1, maxCell);

  const thead = h(
    'thead',
    {},
    h(
      'tr',
      {},
      h('th', { class: 'heat-corner' }, '驿站 ＼ 楼栋'),
      drops.map((d) => h('th', { title: d.name }, d.name, h('span', { class: 'heat-zone' }, zoneLabel(d.zone))))
    )
  );
  const tbody = h(
    'tbody',
    {},
    pickups.map((p, i) => {
      const row = Array.isArray(matrix[i]) ? matrix[i] : [];
      return h(
        'tr',
        {},
        h('th', { scope: 'row', title: p.name }, p.name, h('span', { class: 'heat-zone' }, zoneLabel(p.zone))),
        drops.map((d, j) => {
          const count = Number(row[j]) || 0;
          const t = count / denom;
          const style = { backgroundColor: count === 0 ? 'transparent' : `rgba(13, 148, 136, ${(0.1 + t * 0.78).toFixed(3)})` };
          if (count > 0) style.color = t > 0.55 ? '#ffffff' : '#0b3b3a';
          return h(
            'td',
            {
              class: `heat-cell${count === 0 ? ' heat-cell--zero' : ''}`,
              style,
              title: `${p.name} → ${d.name}：${count} 单`,
              'data-count': String(count),
              'data-pickup': p.name,
              'data-drop': d.name,
            },
            String(count)
          );
        })
      );
    })
  );

  return h(
    'div',
    { class: 'heatmap-block' },
    h('div', { class: 'heatmap-wrap' }, h('table', { class: 'heatmap-table', 'data-testid': 'route-heatmap' }, thead, tbody)),
    h(
      'div',
      { class: 'heat-legend' },
      h('span', {}, '0 单'),
      h('span', { class: 'heat-legend-bar', 'aria-hidden': 'true' }),
      h('span', {}, `${maxCell} 单`),
      h('span', { class: 'heat-legend-note' }, '颜色越深表示该「驿站 → 楼栋」全部订单（含各状态）越多')
    )
  );
}

/* ------------------------------------------------------------------ */
/* 热门路线 / 骑手榜                                                     */
/* ------------------------------------------------------------------ */

function buildTopRoutes(routeMatrix) {
  const routes = routeMatrix && Array.isArray(routeMatrix.top_routes) ? routeMatrix.top_routes : [];
  if (!routes.length) {
    return emptyState({ iconName: 'route', title: '暂无热门路线', text: '发布订单后，系统按订单数与托管总额统计前 10 条路线。' });
  }
  return h(
    'ol',
    { class: 'rank-list', 'data-testid': 'top-routes' },
    routes.map((r, index) =>
      h(
        'li',
        { class: 'rank-item' },
        h('span', { class: 'rank-no', 'aria-hidden': 'true' }, String(index + 1)),
        h(
          'div',
          { class: 'rank-main' },
          h('div', { class: 'rank-title' }, r.pickup_name || '—', icon('arrow-right', 13), r.drop_name || '—'),
          h('div', { class: 'rank-sub' }, `托管总额 ${fmtMoney(r.total_fee)}`)
        ),
        h('div', { class: 'rank-value' }, h('strong', {}, `${r.order_count != null ? r.order_count : 0} 单`), h('span', {}, `#${r.pickup_loc_id} → #${r.drop_loc_id}`))
      )
    )
  );
}

function buildRiderTop(riderTop) {
  const rows = Array.isArray(riderTop) ? riderTop : [];
  if (!rows.length) {
    return emptyState({ iconName: 'award', title: '暂无骑手收益数据', text: '认证骑手完成订单并结算后，会按累计收益与信用分进入榜单。' });
  }
  return h(
    'div',
    { class: 'table-wrap' },
    h(
      'table',
      { class: 'data-table rider-table', 'data-testid': 'rider-top' },
      h(
        'thead',
        {},
        h(
          'tr',
          {},
          h('th', {}, '排名'),
          h('th', {}, '骑手'),
          h('th', {}, '信用'),
          h('th', { class: 'num' }, '完成单'),
          h('th', { class: 'num' }, '准时率'),
          h('th', { class: 'num' }, '累计收益')
        )
      ),
      h(
        'tbody',
        {},
        rows.map((r, index) =>
          h(
            'tr',
            { 'data-testid': 'rider-rank-row', 'data-user-id': String(r.user_id ?? '') },
            h('td', {}, h('span', { class: `rank-no${index < 3 ? ' rank-no--top' : ''}` }, String(index + 1))),
            h(
              'td',
              {},
              h('div', { class: 'rider-cell' }, h('span', { class: 'credit-name' }, r.name || '—'), h('span', { class: 'rider-stuno mono' }, r.student_no || '—'))
            ),
            h('td', {}, creditTierBadge(r.credit_score)),
            h('td', { class: 'num' }, String(r.completed_orders != null ? r.completed_orders : 0)),
            h('td', { class: 'num' }, `${fmtPercent(r.on_time_rate, 1)}%`),
            h('td', { class: 'num amount-plus' }, fmtMoney(r.total_income))
          )
        )
      )
    )
  );
}

/* ------------------------------------------------------------------ */
/* 页面渲染                                                             */
/* ------------------------------------------------------------------ */

export async function render(container) {
  const user = state.user;
  if (!user) {
    container.replaceChildren(
      pageHead({ eyebrow: 'M5 · 数据看板', title: '校园热力与运营看板', iconName: 'chart' }),
      authRequired('请先登录后查看看板数据。')
    );
    return;
  }

  const head = pageHead({
    eyebrow: 'M5 · 校园热力与收益看板',
    title: '校园热力与运营看板',
    subtitle: '校园 24 小时发单 / 完单趋势、驿站 → 楼栋热力矩阵、热门路线、骑手收益信用榜与三账资金流水；管理员查看全量，普通用户仅查看本人流水。',
    iconName: 'chart',
    actions: [btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'dashboard-refresh', onClick: () => runtime.refreshView() })],
  });

  container.replaceChildren(head, viewLoading('正在加载运营看板…'));

  let data;
  try {
    data = await api('/api/dashboard/overview');
  } catch (error) {
    if (!container.isConnected || error.status === 401) return;
    container.replaceChildren(head, errorPanel(error.message || '看板数据加载失败', () => runtime.refreshView(), '看板加载失败'));
    return;
  }
  if (!container.isConnected) return;

  const kpis = data.kpis || {};
  const trends = Array.isArray(data.trends_24h) ? data.trends_24h : [];
  const routeMatrix = data.route_matrix || {};
  const riderTop = Array.isArray(data.rider_top) ? data.rider_top : [];
  const fundTransactions = Array.isArray(data.fund_transactions) ? data.fund_transactions : [];
  const viewer = data.viewer || { is_admin: user.role === 'admin', user_id: user.id };
  const isAdminView = !!viewer.is_admin;

  const viewerChip = h(
    'span',
    { class: 'balance-chip', 'data-testid': 'dashboard-viewer' },
    icon(isAdminView ? 'shield' : 'user', 14),
    isAdminView ? '管理员视图 · 全量数据' : '个人视图 · 仅本人流水'
  );
  const headWithViewer = pageHead({
    eyebrow: 'M5 · 校园热力与收益看板',
    title: '校园热力与运营看板',
    subtitle: '校园 24 小时发单 / 完单趋势、驿站 → 楼栋热力矩阵、热门路线、骑手收益信用榜与三账资金流水；管理员查看全量，普通用户仅查看本人流水。',
    iconName: 'chart',
    actions: [
      viewerChip,
      btn('刷新', { iconName: 'refresh', variant: 'outline', size: 'sm', testid: 'dashboard-refresh', onClick: () => runtime.refreshView() }),
    ],
  });

  const trendCard = buildTrendCard(trends);
  const routeCard = card({
    title: '热门路线 TOP 10',
    subtitle: '按订单数、托管总额、点位 ID 排序',
    iconName: 'route',
    testid: 'top-routes-card',
    body: buildTopRoutes(routeMatrix),
  });
  const heatmapCard = card({
    title: '校园热力矩阵 · 驿站 → 楼栋',
    subtitle: '行：取件驿站 · 列：宿舍楼栋 / 教学楼 · 单元格：订单数',
    iconName: 'map-pin',
    testid: 'heatmap-card',
    body: buildHeatmap(routeMatrix),
  });
  const riderCard = card({
    title: '骑手收益与信用榜',
    subtitle: isAdminView ? '认证骑手 · 学号明文（管理员）' : '认证骑手 · 学号已脱敏',
    iconName: 'award',
    testid: 'rider-top-card',
    body: buildRiderTop(riderTop),
  });
  const fundCard = card({
    title: '资金流水 fund_transactions',
    subtitle: isAdminView
      ? `管理员视图 · 全量最近 50 条（当前返回 ${fundTransactions.length} 条）`
      : `个人视图 · 与本人相关的最近 20 条（当前返回 ${fundTransactions.length} 条）`,
    iconName: 'wallet',
    testid: 'fund-card',
    actions: isAdminView
      ? btn('查看全部流水', { iconName: 'list', variant: 'outline', size: 'sm', testid: 'dashboard-open-ledger', onClick: () => runtime.navigate('admin-ledger') })
      : null,
    body: buildFundTable(fundTransactions, {
      testid: 'fund-table',
      rowTestid: 'fund-row',
      scroll: true,
      emptyTitle: '暂无资金流水',
      emptyText: isAdminView ? '重置演示数据后可看到完整的托管、余额、平台抽成与保障金流水。' : '你还没有产生资金流水；发单冻结、核验结算或纠纷裁决后会记录在此。',
    }),
  });

  container.replaceChildren(
    headWithViewer,
    buildKpis(kpis),
    h('div', { class: 'dash-row' }, trendCard, routeCard),
    h('div', { class: 'dash-row' }, heatmapCard, riderCard),
    fundCard
  );
}
