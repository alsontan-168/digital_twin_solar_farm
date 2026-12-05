# Recording how the agents think and work

The dust and cracked-panel stories replay the 5 Dec 2026 run on the 3D farm. Their
events, the agents' messages and the decisions come from the agents' database (`helio/src/replays/*.json`).
Each message was rewritten once into a plain title and two or three short lines
(`scripts/humanize_replay.py`), and the agent’s original words appear in the story chat under **Their own words**.

## What is on screen

- **Top bar:** the story, the farm time of the recording, chapter progress (six bars) and controls for the story chat and live view.
- **Caption, lower left:** the current chapter in plain words, for example *"A drone goes to take a look"*, with two or three lines underneath and the agent doing it.
- **Solar Operations chat:** messages appear as the agents act. Use *Hide chat* or *Show chat* in the top bar.
- **Result card at the end:** for the dust story, *50 min from alarm to fixed · RM300 spent · RM384 back in 30 days · 0 people sent on site*.
- Open *Their own words* beneath a chat message to read the original wording.
- **The camera** flies to the problem (the dusty strings, or the hot panel) and back out for the result.

## The three stories

| Story | Length | What happens |
|---|---|---|
| Dust on six strings | 66 s | Alarm → Platform Engineer rules out weather and faults → Field Ops flies a drone → dust found → Farm Manager approves RM300 of robot cleaning → robot cleans → six good readings in a row → closed. |
| Cracked panel | 37 s | Daily check flags one weak, hot panel → thermal drone finds a hotspot → vendor ticket with the evidence → technician booked → technician on site. |
| After the rain | 24 s | A walkthrough of the November INV-07 case. Heavy rain washes away some dust, then a follow-up cleaning clears the rest. |

**▶ Play all stories** (in the sidebar, under Storylines) plays all three back to back in **2:13**.

## Steps to record a video

1. Open `http://127.0.0.1:8080/helio.html` in Chrome at full screen (⌃⌘F). Close other tabs that show the farm.
2. Click the sidebar button (top left) → **Storylines** → **Dust on six strings**. Wait until **▶ Play the story** is enabled.
3. Start the screen recording: press ⌘⇧5 → *Record Entire Screen* → *Record*.
4. Open the sidebar again and click **▶ Play all stories**. The sidebar closes by itself.
5. Let it run for 2:13. It ends on After the rain with *Replay again*.
6. Optional second take: play **Dust on six strings** on its own. At the result card, open *Their own words* on a chat message to show the agents' actual reasoning.
7. Stop the recording from the menu bar (■).

## If something looks wrong

- **Play is greyed out:** the 3D farm has not loaded yet. Wait a few seconds, or reload the page.
- **The farm moves on its own during the replay:** it should not; a replay holds back live events. Click *Back to live* and then play again.
- **To re-make a recording after a new live run:** export the incident with
  `uv run python scripts/export_story_replay.py <agents.sqlite3> INC-0002 helio/src/replays/dust-2026-12-05.json`,
  then rewrite it in plain words with `uv run python -m scripts.humanize_replay helio/src/replays/dust-2026-12-05.json`
  (it uses the model endpoint in `.env`), then rebuild: `cd command-centre && npm run helio && npm run build`.
