# Live demo: the Farm Manager hands work to the other agents

In the live demo the agents really run on the model endpoint. There are two parts. Do Part A on stage; Part B is
optional and takes longer.

- **Part A: ask a question (about 75 s).** You type to the Farm Manager. It splits the question, sends one brief to
  the Platform Engineer and one to the Field Ops Manager, they work in parallel, and it answers you with a title and
  three points.
- **Part B: let the farm run (several minutes).** The farm clock runs at 30×. When the dust alarm fires at 10:25 the
  agents handle it on their own: incident, handoff, drone, approval, robot, verification.

Everything below is at `http://127.0.0.1:8080/helio.html`.

## Part A: ask the Farm Manager

1. Open the **Agents** tab and pick **Farm Manager**.
2. Paste one of the prompts below into the message box and press Enter.
3. The Farm Manager shows a pending reply while it works. Read its answer when it appears. The first prompt below asks it to identify each specialist’s contribution.
4. Point out that nothing was changed on the farm: in a chat the agents only read. Actions such as a drone flight
   need a platform task and a human approval.

For separate replies in one conversation, open **Solar Operations**, select **Replies → All agents**, and send a question. Each agent replies under its own name. To ask one specialist a follow-up, choose their name in **Replies**.

### Prompts to type

**Prompt 1 (tested 5 Dec 2026 at 11:05: answered in 76 s, consulted both teammates):**

```
Strings PV07 to PV12 on inverter INV-09 look weak this morning. Ask the Platform Engineer to check the data and Field Ops to check the weather and whether a drone is free, then give me a short plan: a title and three bullet points.
```

What it answered then (the live answer will differ in wording):

> **INV-09 PV07–PV12: Verify the shortfall before dispatch**
> - **Platform Engineer:** the six strings produced about 20% less power than comparable strings from 09:00 to 09:45, with no INV-09 alarms.
> - **Field Ops:** drones D-01 and D-02 are free at 90% battery; wind 1.4–2.9 m/s, 10% chance of rain.
> - **Next decision:** if shading or dust is still plausible, one drone pass over PV07–PV12. The flight needs a platform task and human approval.

The next two prompts follow the same pattern but **have not been tried yet**. Send each once before the pitch.

**Prompt 2: the cracked panel**

```
Panel 14 on INV-12 string PV03 is making about 64% of normal power and running hotter than its neighbours. Ask the Platform Engineer whether the data supports a hardware fault and Field Ops whether a thermal drone can check it today, then tell me in a title and three bullet points whether this should go to the vendor.
```

**Prompt 3: is cleaning worth it**

```
If dust is confirmed on INV-09 PV07 to PV12, is RM300 of robot cleaning worth it? Ask the Platform Engineer how much energy we are losing per day and Field Ops whether the cleaning robot is available, then answer with a title, the payback in days, and your decision.
```

**Warm-up prompt (send once before going on stage, not during the pitch):**

```
What is everyone working on? Answer in three short bullet points.
```

### If it is slow or fails

- An answer normally takes 60–90 s. Keep talking; the *asking the team* line shows it is working.
- If there is no answer after about 3 minutes, the model endpoint is probably down. Switch to the recorded stories
  ([recording.md](recording.md)): they need no model.

## Part B: let the storyline run live (optional)

The farm clock pauses by itself whenever an agent is thinking (`SOLAR_VSF_HOLD_CLOCK=1` in the demo supervisor), so a
fast clock does not rush the agents.

1. **Storylines → Dust on six strings → Live farm** (top bar).
2. If the farm is not at 5 Dec 09:45, click **Restart from 09:45** and confirm. This discards everything since 09:45
   for everyone watching; the page reloads when the farm is back (about 20 s).
3. Click **Play 30×**.
4. What happens (estimated, not timed end to end at 30×):
   - **Straight away (09:45):** the daily check opens the cracked-panel case INC-0001; the Platform Engineer hands it
     to Field Ops, which books a drone for 11:00.
   - **About 1.5 min later (10:25):** the dust alarm. The Platform Engineer opens INC-0002 and hands it to Field Ops.
   - **10:25–10:31:** drone inspection; dust found; Farm Manager approves RM300; the robot starts cleaning.
   - **10:44–11:15:** cleaning done; the Platform Engineer waits for six good readings in a row and closes the case.
   - In all, about **6–8 minutes**, most of it agents thinking. Too long for the pitch itself; good for a recorded
     live run, or to leave running at a booth.
5. To watch the agents think while it runs, open the **Agents** tab: the team feed shows each note, handoff and
   approval as it happens.
6. **Pause** in the same Live farm menu stops the clock.

## If the farm or the agents are down

Ask the person who set up the demo machine to start the demo supervisor from the storylines worktree. It runs the
farm platform on :8001 and the agents on :8000; the gateway on :8080 serves Helio:

```
node scripts/demo-control.mjs        # needs PLATFORM_DATABASE, SOLAR_DB_PATH, SOLAR_VSF_CREDENTIALS_FILE,
                                     # CHECKPOINT_DIR (with main-0945) and SOLAR_VSF_HOLD_CLOCK=1
```

The supervisor's header comment in `scripts/demo-control.mjs` lists every setting. Credentials stay in their local,
git-ignored files and are never typed into Helio.
