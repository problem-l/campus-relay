# Block 3 界面演示截图清单（shot_01 ～ shot_10）

采集前置：执行 `POST /api/demo/reset` 恢复确定性演示剧本；使用 Chrome headless 在 1440×1000 逻辑视口采集，长图（shot_09）使用整页截图。演示数据均为虚构。

| 文件 | 角色 | 画面要点 |
|---|---|---|
| `shot_01_home_auth_switch.png` | 游客 | 品牌首页、顶部演示身份一键切换与“重置演示数据” |
| `shot_02_m1_runner_audit.png` | `admin01` | M1 骑手实名审核列表（含 `stu_li` 待审、低信用标签） |
| `shot_03_m2_create_quote.png` | `stu_zhang` | M2 发单表单与实时五项透明计价拆解 |
| `shot_04_m3_lobby_match.png` | `run_top` | M3 顺路大厅 `100/60/30/10` 可解释评分与标签 |
| `shot_05_m3_watermark_pickup.png` | `run_norm` | 履约中取件码明文 + 学号姓名平铺水印与防复制提示 |
| `shot_06_m3_verify_review.png` | `stu_zhang` | M3 核验码签收结算页（信用 +1、取件码销毁、后续 5 星评价） |
| `shot_07_m4_timeout_delay.png` | `run_watch` | M4 独立超时预警（保留 `PICKED_UP` 原状态）与单次延时入口 |
| `shot_08_m4_dispute_arbitrate.png` | `admin01` | M4 纠纷举证与管理员三账联动裁决弹窗 |
| `shot_09_m5_heatmap_dashboard.png` | `admin01` | M5 校园热力矩阵、24h 趋势、准时率、保障金、骑手榜与流水（整页） |
| `shot_10_qa_concurrency_test.png` | 开发者测试面板 | 实际 `unittest` 运行（55 用例全通过）与 20 线程并发抢单结果 |

> `shot_06` 为核验结算成功的界面；5 星评价弹窗为结算后的下一步操作，截图未重复采集。`shot_10` 的终端内容为实际测试输出摘录（含 `Ran 55 tests ... OK`）。
