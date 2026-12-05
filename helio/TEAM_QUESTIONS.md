# 今天要和团队确认的问题（12/3）

比赛是 12/5，16:30 提交。先说 UI/UX 的进度，再列**真的需要团队决定或回答**的问题，按优先级排。

## Helio 3D 看板进度（12/3）

**已完成（`Helio_Solar_Farm.html`，一个文件，双击即可离线打开）**
- 3D 农场：2 个区、12 台逆变器、216 串，加控制室、储能、无人机停机坪和清洗机器人。
- 三个 agent（Wei Jie / Ravi / Aisyah）在 3D 里会走到工作的地方、头上有对话气泡，交接任务时显示"from Wei Jie"。
- 三个演示场景：Soiling（全部恢复、结案）、Cloud cover（天色会变暗）、String fault（上报工程师，附调查报告 IR-0111）。
- 积灰主线按团队的数据故事线：10:25 开案 → 无人机 → 储能说明 → Aisyah 按 RM300 规则批准 → 机器人清洗 → 10:50–11:15 连续 6 点验证 → 结案。全程不需要人点击。
- 演示模式：一打开只看 3D 农场，案例跑完卡片才出现；无人机和机器人工作时镜头会跟拍。
- 界面：隐藏式侧边栏（只有 Overview、Dashboard 和 3 个场景）、底部一张案例卡，维护记录和组串矩阵点 Details 才显示；加载页；手机版可用。
- **Dashboard 页（12/3）**：就是团队的 Command Centre dashboard，数据来自团队后端（通过网关打开 `/helio.html`）；离线时显示录下来的真实后端数据（5 Dec 13:00–17:00）。
- 源码在 `helio-farm.zip`（`npm run build` 重新生成页面）。

**还没做**
- 3D 场景还没接后端（Dashboard 页已接）：3D 播的是写死的剧情，数据来自旧的 `telemetry.json`（只到 10:55，11:00–11:15 是补出来的）。
- "越跑越好"（agent 学到什么）还没有画面。
- 无人机图片是占位图。

**读完团队文件后的发现**（《前端与 AI Agent：Backend API / MCP 接入手册》《剧本 MCP 调用流程》，12/3 版）
- 这两份文件属于 `virtual-solar-farm`（`vsf_platform`）后端，**Helio 和它基本一致**：编号 `INV-09` / `INV-09.PV07`、agent 人名、85% 开案、≥90% 恢复、RM300 审批、储能、partial 结局都对得上。
- 接后端很直接：SSE `/api/v1/events` 的 `handoff` 事件可以驱动 3D 交接画面，`agent.status`（idle / thinking / walking / waiting）可以控制 3D 里 agent 的动作。
- ~~接后端需要同源代理~~ **已做（12/3）**：`vsf-command-centre/gateway.mjs`（:8080）在服务器端加 token，页面里没有 token。
- ~~小差异：后端电价 RM0.22/kWh，Helio 写的是 RM0.50~~ **已改（12/3）**：Helio 改用后端的 RM0.22/kWh（`src/helio.js` TARIFF）。RM384 和 23.4 天本来就是后端数字。


## 12/3 最新检查结果

- **后端可以接 AI agent 了**：用 PE token 连 `/mcp/pe/`，看到 27 个工具，`get_incident INC-0001` 正常返回。
- **但还没有 agent 接上来**：Alson 的 `solar-farm-agents` 是独立系统（自己的后端 :8000、自己的电站），代码里没有调用 Kam 的 MCP。
- **测试要用新数据库**：现在的数据库时钟停在 5 Dec 17:00，不能倒回；测主线要从 `VSF_CLOCK_START=2026-12-05T09:45` 重新开。
- **规模已对上**：后端是 12 台逆变器、216 串、2,756 kWp，和 3D 一样（第 7、11 题的规模部分）。
- 已给 Alson 一份英文接入文档包（`alson-agent-docs-en.zip`）；token 由 Kam 私下给。

## 必须今天定（会影响 12/5 能不能演示）

1. **赛前做好的代码能不能带进比赛？**（问主办方 Natalya / Julius Lee）
   官方 10:00 才开始 hacking。如果不行，现在的看板只能当设计稿，当天要在 Codex 里重做。

2. **比赛用哪个后端？**（问 Alson / Kam / Jin Yik）
   团队现在有两套：`solar-farm-agents`（32 台逆变器、角色名、Operator Alice）和 `virtual-solar-farm`（12 台逆变器、Wei Jie 等人名）。故事线和 MCP 文件都建立在 `virtual-solar-farm` 上，Helio 也是按它做的。比赛是用 `virtual-solar-farm` 吗？`solar-farm-agents` 在演示里扮演什么角色？

