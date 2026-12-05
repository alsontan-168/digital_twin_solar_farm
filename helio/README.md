# Helio · 3D solar farm dashboard

The Helio dashboard UI on top of the 3D solar farm.

## Build

```
npm install
npm run build        # -> out/index.html
```

`out/index.html` is self-contained: three.js, the dashboard, Xbot.glb and the grass texture are all inlined.
Open it directly in a browser.

## Files

| File | What it is |
|---|---|
| `src/helio.js` | Dashboard: top bar, Overview (3D) and Dashboard pages, maintenance case flow, approval, drone result, booking, notifications, chat |
| `src/helio.css` | All dashboard styles (colours are CSS variables at the top) |
| `src/main.js` | 3D farm scene (`mountTerrain`) |
| `src/field-plan.js` | 2D site plan used when WebGL is unavailable |
| `src/geometry.js` | String positions, selection names, map pins |
| `src/simulation.js` | Case steps and actual vs expected output (`values()`) |
| `src/pv-module.js` | PV module texture and geometry |
| `src/turntable.js` | Rotatable PV module preview, shown on the Dashboard |
| `src/telemetry.json` | Five-minute telemetry for the soiling (09:25–10:55) and cloud-cover (11:00–12:35) scenarios |
| `template.html` | Page shell; the build puts the bundle in place of `/*APP*/` |
| `assets/` | Xbot.glb (agent characters) and grass.jpg |

## Scenarios and autonomy

Follows the team's data story (`Virtual Solar Farm 数据故事线`, out-v3). Agents: Wei Jie (Platform Engineer),
Ravi (Field Ops Manager), Aisyah (Farm Manager). The human user is Daniel Ong, the farm owner.
The agents run every case end to end with no clicks.

| Scenario | What happens |
|---|---|
| Soiling (5 Dec), ending "All recover" | 10:25 six samples below 85% → local, not weather or curtailment → drone 10:26–10:31 confirms dust → battery charging explains the 250 kW export drop → Aisyah approves RM300 (6 × RM50; within RM300 and 30-day benefit about RM384 covers it, payback about 23.4 days) → robot R-09 cleans 10:32–10:45 → six samples at 90%+ from 10:50 to 11:15 → closed |
| Soiling, ending "2 stay dirty" | Same until 10:45; PV08 and PV11 stay at about 79–80% → four strings recorded as recovered, case stays open, follow-up inspection |
| Cloud cover (1 Dec) | Whole farm drops with irradiance → rule not met → no field work; the 3D sky darkens |
| String fault | INV-05 PV14 at 0 kW → drone: no visible defect → remote reset fails → investigation report IR-0111 → engineer booked. Refers to the 9–10 Sep connector repair |

Soiling is one scenario with one button (agreed with the team on 3 Dec). It plays the "All recover" ending.
The partial ending ("2 stay dirty") is not on screen; open the page with `?ending=partial` to run it.
Internally the endings are still the `soil` and `partial` cases.

Approval: Aisyah approves alone only if cost <= RM300 AND the expected 30-day benefit covers it; otherwise the owner is asked.
Recovery: every case string at >= 90% of normal for 6 consecutive samples; the first full post-cleaning interval ends 10:50.
The Dashboard lists the seven closed cases from Sep–Nov.

Data notes: the soiling telemetry ends at 10:55, so 11:00–11:15 rows are extended from the 10:55 sample (`EXT`);
the partial branch and the string fault are derived from the same morning (`PARTIAL_ROWS`, `FAULT_ROWS`).
"Expected" still uses `simulation.js` (healthy peers on the same inverter); the team's backend uses each string's
own 14-day baseline, so numbers will differ once the dashboard reads the backend.
The report (`reportHTML()`) is built from the telemetry; it can be printed to PDF or downloaded (local file only).

## Alert rule

From the backend: a case area below 85% of expected for 6 consecutive five-minute samples (30 min) is a confirmed fault
(`RULE`, `lowRun()` in `helio.js`). A confirmed fault opens a case; an engineer is called only when the agents cannot fix it.
The Active alert card shows the progress (dots), and the investigation report lists the run for each sample.

## Layout

