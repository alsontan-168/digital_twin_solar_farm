# Solar Farm Agents UI and UX design

An operator opening a case should be able to point to the affected equipment, name the agent working on it, and tell what evidence would change the decision. The farm map answers *where*. The timeline answers *what happened*. Solar Operations is where the operator asks the team *why*. This is a proposed interaction design for the [v1 architecture](architecture.md).

## Approved desktop agent workspace

![Approved agent workspace showing the agent list, case conversation and settings inspector](agent-workspace-linear.png)

Use the approved mockup as the visual reference for chat and agent settings. The left rail holds conversations and agents. Selecting an agent opens its thread in the center. Its settings open in a right-hand panel so the operator can inspect instructions, memory, playbooks and source access while reading the reply.

The mockup fixes layout, not color. The workspace uses a dark glass theme (see below). Use Inter with regular labels and medium-weight headings. Align settings values to the right and keep agent replies on the same reading line as their evidence.

### Dark glass theme and 3D farm

The visual direction follows a dark solar-monitoring dashboard: near-black surfaces, frosted glass cards and a full-bleed 3D farm. Semantic colors (surfaces, text, status and actions) are tokens in `frontend/src/theme.css`. Raw values appear only in shadows, translucent overlays and scene-only fills such as the sun path and the fallback panel pattern. Surfaces step from `--bg` (`#08090A`) through `--surface-0`…`--surface-3`. Text is `--ink` (`#F2F3F5`), `--ink-2`, `--muted` and `--subtle`, each at least 4.5:1 on the card surface. Green `--accent` (`#3DDC84`) marks live, healthy and selected states. Amber `--warning` (`#F5B13D`) marks case scope and attention. The primary action is a light pill (`--action-bg`) with dark text. Large live numbers use the Doto dot-matrix face (`--font-dot`).

**Farm overview** opens on a hero. Three.js renders the current map level as tilted fixed-tilt rows at the site's 12° tilt, glossy glass modules and soft shadows. The camera flies between farm, block, inverter, MPPT, string and module extents. Areas already loaded elsewhere in the farm appear dimmed as context. The DOM keeps one link per map asset, clipped to its projected footprint. Keyboard, screen-reader and test access therefore does not depend on WebGL. Without WebGL, the same links draw a flat panel pattern. The scene refuses software-rendered WebGL (`failIfMajorPerformanceCaveat`), which would freeze the workspace for seconds, so headless browsers and machines without GPU acceleration get the flat map too. On a GPU the flat pattern shows while shaders compile off the main thread, and the 3D scene replaces it after the first frame. Callout pins name each asset: green for normal, white for the current asset and amber with the case stage for case scope. Dense levels, such as the modules of a string, pin only the current, affected or hovered module.

The hero overlays the greeting, farm name, capacity line and block chips at the top left. Glass cards on the right show the farm clock with a sun path and live readings for the selected asset. The gauge shows a reading against the asset's AC capacity only when both are reported. Replay, asset details, the case queue and the timeline follow below as glass cards. Reduced-motion mode lands the camera without the flight.

### Implemented workspace navigation

The default landing view is **Team chat**, with a full-height transcript and a composer anchored at the bottom. The sidebar separates the shared conversation, three agent DMs, farm overview, cases, inspections and connectors. These are distinct views rather than scroll targets on one long dashboard. Switching views preserves each mounted thread's draft and reading position; switching demo personas discards the previous persona's state.

On desktop the right-hand panel shows the current agent's settings beside the thread; the header toggle hides it and it starts closed on small screens, where it opens as an overlay. Case links open the farm investigation view. In the composer, Enter sends and Shift+Enter inserts a line break. Reports and priorities sit behind one disclosure above the transcript; preferences and corrections are in composer Options. Suggested prompts fill the draft and never send automatically. On small screens navigation uses a drawer and the conversation occupies the available height.

The URL preserves the selected `view` and `thread`. An asset deep link without an explicit view opens farm inspection. Farm overview retains the existing map, replay controls, queue, timeline and evidence tools.

### Agent settings and connectors

