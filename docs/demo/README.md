# Demo day: how to show the solar agents

There are two ways to show the agents, and the pitch uses both:

| | What the audience sees | How long | Can it go wrong? |
|---|---|---|---|
| **Recorded stories** ([recording.md](recording.md)) | The 3D farm replays the real 5 Dec run: alarm, drone, approval, robot, case closed. One plain-English caption at a time, the speaking agent beside it, then a result card. | **2:13** for all three stories | No. It plays a recording, with no model calls. |
| **Live agents** ([live-demo.md](live-demo.md)) | You type a question to the Farm Manager. It hands parts of it to the Platform Engineer and Field Ops Manager, and they work in parallel and answer in a short structured reply. Optionally, the farm runs live at 30× and the agents handle the alarm themselves. | About **75 s** per question | Yes. It needs the model endpoint and the live farm. |

## Suggested 6-minute pitch

| Time | What you do | What you say (short) |
|---|---|---|
| 0:00–0:45 | Overview tab: the farm, the three agents. | The problem: a solar farm loses money quietly, and nobody notices until it shows in a monthly report. |
| 0:45–3:05 | Storylines → **▶ Play all stories** (2:13). Let it run. | Talk over the captions: *spot it, check it, fix it, prove it.* |
| 3:05–4:30 | Agents tab → Farm Manager → type the first prompt from [live-demo.md](live-demo.md). | "This is live. Watch it hand work to the other two agents." |
| 4:30–6:00 | Read its reply (title + 3 points). Close on the dust result card: 50 min, RM300 spent, RM384 back. | Business value and what is next. |

Start the live question **before** you finish talking about the recording: it takes about 75 seconds to answer.

## Before you go on stage (5 minutes)

1. Open `http://127.0.0.1:8080/helio.html` in Chrome, full screen (⌃⌘F), and keep it on that one tab.
2. Check the farm is up: the top-left of the farm shows a date and kW, not "offline".
3. Storylines → Dust on six strings: the **▶ Play the story** button is enabled (it is greyed out until the 3D farm has loaded).
4. Agents tab → Farm Manager: send the warm-up prompt from [live-demo.md](live-demo.md) once, so the first live answer on stage is not the first of the day.
5. If anything is down, play only the recorded stories: they work without the model endpoint.