- Overview shows the 3D farm and one case card at the bottom: what the active agent says, the rule line, and four
  figures for the case (or a selected string/inverter). **Details** slides in the maintenance log and the string
  health matrix on the right.
- Agents speak in plain language: each step has a short everyday line (`PLAIN` in `helio.js`) for the 3D speech bubble
  and the headline of the case card. The technical text stays in the maintenance log, the Dashboard and the report,
  and shows under the headline when **Details** is on.
- In the 3D view only the speaking agent shows a name tag (name | role, e.g. "Ravi | Field Ops Manager") and bubble; the others are coloured dots (name on hover).
  Once the case card is visible the bubble text is dropped, since the card carries it. Block labels are removed.
- The big page title is replaced by a small breadcrumb at the top left (Helio / page · scenario).
- The floating quick menu opens Overview, Dashboard and Agents, and three stories (Dust on six strings, Cracked panel and After the rain). Click the floating button or tap Tab to open it. Hold Tab, point and release for quick selection. Arrow keys or WASD select a destination, Enter confirms and Esc closes the menu.
- **Dashboard** follows the team: it is the team's Command Centre dashboard on the team's platform backend.
  - **Live** (Helio opened through the gateway, `http://127.0.0.1:8080/helio.html`, backend answering `/health`):
    the tab shows `dashboard.html` from the Command Centre in a full-screen iframe. Same look and data as the team's
    dashboard (live 3D plant, power, battery, agents, alarms, tickets, past cases, chat). Its "3D farm" button
    returns to Helio's Overview; the floating quick menu stays available.
  - **Offline** (file opened directly, or no backend): an offline sample of the dashboard built from the demo story
    (`dashPage()`), with a banner saying so. The 3D farm is not drawn while it is open.
  - To serve Helio with the gateway, copy `out/index.html` to the Command Centre's `public/helio.html` and run its build.

## Demo mode (on by default)

While the case runs, the Overview shows only the live 3D farm and a slim control bar
(Run / Next). When the case finishes, all cards
fly in one after another. Replay or Reset demo hides them again.
Shortcuts: Space = run / pause, Right arrow = next step.
"Show cards" in the bar, or the Demo mode chip next to the clock, turns it off.

## Changes to the original 3D code

`src/main.js`:
- drone and robot animation progress is clamped to 0–1 (the first frame could pass a negative value and throw)
- the home camera is lower and further out (distance 150, 61° from vertical): a person's-eye view of the whole farm
- new `viewOffset(x, y)` in the returned API, so the farm centres in the area the panels leave free
- string-fault scenario (`fault`): dead string shown dark, drone flight to INV-05 PV14 (`geometry.js` has `caseArea`)
- chase camera: while D-02 flies or R-09 cleans, the camera eases in (0.9 s) and follows it from a low angle,
  with a label above it; skipped if the user has moved the camera
- live agents: `update()` accepts `crew` (who acts, what they say, who handed over, where each agent stands).
  The three Xbot agents walk to their spot, the speaker gets a speech bubble, a glowing ring and a nod, and a hand-off
  shows no connector line: the receiver's bubble says "from <sender>" in the sender's colour and the sender shows
  "→ <receiver>" under its name for that step
- weather lighting: `update()` accepts `overcast` (0 = clear, 1 = heavy cloud). The scene eases sun, sky, fog,
  exposure and moving cloud shadows towards it. `helio.js` derives it from irradiance against the 12:00 reference
  (723 W/m²) in the cloud-cover case; the soiling case stays at 0 (clear day).

## Demo content to replace with backend data

Each case step in `helio.js` has `m` (minute), `a` (agent: `pe`, `fm`, `ops`), `st` (status), `t` (title),
`x` (text), `n` (next), `e` (3D stage index) and optional `k`: `notify`, `drone`, `booking` or `report`.
That is the event shape the backend can send.

Placeholders, clearly sample data:
- drone frame and detections (to come from the drone vision model)
- cleaning order JB-2291 for robot R-09; on-call engineer Lim Wei Hong
- 30-day benefit RM384.03 and payback 23.4 days are the team's joint-run estimate, hard-coded
- Aisyah's chat replies are scripted
- battery charging (about 250 kW from 10:30) is shown as text, not in the power numbers