Each chat has an explicit **Agent settings** button. The panel separates **Model**, **soul.md**, **memory.md**, **Tools**, **Connectors** and **Activity**. In the team conversation, its agent selector switches between the three roles. Individual chats open their own agent. Small custom robot avatars identify the sunny Farm Manager, the glasses-wearing Platform Engineer and the hard-hat Field Ops Manager.

Operator Alice can save a role's model and thinking level, instructions, shared memory notes and disabled tools. The **Model** page shows two radio groups, the model (Terra, Luna, Sol, Astra) and the thinking level (Low to Max); a save sends the model and level only when they changed, so the shown default never becomes a role's own choice. These documents live in the workspace SQLite database, using the authored `backend/agents/<role>/soul.md` as the initial default; the editor does not overwrite source-controlled files. Saves use revision checks to reject a stale overwrite. New conversations, consultations and operational runs read the saved instructions and notes. Verified outcome records and private preferences retain their existing evidence and audience rules. Tool settings only restrict the runtime's task permissions; they cannot grant new capabilities or bypass connector access. Disabling a tool also blocks subsequent gateway execution in an already active run.

The global Connectors page follows an app-gallery layout. The header shows a stack of the enabled sources and a count. Below it are a search field and category chips: All, Built in, MCP servers, Data files and Inspection media. **Connected** lists each source as a tile with an app-style icon. Opening a tile widens it into a detail view: a description, a sectioned card of connection facts, agent access and actions. **Add a source** lists only the setup types the backend supports: Supabase, MCP server, the demo meter (MCP), telemetry file, weather file and inspection media. The same gallery appears in an agent's Connectors tab, so a source can be connected without leaving the conversation. Supabase is set up with **Sign in with Supabase**: the operator approves access at Supabase in their own browser and returns to the page with a status notice ([details](supabase-connector.md)). Each **Connect** opens that type's setup form, and only the operator sees these controls. A newly created source opens for setup. An agent's Connectors tab lists its assigned sources and offers a way to show other workspace sources for assignment. Its access form edits that role's grants while preserving other agents. **Disconnect agent** revokes only the selected role. Global source configuration, disabling and removal remain on the main Connectors page.

An **MCP server** connector takes any HTTPS Streamable HTTP URL and an optional bearer or API-key token. Tokens are write-only: the browser clears the field after saving and the API never returns them. **Test** lists the server's tools and reviews each one. Only tools that declare `readOnlyHint` and are not destructive can be approved. The operator then approves tools and chooses which agents and personas may use them. Agents call approved tools through the backend, which pins each tool's schema fingerprint and stops with `schema_changed` if the server later alters it. Tool output is labelled untrusted external data.

## What to borrow from OpenMausBot

