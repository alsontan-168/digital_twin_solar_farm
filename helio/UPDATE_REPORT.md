# Helio 看板更新报告

日期：2026-12-03
依据：团队文件《Virtual Solar Farm 数据故事线》（out-v3）
范围：`Helio_Solar_Farm.html` 和 `helio-farm` 源码

## 一句话总结

看板的演示剧情已对齐团队的数据故事线：积灰主线改为 11:15 才结案，审批改用 RM300 + 30 天收益规则，并新增储能说明、partial 结局、agent 人名和 7 个历史案例。三个 agent 仍然全自动处理，不需要人点任何按钮。

## 一、积灰主线：改前 vs 改后

| 项目 | 改前 | 改后（按故事线） |
|---|---|---|
| 日期 | Today | 5 Dec |
| 触发 | 10:25，但显示"连续 13 个点低于 85%" | 10:25，10:00–10:25 刚好 6 个点 |
| 排查 | 排除天气 | 排除天气、限发、储能；提到 12/2 起逐日下降和 10 月 INV-03 前例 |
| 无人机 | 10:26–10:31 | 不变 |
| 储能 | 没有 | **新增**：10:30 起储能充电约 250 kW，上网功率下降，不是新故障 |
| 清洗费用 | RM300 | RM300 = 6 串 × RM50 |
| 审批规则 | RM500 以内自动批准 | **≤RM300，并且 30 天收益覆盖费用**才由 Aisyah 批准，否则问业主 |
| 收益 / 回本 | 约 64 kWh/天，约 10 天回本 | 30 天约 RM384，约 23.4 天回本（团队联调估计） |
| 清洗 | 10:40 开始 | 10:32–10:45，机器人约 13 分钟 |
| 恢复验证 | 2 个点，10:55 结案 | **每串 ≥90%，连续 6 个点（10:50–11:15），11:15 才结案** |
| 步骤数 | 11 步 | 14 步 |

## 二、新增内容

1. **场景"Soiling · partial"**：清洗后 PV08、PV11 仍约 79–80%。四串记录为已恢复，案例保持开放，Ravi 安排复查。3D 里这两串保持积灰颜色。目的是展示"清洗完不等于问题解决"。
2. **恢复进度**：告警卡片在 10:45 之后显示 6 个绿色圆点和"Recovery: n of 6 samples at 90%+"。
3. **储能**：Assets 页新增"Battery ESS"，10:30 起显示"Charging · about 250 kW"；Generation 页的每日报告也加了一行。
4. **历史案例**：Agent 页列出 9–11 月 7 个已关闭的案例（接头烧坏、限发、积灰、树影遮挡、逆变器过热、通讯中断、雨后积灰）。
5. **自主规则**：Agent 页改为团队版本：开案规则、审批规则、问业主的条件、6 点恢复验证、上报工程师。

## 三、名字和日期

| 项目 | 改前 | 改后 |
|---|---|---|
| Agent | 只显示角色 | Wei Jie · Platform Engineer / Ravi · Field Ops Manager / Aisyah · Farm Manager |
| 用户 | Aisha Tan · Plant Manager | Daniel Ong · Farm Owner（避免和 Aisyah 混淆） |
| "通知厂长" | Plant manager notified | Owner informed |
| 日期 | Today | 积灰、组串故障为 5 Dec；云层为 1 Dec |
| 组串故障报告 | 引用 18 Nov 的维修（F-0101） | 引用 9–10 Sep 接头烧坏的维修（来自历史数据） |

## 四、没有改的部分

- 云层案例的剧情（仍是 12:10 短暂变暗），只改了日期。
- 组串故障案例的流程（上报工程师 + 调查报告 IR-0111）。
- Demo mode、跟拍镜头、加载页、String Health Matrix 的 before / after 显示。

## 五、需要注意的限制

1. **遥测数据是旧的**：看板的 `telemetry.json` 只到 10:55。11:00–11:15 是照着 10:55 的数据补出来的（代码里的 `EXT`），partial 结局也是在同一份数据上改出来的。
2. **"预期"算法不同**：看板用 `simulation.js`（同一逆变器健康组串的中位数），团队后端用每串自己过去 14 天的基线（P90）。接后端后数字会变。
3. **收益数字是写死的**：RM384.03 和 23.4 天来自团队联调结果，不是看板自己算的。
4. **储能只有文字**：250 kW 充电没有反映在功率曲线里，因为看板没有储能和电表数据。
5. **剧情是写死的**：故事线要求 agent 动作由真实 agent 执行。正式版每一步都应由后端推送，时间可能顺延。

## 六、改动的文件

| 文件 | 改动 |
|---|---|
| `src/helio.js` | 数据（补到 11:15、partial 分支）、agent 人名、四个场景的步骤、审批与恢复规则、历史案例、储能显示、日期 |
| `src/main.js` | partial 结局里 PV08、PV11 保持积灰颜色 |
| `src/helio.css` | 恢复进度的绿色圆点、agent 角色名样式 |
| `README.md` | 场景说明、规则、数据限制 |
| `TEAM_QUESTIONS.md` | 记录已回答的问题，新增第 20–26 题 |

## 七、需要团队回复的事（摘自 TEAM_QUESTIONS.md）

- **第 20 题**：看板是否直接显示后端给的 `baseline_ratio`？
- **第 21 题（最重要）**：能否导出 out-v3 里 12/5 09:45–11:15、12/1 和 partial 分支的数据给前端？
- **第 22 题**：云层案例要不要改成 12/1 全天偏阴？
- **第 23 题**：组串故障场景还要保留吗？
- **第 24 题**：要不要做微裂纹支线（需要组件级数据）？
- **第 25 题**：发电曲线要不要显示储能？
- **第 26 题**：备用分支（下雨、遮挡、通讯中断）要不要做成可选场景？