3. **12/5 会有真实 agent 在跑吗？看板要接上吗？**
   MCP 文件第 7 节写明：后端不会自己跑 agent，需要另外的 **agent runtime** 接收事件、叫醒 agent、执行交接（仓库的 `watch_events.py` 只会打印）。
   - 谁在做 runtime？12/5 前能完成吗？
   - 如果能：~~同源代理和 SSE 样本~~ 已有（网关 + 录好的后端数据）。还要 Alson 把 agent 改成调用 Kam 的 MCP。
   - 如果不能：Helio 现在的写死剧情当主线演示。
   评分写明 "We judge the product – not the pitch"，这一题决定我们演示的是真实 agent 还是动画。

4. **3D 看板和团队的 React app 怎么放？**
   A. 3D 放进团队 app，当成一个页面；B. 两个分开，团队 app 当操作台，3D 当演示大屏；C. 3D 只当保底。

5. **Use of Codex 怎么讲？**（评分第 6 项）
   当天哪些部分在 Codex 里做、怎么保留记录在 pitch 里展示？

## 需要统一（不然画面和 pitch 对不上）

6. **名字**：`virtual-solar-farm` 用 Wei Jie / Ravi / Aisyah，3 个 agent，Helio 已经一致。还要确认：人类用户叫什么（Helio 用 Daniel Ong · Farm Owner，`solar-farm-agents` 用 Operator Alice）？报名时写的 4 个 agent（Drone Operator、Inspection Agent）要不要更新成 3 个？

7. **农场规模**：如果比赛用 `virtual-solar-farm`，编号已经一致（`INV-09.PV07`），规模也已确认一样（后端 12 台逆变器、216 串，12/3 查过），不用改。如果用 `solar-farm-agents`，3D 要改成 32 台逆变器和 `B02-I03-M04-S01` 编号。

   **团队 repo 和 Helio 看板的不同**（读取于 12/3，commit 9671d8e）：

   | | 团队 repo | Helio 看板 |
   |---|---|---|
   | 农场规模 | 4 个区、32 台逆变器、320 个 MPPT、640 串、16,640 块组件 | 2 个区、12 台逆变器、216 串 |
   | 编号 | `B02-I03-M04-S01-P01`（区-逆变器-MPPT-串-组件） | INV-09 · PV07 |
   | Agent 名字 | 角色名，加 Operator Alice | Wei Jie / Ravi / Aisyah，加 Daniel Ong |
   | 数据 | 每分钟一笔，真实 agent 产生的事件 | 每 5 分钟一笔，写死的剧情 |
   | 风格 | 浅色，Linear 风 | 深色，3D |
   | 无人机图片 | 真实图片库（80 张 RGB 和热成像） | 占位图 |

8. **演示要讲哪些场景？**
   - ~~积灰的结局用 main 还是 partial？~~ **已确认（12/3）：合并成一个"Soiling"场景**，只有一个按钮，演示全部恢复的结局；partial 结局不显示在画面上（网址加 `?ending=partial` 才会跑）。看板已改好。
   - 云层和组串故障两个场景还要保留吗？

9. **"越跑越好"怎么呈现？**（评分方向 1 原题）
   repo 已有 `outcome_learning.py`（验证结案后写进 agent 的 memory）。看板要不要显示"agent 学到了什么、用了哪条记忆"？后端有接口可以读吗？

## 有空再问（不影响演示）

10. 无人机图片能不能直接用 repo 里的真实图片（`backend/media/`）？
11. 数字确认：RM300 清洗费、30 天收益 RM384、回本 23.4 天；设计稿上的"2.76 MWp · 12 inverters"是否正确？（12/3：2.76 MWp 和 12 台逆变器已和后端对上，只剩费用数字要确认）
12. Demo mode 默认开启（演示时只看 3D，案例跑完卡片才出现），大家同意吗？

---

已确认、不用再问的（供参考）：积灰和 partial 合并成一个 Soiling 场景、开案规则（低于 85% 连续 6 点）、恢复规则（≥90% 连续 6 点）、审批规则（≤RM300 且 30 天收益覆盖）、积灰用机器人清洗（约 13 分钟）、后端用 SSE 推送事件、agent 用 OpenAI Agents SDK、`virtual-solar-farm` 的 agent 名字和编号格式、演示需要操作员暂停和快进时钟（10:25–11:15 共 50 模拟分钟）。