| Observed in the upstream design or source | Application to Solar Operations |
| --- | --- |
| OpenMaus gives conversations a sidebar, each conversation a working area, and each bot a detail panel. Its design rules put status beside the item it describes. [Design rules §§1–2](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/DESIGN.md#L18-L56) | Keep the farm visible during a conversation. Put “Waiting for operator” on the affected case. Selecting the named agent opens its role, assignment and permitted sources in context. |
| A run can occupy one expandable row. The button summarizes the activity and exposes its expanded state to assistive technology. [ActivityRun](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/src/components/ActivityRun.tsx) | Show “Platform Engineer compared inverter outputs” once. Expand that row to inspect the readings, interval, units and missing samples. Keep blockers visible when details are collapsed. |
| The stream pacer defines a burst threshold, advances toward the received text at word boundaries and accounts for delayed frames. [Stream pacer](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/src/lib/stream-pacer.ts) | Keep a single reply in place as text arrives. Pace large bursts for readability. Render the full committed reply on completion and show a stop or decision event immediately. |
| The transcript reserves space based on the measured height of the composer. [Composer dock](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/src/lib/composer-dock.ts#L8-L36) | When an operator types a multiline question on a phone, grow the bottom inset with the input so the latest finding and its evidence link remain reachable. |
| Failed sends stay beside the composer with the message text and controls to retry or dismiss it. [Failed-send component](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/src/components/ComposerFailedSends.tsx) | Keep an unsent question attached to its original group or DM. After an ambiguous network failure, reconcile its command ID before retry so one request creates one investigation. |

These observations come from pinned source. Perceived smoothness still needs a walkthrough with a working build.

## The investigation workspace

On desktop, place the case queue beside the farm map. Selecting a case highlights its known electrical scope and opens its timeline below the map. Keep the selected asset path above the plot, for example **East block › Inverter 2 › MPPT 1**. If telemetry only isolates an MPPT, highlight that input and its associated area. A specific module needs its own evidence.

Give the selected case the strongest visual emphasis. Use the same asset name, state label and symbol on its map marker and queue row. Reserve high-contrast attention styling for a blocked decision or failed action. Keep routine completed activity visually quiet. Pair state colors with words and shapes. Label both plot series directly with units, and leave gaps where samples are missing.

Open **Solar Operations** or an agent DM alongside the case. Name the speaker on every finding. If Field Ops consults Platform in a DM, show Platform’s attributed result under the question and let Field Ops deliver the answer. A shared case link opens the same timeline from either conversation. Private wording stays in the originating DM. In the agent profile, group current assignment and available sources together. Put **+ Add connector** near those sources and distinguish a successful connection test from the agent’s grant to use it.

On narrow screens, let the operator move between Cases, Map, Timeline and Conversation one view at a time. Preserve case selection, draft and reading position on return. Provide a keyboard-selectable asset list alongside map navigation. Return focus to the originating row after closing evidence or a profile.

## Follow a dirty-panel case

| Moment | What the operator sees |
| --- | --- |
| Loss detected | The queue names the block and the observed production gap. Opening the case reveals aligned expected and actual power over the same farm-time window. Farm Manager owns the investigation. |
| Diagnosis | Platform Engineer records a candidate cause and the readings that support or weaken it. Field Ops attaches a selected inspection frame with asset, capture time and observed surface condition. Selecting the frame opens it at readable size. |
| Work | The timeline records Farm Manager’s decision and Field Ops’ **Simulated cleaning** job. Show attendance, completion and return to service as distinct events when recorded. |
| Waiting | After cleaning, show “Waiting for comparable sunlight” when the verification window is unsuitable. Keep the last usable readings and explain what measurement is needed next. |
| Outcome | Platform Engineer’s recorded verdict links to the comparison window and result. Show verified recovery only when that verdict supports it. An inconclusive result keeps the case open. A weather explanation can end with “No repair needed” and its evidence. |

## Interaction during long runs

- **Reading live updates.** Follow the latest entry while the operator is at the bottom. Scrolling back freezes the reading position and reveals a “Jump to latest” button. Reserve space for incoming images. Screen readers announce completed findings and decisions once. Reduced-motion mode shows updates without animated transitions.
- **Stopping and steering.** Put Stop beside the active workflow. Show acknowledgement, then the persisted stopped state. A steering message receives a visible “Queued for next step” acknowledgement. Reserve Resume for an explicit operator action. Put scenario clock controls beside farm time so pausing the simulation and stopping a case remain distinguishable.
- **Decisions.** On a blocked case, show the conflict, available options, who can answer and the consequence of each choice. Keep the pending request visible until answered or cancelled. Label the acting demo persona.
- **Connection loss.** Keep the last confirmed state visible with “Reconnecting”. On reconnect, replay permitted events by ID or refresh the snapshot. Preserve the open evidence and deduplicate timeline entries. Distinguish farm timestamps, skipped simulation intervals and elapsed execution time. Label recorded playback **Recorded execution** and disable actions.

## Walkthrough checks

1. Starting from the queue, locate the affected input and open the evidence behind the current hypothesis using only the keyboard.
2. While inspecting an earlier frame, stream a long specialist reply. The frame, focus and scroll position stay put. Jump to latest lands on the attributed reply.
3. Disconnect after submitting an investigation. Reconnect and confirm one case, one request and the last committed state. Repeat during a stopped case and verify it stays stopped.
4. Complete simulated cleaning with insufficient verification data. The timeline shows completed work, an open case and the missing observation. Supply a valid verification window and trace the verdict to its measurements.
5. On a narrow screen, switch from a DM draft to its linked case and back. The same draft and evidence selection survive. Switching demo personas shows only that persona’s permitted conversation history.