## 八、12/3 追加：积灰场景合并

团队同意把 "Soiling" 和 "Soiling · partial" 合并成一个场景。

| 项目 | 改前 | 改后 |
|---|---|---|
| 场景按钮 | 4 个：Soiling、Partial、Cloud cover、String fault | 3 个：Soiling、Cloud cover、String fault |
| partial 结局 | 单独一个按钮 | 画面上不再显示；Soiling 跑全部恢复的结局。需要时网址加 `?ending=partial` |

剧情、数据和 3D 都没有改：两个结局还是原来的 main 和 partial。

## 九、12/3 追加：Dashboard 页

按团队 Command Centre dashboard 的版面，新增 **Dashboard** 页，侧边栏只剩 Overview、Dashboard 和 3 个场景。

| 原来的页面 | 现在在 Dashboard 的位置 |
|---|---|
| Generation | 上排 Power and sunlight（实际 / 预期 / 日照曲线）；左栏 Live AC power（仪表、预期、发电量、损失、表现、Aisyah 日报） |
| Panel Health | 左栏 Panel health（216 串热力图和三个统计） |
| Assets | 右栏 Field equipment、Inverters、PV module；上排 Sky & site（日照、天气、储能） |
| Agent | 左栏 Agents group（三人状态、案例记录）、Autonomy rules；右栏和 Aisyah 聊天、Past cases |
| （新） | 上排 Drone & thermal（无人机画面和检测结果）；右栏 Alarms & findings（开案数、步骤、告警规则） |

- 内容和数据跟原来四页一样，只是放在同一页，跟着案例一步步更新。
- 打开 Dashboard 时不画 3D，比较省电；点某一串或某台逆变器会回到 Overview 并飞到那里。
- 手机版是单栏。

## 十、12/3 追加：agent 对话改成白话

团队反馈：3D 里 agent 的对话太专业，不是专业人士看不懂。

- 每一步加了一句**白话版**（`helio.js` 的 `PLAIN`），3D 头上的泡泡和 Overview 案例卡的主句都用它。
- 原来的技术说明没有删：维修记录、Dashboard 的案例记录、工程师报告照旧；案例卡点 **Details** 会在白话下面显示技术说明。

| 步骤 | 改前（技术说明第一句） | 改后（白话） |
|---|---|---|
| 发现问题 | INV-09 PV07–PV12 are at 80% of normal, below 85% for 6 consecutive five-minute samples… | Six rows of panels on inverter 9 are making less power than usual. I'm looking into it. |
| 排除天气 | Irradiance is 593 W/m² and the other 12 strings on INV-09 are normal. | It's sunny and the panels next to them are fine, so this isn't the weather. |
| 无人机结果 | The vision model found an even dust film… (soiling, confidence 0.94). | The photos show the panels are covered in dust. A clean should fix it. |
| 储能 | Grid export fell by about 250 kW from 10:30. | Less power is going to the grid because the battery is charging. That's normal, not a new problem. |
| 批准 | RM300 is within Aisyah's RM300 limit… payback about 23.4 days. | Cleaning costs RM300 and earns that back in about 3 weeks. I've approved it. |
| 验证 | 4 consecutive samples at 90% or more so far. | Still good. I check for half an hour to be sure. |
| 组串故障 | Thermal: PV14 runs about 9 °C cooler… no current is flowing. | The panels look clean and undamaged, but this row is cold: no power is flowing. |

三个场景、partial 结局，一共 28 步都有白话版。

另外，3D 里说话的 agent 名牌加上身份：Aisyah | Farm Manager、Wei Jie | Platform Engineer、Ravi | Field Ops Manager。

## 十一、12/3 追加：Dashboard 改成团队的版本，数据来自团队后端

- 用网关打开 Helio（`http://127.0.0.1:8080/helio.html`）时，Dashboard 页就是**团队的 Command Centre dashboard**：外观和团队的一样（Live 3D plant、Live AC power、Battery & grid、Agents group、Power and sunlight、Drone & thermal、Sky & site、Alarms & findings、Vendor tickets、Past cases、Aisyah 聊天），数据来自 Kam 的后端。
- 团队 dashboard 右上角的 "3D farm" 会回到 Helio 的 Overview；Helio 左上角的侧边栏按钮照常可用。
- 双击 HTML 离线打开（没有后端）时，Dashboard 显示之前用剧情做的离线样本，顶部有 "Offline sample" 提示，演示时后端出问题也不会空白。
- 注意：Overview 的 3D 剧情仍然是写死的；Dashboard 的数据跟着后端时钟走，需要有人推进后端时钟（团队 3D 页的播放键，或 `/admin/clock`）。

## 十二、Dashboard = 团队的 Command Centre dashboard（离线也是）

- 侧边栏 Dashboard 现在只显示团队的 dashboard，之前那套离线卡片（Offline sample）已删除。
- 通过网关打开（`/helio.html`）：用后端实时数据（`dashboard.html`）。
- 直接打开 HTML 文件：用录下来的团队后端数据（5 Dec 13:00–17:00），页面和团队的一样。
  数据和生成脚本在 `vsf-command-centre/scripts/`（`make_offline_dash.mjs` 生成 `src/teamdash.html`，`npm run build` 会把它打包进页面）。
- dashboard 右上角 "3D farm" 或按 Esc 会回到 Overview。
