# Solar Farm AI — Farm Context, Operating Problems, and Project Direction

Updated: 2 December 2026.

This is the domain brief for our hackathon project. It explains the farm, how commercial maintenance works, the difficult operating problems, and the role of our agents. Research findings support the direction; proposed agent behavior is our design, not a claim already validated by those studies.

## 1. What we are building and who it is for

We are building an **AI-assisted operations team for a large, ground-mounted commercial photovoltaic farm that exports electricity to the grid**.

The central job is to follow an unexplained production loss through **investigation, inspection where useful, an appropriate maintenance decision, and verified recovery**. Some investigations should conclude that no repair is needed. Others should remain open because the evidence or recovery is inconclusive.

The farm has many thousands of fixed panels arranged into electrical circuits and inverter blocks. Our initial scope includes modules, strings, inverters, a weather station, and a grid/export meter. DC connections, protection, transformers, site conditions, and maintenance history provide the surrounding context. Batteries and moving trackers are outside the initial scope.

A solar farm is a generating business with a long-lived physical asset. Its owner cares about delivered energy, operating cost, reliability, equipment life, and revenue. Operations and maintenance staff must interpret monitoring, prepare work, coordinate contractors and equipment suppliers, and establish what the work achieved. The electrical plant and its supporting infrastructure must both be maintained. [IFC, Utility-Scale Solar Power Plants](https://ppp.worldbank.org/public-private-partnership/sites/default/files/2024-07/SOLAR%2BGUIDE%2BBOOK.pdf)

Our agreed project components are:

| Component | Purpose |
| --- | --- |
| Farm Manager agent | Own the investigation, coordinate specialists, explain findings and unresolved issues to the human operator |
| Platform Engineer agent | Assess telemetry, weather, data quality, possible causes, and post-work performance |
| Field Ops Manager agent | Choose inspections or tests, interpret field evidence, and arrange simulated maintenance |
| Drone inspection capability | Supply selected visible or thermal frames associated with the relevant equipment |
| Farm/device backend and MCP tools | Make telemetry, equipment relationships, inspection evidence, and simulated actions accessible |
| Operational records | Preserve asset identity, investigation history, work performed, and verified outcomes |
| Farm visualization | Help the operator understand where an issue is and how the investigation progresses |

The implementation direction remains Python with the OpenAI Agents SDK, real agent calls, and real vision analysis of selected frames. Farm readings may be synthetic or based on public data. Footage may be prerecorded or generated. Flights, technician visits, cleaning, tests, and their physical consequences are simulated. Within that simulation, agents choose and execute actions autonomously, including deciding to wait. SQLite and role/memory files can support the shared history. This document defines their purpose without prescribing interfaces or screen layouts.

## 2. How the farm actually produces electricity

### 2.1 The physical chain

The broad flow is:

**Sunlight → cells/modules → DC strings → inverter → AC collection and transformer → grid connection/export meter → grid.**

| Part | What it does | Operational relevance |
| --- | --- | --- |
| PV cells and modules | Convert incident light into DC electricity | Surface deposits, shading, electrical damage, and aging change output |
| Strings | Connect modules in series | A local defect can affect a circuit while neighboring circuits continue producing |
| Connectors, cables, and combiners where used | Carry and combine DC current | Small connection defects can interrupt substantial production |
| Inverter and MPPT inputs | Find an operating point and convert DC to AC | Input limitations, trips, cooling, and conversion faults affect production |
| AC collection and transformers | Combine output and raise voltage for delivery | Shared equipment can affect several inverter blocks |
| Switchgear and protection | Connect, disconnect, and protect circuits | A protective trip is evidence to investigate, not proof of which component failed |

Actual layouts differ: central-inverter and distributed string-inverter plants do not have identical combiner, protection, or monitoring arrangements. [DOE, PV system design basics](https://www.energy.gov/cmei/systems/solar-photovoltaic-system-design-basics)

Other essential assets include the export meter, plant controller, communications network, weather instruments, mounting structures, drainage, vegetation, roads, and equipment access. A farm can have sound panels yet lose output through a shared electrical problem or suffer delayed repair because the site cannot be accessed. [IEA PVPS, climate-specific O&M guidance](https://iea-pvps.org/wp-content/uploads/2022/11/IEA-PVPS-Report-T13-25-2022-OandM-Guidelines.pdf)

### 2.2 Why the electrical arrangement matters

In a series string, module voltages add and the connected modules carry the same string current. Parallel strings contribute current to a common circuit. Consequently, a low-current or disconnected branch can be diluted in a larger total. A physical row on a map does not necessarily correspond to one electrical string. [University of Maryland Extension, solar wiring fundamentals](https://www.extension.umd.edu/resource/working-solar-wiring-and-fusing-eb-2023-0676)

The inverter's maximum power point tracking, or MPPT, adjusts the electrical operating point. Several strings may share one MPPT and one measurement. A value labeled “input current” therefore may represent multiple strings, not one panel.

Module current, voltage, and power depend on irradiance and cell temperature. For typical crystalline-silicon modules, hotter cells generally reduce operating voltage and power; ambient air temperature is not cell temperature. Unequal shading or module behavior also changes how connected equipment performs together. Expected production requires a model of weather, module behavior, wiring/mismatch, and inverter behavior. [Sandia PV Performance Modeling Collaborative, modeling guide](https://pvpmc.sandia.gov/modeling-guide/)

Bypass diodes provide alternate paths around affected groups of cells. Their operation can reduce useful module voltage, and the diodes themselves can fail. A thermal pattern is therefore not automatically evidence that the glass or cells are the sole problem. Field-failure and experimental work on bypass diodes supports including junction boxes and diodes in the equipment context. It does not establish a universal utility-farm failure rate. [Shin et al., 2018](https://doi.org/10.3390/en11092416)

For our project, every important observation should retain both a physical location and its electrical association: module or row, string/input, inverter, and affected block. “A hot panel near the east fence” is insufficient if a technician cannot identify its circuit.

### 2.3 Capacity, instantaneous power, and delivered energy

These terms must remain distinct:

- **MWp or MWdc:** module nameplate capacity under specified reference conditions.
- **MWac:** an AC equipment or connection rating; identify which rating is meant.
- **kW/MW:** power at a particular time.
- **kWh/MWh:** energy accumulated over an interval.
- **Exported energy:** energy measured at the grid-delivery boundary, rather than simply the sum of upstream device estimates.

A farm does not continuously produce its nameplate rating. Sunlight changes, modules heat up, electrical conversion has losses, and the grid may limit export. Inverter output and grid export also need not match exactly because they refer to different measurement boundaries. Modeling requires the system design and operating environment. [PVPMC, model validation](https://pvpmc.sandia.gov/model-validation/)

Two restrictions are especially important:

**Clipping** occurs when available DC production exceeds an inverter's output capability. **Curtailment** is an imposed reduction in production, such as a plant/grid operating limit. These can make lower-than-unconstrained output intentional or expected. They can also conceal another loss: an impaired array may still supply enough DC to reach the same midday AC ceiling. [Balfour et al., 2021](https://doi.org/10.1016/j.rser.2021.111067)

Our agent must ask “below which expectation, under which limits?” before interpreting a power drop as equipment damage.

## 3. What operators measure—and what the readings cannot tell them

### 3.1 Common device and operating metrics

| Source | Common measurements and units | What they help establish |
| --- | --- | --- |
| Inverter AC side | Active power in kW; reactive power in kvar; power factor; energy in kWh; voltage in V; current in A; frequency in Hz | Production, electrical operating state, and changes around an alarm |
| Inverter DC side | DC voltage, current, power, MPPT/input identity | Whether less input is arriving, or an input behaves differently |
| Inverter condition | Internal temperatures, operating state, warnings/fault codes | Trips, heat-related restrictions, and equipment-reported symptoms |
| Dedicated string monitoring, if fitted | Branch current and sometimes voltage | Narrowing a loss to a monitored circuit |
| Export meter | Active power and cumulative import/export energy | Delivery at the grid boundary and an independent generation check |
| Plant controller | Active-power/export setpoints and status | Whether a limit or command explains restricted production |

These are capabilities to check against actual equipment. SunSpec's official [inverter model](https://raw.githubusercontent.com/sunspec/models/master/json/model_103.json), [multiple-input/MPPT model](https://raw.githubusercontent.com/sunspec/models/master/json/model_160.json), and [meter model](https://raw.githubusercontent.com/sunspec/models/master/json/model_203.json) show concrete device fields. They do not imply every farm exposes every channel.

| Weather or inspection source | Measurement | Why the distinction matters |
| --- | --- | --- |
| Plane-of-array sensor | Irradiance, W/m², on the module plane | More directly related to incident panel sunlight than a horizontal reading |
| Horizontal irradiance sensor | Global horizontal irradiance, W/m² | Useful resource information; cannot simply replace panel-plane irradiance |
| Temperature sensors | Ambient and module/backsheet temperature, °C | Helps separate thermal effects from unexplained loss |
| Rain and wind measurements | Rainfall, mm; wind speed, m/s, and direction where available | Context for deposits, cooling, inspections, and operating conditions |
| Reference/soiling measurements | Relative output or optical transmission | Estimates contamination at the sampled location, subject to method limits |
| Field evidence | Time, asset ID, RGB/thermal images, tests, work notes | Connects a symptom to a physical observation and intervention |

A backsheet sensor is a practical temperature measurement, not an exact measurement of every cell. Weather measurements require calibration, correct placement, and maintenance. Modeling moves from environmental measurements to incident irradiance, module temperature, electrical response, and system output. [IEA PVPS/Sandia, PV performance modeling methods](https://www.sandia.gov/app/uploads/sites/273/2017/03/Report-IEA-PVPS-T13-06-2017_PV_Performance_Modeling_Methods_and_Practices_SAND2017-2570-R.pdf)

A common limitation is **observability**: the plant only knows what its installed sensors and records can distinguish. An inverter total does not provide individual-module current. A detailed thermal image does not create a missing electrical measurement. Monitoring architecture, measurement frequency, and available inputs vary by installation. [DOE, monitoring platforms for solar PV](https://www.energy.gov/cmei/femp/monitoring-platforms-solar-photovoltaic-systems)

### 3.2 Useful performance measures

| Measure | Meaning | Interpretation trap |
| --- | --- | --- |
| Specific yield | Energy divided by installed DC capacity, usually kWh/kWp | Climate and configuration still differ between farms |
| Performance ratio, PR | Actual normalized yield relative to incident irradiation | Temperature and reference-sensor error can change it |
| Performance index, PI | Actual energy divided by modeled expected energy | Depends on which losses and constraints the model includes |
| Time-based availability | Eligible time equipment is available | An hour at dawn and an hour at peak sunlight may count equally |
| Energy-weighted availability | Availability weighted by production opportunity | Exclusions and the expected-energy method matter |
| Response and resolution time | Time to acknowledge, investigate, restore, or close a case | Those are different milestones |
| Recurrence and verified outcome | Whether the same issue returns and whether performance recovered | A closed work order alone does not establish either |

Definitions, measurement boundaries, and exclusions should accompany KPIs. Comparisons otherwise reward differences in accounting rather than better operation. [IEA PVPS, technical and economic KPIs, 2024](https://iea-pvps.org/wp-content/uploads/2024/12/IEA-PVPS-T13-28-2024-REPORT-Technical-and-Economic-KPIs.pdf)

A common PR formulation is:

**PR = (AC energy / installed DC nameplate power) ÷ (plane-of-array irradiation / reference irradiance).**

Irradiation is accumulated sunlight energy per area over the same interval; irradiance is instantaneous sunlight power per area. The reference irradiance is normally 1 kW/m². State where AC energy is measured. Ordinary PR still varies with operating temperature and seasonal conditions. NREL's weather-corrected PR work explains why a healthy plant can appear worse in an unfavorable test period. A single universal “good PR” threshold is inappropriate. [Dierauf et al., Weather-Corrected Performance Ratio, 2013](https://docs.nlr.gov/docs/fy13osti/57991.pdf)

“Available” also does not mean “producing everything it could.” NREL's 2024 fleet methodology counts complete inverter outages but excludes partial string losses, thermal derating, clipping, and partial curtailment from that availability calculation. Its PI answers a separate question using modeled expected energy. [Deline et al., 2024](https://docs.nlr.gov/docs/fy24osti/88769.pdf)

### 3.3 Data quality is part of diagnosis

Before attributing a loss, our Platform Engineer should establish:

- Whether timestamps, units, equipment mappings, and aggregation periods agree.
- Whether a missing value, stale value, and genuine measured zero are distinguishable.
- Whether an energy counter reset or configuration change created an artificial discontinuity.
- Whether weather sensors are functioning and representative of the affected area.
- Whether inverter readings agree sufficiently with independent metering and operating commands.

These are proposed investigation checks. Their purpose is to avoid dispatching maintenance against a problem in the monitoring system.

The risk is real: California's historical Topaz audit recorded contradictory breaker indications, a spurious communications indicator, and unresolved SCADA issues. This was a finding at one site in a 2017 audit, not a statement about that farm today. [CPUC audit, published 2018](https://www.cpuc.ca.gov/-/media/cpuc-website/divisions/safety-and-enforcement-division/esrb/generation/audits/gao-167-audits/2017-gao-audits/2017-topaz-solar-farm-audit-report.pdf)

NREL likewise compares independent meter evidence with inverter channels to distinguish communications loss from production loss. [Deline et al., methodology](https://docs.nlr.gov/docs/fy24osti/88769.pdf)

## 4. The difficult problems behind a power-drop alert

Large outages can be obvious. The harder operational work is separating causes that look similar, locating the responsible equipment, and deciding what evidence is sufficient to act.

### 4.1 A small local loss can disappear in a plausible farm total

Losing one contributing circuit does not necessarily stop its inverter. A farm-wide chart combines many circuits, changing weather, and equipment with different capacities. Aggregate output can look normal while one branch persistently underperforms.

The comparison must be meaningful: similar capacity, orientation, shading, operating limits, and measurement quality. A neighboring block is useful evidence, but is not automatically a perfect control.

Research has already investigated SCADA diagnosis in operating plants, including a reported deployment at a 40 MW plant. Our opportunity is therefore not to claim that conventional monitoring cannot detect faults. It is to make the resulting evidence useful throughout the investigation and maintenance process. The accessible abstract alone does not justify adopting that study's reported accuracy as our expected performance. [Dong et al., 2017](https://ieeexplore.ieee.org/document/8181560/)

### 4.2 Clipping and a biased reference can conceal underperformance

During clipping, a DC-side defect may reduce the unused production margin without changing the AC plateau. Looking only at midday output can miss the problem. Conversely, repairing that defect does not guarantee an equal increase in exported energy during already-limited periods.

A dirty or incorrectly oriented irradiance sensor can lower the estimated production expectation and make a poorly performing array appear healthy. Balfour and colleagues identify such masking mechanisms, including effects of instrumentation and performance reporting. [Balfour et al., 2021](https://doi.org/10.1016/j.rser.2021.111067)

**Project implication:** compare suitable unconstrained periods, check the reference measurement, and separate estimated DC capability from recoverable AC export.

### 4.3 The inverter raising the alarm may not contain the failed component

A utility-scale connector investigation documents an inverter ground-fault indication traced to a connector submerged in water. Another case linked a thermally abnormal string to a connector pulled apart during mowing. The reporting device and the failed component were different.

The same research illustrates why a low-cost connector can create a much larger operational task: finding it, arranging access, isolating the relevant circuit, completing qualified work, and establishing restoration. An overhead image may point to an affected string without exposing the connection underneath it. [Walker et al., Impacts of PV Module Connector Failures, 2025](https://docs.nlr.gov/docs/fy25osti/90378.pdf)

**Project implication:** follow the electrical path rather than assigning every inverter alarm to an inverter replacement. Keep ground inspection available when the suspected component is hidden from the drone.

Field-aged connector research also identifies installation and mechanical conditions such as poor sealing and cable stress. Its heterogeneous samples cannot establish a universal replacement age or failure rate. Installation history and the condition of the connection matter alongside age. [Kapoor et al., 2025](https://doi.org/10.17531/ein/199496)

### 4.4 A negative test can mean “this test cannot see the fault”

Shading, damaged cells, and other module problems can produce overlapping electrical signatures. A study of current-mismatch diagnosis describes mild hotspots and uniformly cracked modules that did not produce the expected diagnostic feature. A module affected by potential-induced degradation could be classified as “non-mismatch”; that did not mean it was healthy.

The study used detailed I–V measurements and module optimizers in validation. Ordinary inverter telemetry should not be assumed to provide the same information. [Zhang et al., 2021](https://doi.org/10.1016/j.solener.2021.07.037)

**Project implication:** state what a test supports and what it leaves unresolved. Request a different measurement when the available evidence cannot distinguish shading, damage, or another loss.

Potential-induced degradation, or PID, is a separate electrical degradation mechanism associated with voltage relative to ground and environmental/material conditions. Controlled outdoor research on bifacial PERC modules shows that technology and operating history matter. It supplies mechanism evidence, not a prevalence or loss estimate for our farm. [Hacke et al., 2025](https://doi.org/10.1051/epjpv/2025004)

### 4.5 A real fault may disappear before the site visit

Moisture-related insulation or ground-fault symptoms can vary with rain, condensation, and subsequent drying. A later inspection under different conditions may not reproduce the original event. The useful evidence includes when the fault appeared and the conditions at that time. [Fluke, intermittent PV ground faults](https://www.fluke.com/en-ca/learn/blog/renewable-energy/howt-to-test-pv-strings-for-intermittent-ground-faults)

**Project implication:** preserve short-lived events and recurring patterns, rather than treating one later normal reading as proof of repair. The agent can prepare a more targeted request for qualified electrical investigation.

### 4.6 “Inverter problem” covers several different operating problems

An inverter contains communications, cooling/heat-management, controls, and power-conversion subsystems. A study of approximately 55,000 corrective-maintenance records from 880 US sites found recurring topics spanning these areas, ground faults, and other issues.

Records were not a clean failure census: terminology varied, component identification was incomplete, and inverter tickets could describe surrounding equipment. Topic frequency is not a component's probability of failure. Lost communication also does not necessarily imply lost generation. [Gunda et al., 2020](https://doi.org/10.1109/ACCESS.2020.3039182)

**Project implication:** examine alarm sequences, temperature, loading, independent metering, and prior interventions. If several inverters change together, consider a common operating or grid condition before assuming independent equipment failures. A reset followed by another trip leaves a recurring problem to investigate.

### 4.7 Gradual decline is not automatically irreversible panel aging

A performance trend can contain soiling, seasonality, sensor drift, equipment problems, and degradation. Work on jointly estimating soiling and degradation explicitly notes that persistent unremoved dirt can be difficult to distinguish from degradation. Sensor contamination or drift can also bias the result.

That method was tested extensively with synthetic profiles and illustrated on field data; the field example did not supply complete independent ground truth. The lesson is the ambiguity, not a guarantee that an algorithm separates every cause. [Skomedal and Deceglie, 2020](https://docs.nlr.gov/docs/fy20osti/76066.pdf)

An expanded LBNL study of **631 utility-scale plants totaling 31 GWDC** likewise measures whole-plant performance change, which contains both potentially recoverable operating effects and irreversible deterioration. Annual aggregate data cannot neatly attribute every cause, and curtailment information was incomplete. [Bolinger et al., 2022](https://eta-publications.lbl.gov/sites/default/files/plant-level_performance_and_degradation_of_31_gw-dc_of_utility-scale_pv_in_the_united_states.pdf)

**Project implication:** retain intervention, configuration, and sensor history. Investigate a trend before labeling it “aging” and accepting it as unavoidable.

### 4.8 Weather can explain a drop without explaining everything afterward

Clouds can reduce an otherwise healthy farm's production. A convincing weather explanation requires output to remain consistent with an appropriate expectation, not merely that the weather report mentions clouds.

Severe weather can also leave persistent effects after generation resumes. NREL's observational work links some storm exposures with subsequent performance deterioration, including cases without an immediate outage. Its US results and event thresholds are not automatic damage rules for Malaysia. [Jordan et al., Extreme Weather and PV Performance, 2023](https://docs.nlr.gov/docs/fy24osti/86414.pdf)

**Project implication:** the weather scenario can end with “no maintenance indicated” when the evidence supports that conclusion. A persistent post-event discrepancy should remain under investigation.

### 4.9 Earlier detection does not make every failure predictable

A six-plant SCADA study used five-minute data from operating plants of approximately 1.63–9.8 MW. It demonstrated useful warnings but also different sensitivity across fault types and limited fault labels. Some abrupt failures could be detected without being predicted in advance. Potential yield benefits relied on successful intervention assumptions. [Betti et al., Predictive Maintenance in Photovoltaic Plants, arXiv:1901.10855](https://arxiv.org/abs/1901.10855)

Our project should promise a coherent, evidence-backed investigation. Any claim about earlier detection, fewer visits, or recovered energy must be demonstrated separately.

## 5. How a commercial farm is maintained

### 5.1 Routine, preventive, and corrective work

O&M is a continuing combination of monitoring and physical work, not occasional panel cleaning.

| Activity | Typical purpose |
| --- | --- |
| Production and alarm review | Identify outages, unexplained loss, recurring events, and bad data |
| Electrical inspections and condition checks | Examine equipment, connections, cabling, protection, and abnormal heating |
| Equipment servicing | Maintain inverter cooling and other manufacturer-specified components |
| Vegetation and site care | Control shading and preserve drainage, access, and equipment clearance |
| Weather-sensor upkeep | Keep the measurements used to judge performance trustworthy |
| Cleaning | Remove deposits when their effect and the economics justify it |
| Corrective maintenance | Repair or replace the diagnosed component |
| Post-work checks | Establish operating condition and whether the intended outcome occurred |

Scope and frequency depend on equipment, environment, contracts, and manufacturer requirements. The NREL/Sandia/SunSpec guide treats diagnosis, correction, confirmation, drawings, manuals, and maintenance history as connected parts of O&M. [Best Practices for PV System O&M, 2018](https://docs.nlr.gov/docs/fy19osti/73822.pdf)

A diagnosis does not instantly make a repair possible. The team may need the correct spare, warranty agreement, supplier support, a suitable access window, and personnel qualified for the equipment. Stocking and replenishment responsibilities affect outage duration. [IEA PVPS O&M guidelines, 2022](https://iea-pvps.org/wp-content/uploads/2022/11/IEA-PVPS-Report-T13-25-2022-OandM-Guidelines.pdf)

### 5.2 Why the handoff between teams is a major pain point

A useful work request should identify the asset, symptom, operating conditions, supporting evidence, previous attempts, suspected causes, and the question the next visit must answer. Otherwise, the technician may arrive without suitable parts or repeat an earlier inconclusive check.

An actual maintenance-record study found inconsistent time descriptions: some entries represented downtime, others time spent on site. Similar recorded actions, including inverter resets, followed different underlying problems. “Reset completed” therefore cannot establish the original cause, and ticket duration is not necessarily production-loss duration. [Gallmetzer et al., Automated Fixing Cost Estimation, 2023](https://onlinelibrary.wiley.com/doi/full/10.1002/solr.202300562)

An operator's own O&M account similarly describes the importance of clear work scope, parts and manufacturer support, and confirmation that production has returned before a visit is treated as complete. It is practitioner evidence, not a controlled estimate of industry-wide savings. [ForeFront Power, O&M playbook](https://www.forefrontpower.com/post/operations-maintenance-playbook)

**Project implication:** an agent should carry the investigation across handoffs. Preserve separate times for detection, attendance, work completion, return to service, and verified outcome. Unresolved explanations and failed interventions should remain visible.

### 5.3 Verification is part of the job

For our project, “work finished” and “loss resolved” are separate states. Verification should ask:

1. Did the equipment return to the intended operating state?
2. Did the affected electrical measurements recover?
3. Does output match an appropriate expectation under comparable conditions?
4. Has the symptom persisted or returned?
5. Is the improvement large enough to distinguish from measurement noise and weather variation?

A cleaning result cannot be inferred solely from rising power if the sun also returned. An inverter status change alone cannot establish that all connected strings recovered. When the evidence is insufficient, the outcome is “awaiting verification” or “further investigation needed.”

These are our proposed closure rules. They implement the project's loss-to-resolution purpose without assuming that every action succeeds.

## 6. Cleaning: a maintenance decision, not an automatic response

### 6.1 What “dirty panels” actually includes

Soiling means deposits that reduce the useful light reaching the cells. Loose dust, adhered dust, bird deposits, and biological or other persistent contamination do not behave identically. Dew can help particles adhere; repeated wetting and drying can make some deposits harder to remove. The effect depends on the surface, deposit, tilt, environment, and history.

The economic question is how much recoverable production is lost, where, and for how long. Ilse and colleagues' techno-economic study combines physical mechanisms with cleaning costs and remaining energy losses. Its global estimates and modeled economics should not be treated as a measured loss rate for our future site. [Ilse et al., Joule, 2019](https://elib.dlr.de/129424/1/Joule-ils.pdf)

A photograph showing dirt provides evidence of contamination. It does not directly measure lost MWh, show whether the entire farm is similarly affected, or establish that cleaning is the best next action.

### 6.2 Soiling can vary substantially within one farm

A particularly relevant field study examined a **3.25 MW fixed-tilt plant in Chile over 2017–2019**. Its analysis used DC monitoring and weather correction to investigate uneven soiling. Reliable profiles could be extracted for **142 of 256 monitored channels**, representing about 55% of plant capacity. This limitation matters: not every channel yielded trustworthy attribution.

The study found substantial spatial differences and examined selective cleaning. Road proximity was a plausible explanation for some patterns, not experimentally established causality. Its cleaning economics relied on assumptions about prices, costs, conversion, and cleaning effectiveness. Neither its loss percentages nor its preferred schedule should become a universal default. [Micheli et al., Analysis and mitigation of nonuniform soiling, online 2021/journal 2022](https://onlinelibrary.wiley.com/doi/full/10.1002/pip.3477)

**Project implication:** investigate the affected zone and whether the measurements represent it. A clean reference sensor or one visibly dirty module cannot characterize the whole site. A representative cleaning test can be more informative than immediately dispatching a whole-farm wash.

### 6.3 Rain is an uncertain intervention

Rain can remove some deposits, partly clean them, or leave persistent material behind. A 2024 study assembled measurements from **33 stations across 14 West African countries**; quality filtering left **70 rain events from 30 stations** for its rain-event analysis. These were small reference-module stations, not 33 utility-scale farms.

Rainfall amount alone did not reliably determine complete cleaning. Prior contamination and event conditions mattered, and measurement uncertainty limited interpretation of small changes. The climate, module setup, and regular cleaning of those stations constrain transfer to other settings. [Norde Santos et al., Cleaning of Photovoltaic Modules through Rain, 2024](https://onlinelibrary.wiley.com/doi/full/10.1002/solr.202400551)

**Project implication:** “rain is forecast” supports considering a wait, not assuming recovery. After rainfall, inspect the relevant electrical and soiling evidence again. Do not close the case simply because a weather event occurred.

### 6.4 Common cleaning methods and their trade-offs

| Method | Practical use | What the operator must consider |
| --- | --- | --- |
| Manual wet cleaning with soft, compatible tools | Targeted deposits or accessible areas | Labor, water quality/availability, access, and module requirements |
| Mechanized water-fed brushes | Covering larger areas with suitable access | Machinery compatibility, coverage, pressure/contact, and potential damage |
| Robotic cleaning | Repeated cleaning on compatible rows | Layout, wet/dry method, robot upkeep, edge transitions, and module compatibility |
| Permitted non-contact methods such as compressed air | Some loose deposits | Limited effectiveness against adhered contamination |
| Natural rain | Weather-dependent removal | Uncertain timing, uneven or incomplete cleaning, persistent deposits |

Commercial examples include [Kärcher's water-fed cleaning equipment](https://www.karcher.com/us/en/commercial/isolar-photovoltaic-and-solar-panel-cleaning-solutions) and [Ecoppia's water-free robotic systems](https://www.ecoppia.com/technology). These show available approaches, not a recommendation for every farm.

Cleaning must follow the actual module manufacturer's requirements. Canadian Solar's manual discusses wet cleaning and compressed air, cautions against unsuitable dry rubbing or scraping, and requires attention to rotating-brush compatibility. Avoid turning one manufacturer's instructions into a generic prescription for all modules. [Canadian Solar installation manual, 2025](https://static.csisolar.com/wp-content/uploads/sites/2/2025/04/25103709/CS_Installation-Manual_PV-Modules_EU-v2.8-EN.pdf)

More frequent cleaning is not automatically better. An 18-month Doha study compared robotic cleaning across multiple module and coating types and found different susceptibility to abrasion-related loss. The inspected publisher abstract supports checking the specific cleaner/module combination; it does not establish a universal lifetime penalty for robotic or dry cleaning. [Figgis et al., Abrasion of PV Antireflective Coatings by Robot Cleaning, 2024](https://ieeexplore.ieee.org/abstract/document/10568306)

### 6.5 Choosing clean, test, or wait

Our proposed decision should compare alternatives over an explicit future period:

**Expected value of an action = additional saleable exported energy × applicable energy value − incremental intervention costs.**

This is a simplified planning calculation, not a quoted site tariff or complete financial model. Include travel, labor, water, access, and any operating interruption where relevant. Consider uncertainty in dirt removal, re-soiling, rain, and how long the improvement lasts.

Distinguish the alternatives:

- **Clean now:** evidence supports a removable loss and the expected benefit justifies the work.
- **Clean a representative section and test:** the cause, removable fraction, or wider benefit is uncertain.
- **Wait and reassess:** rain, low expected benefit, operating restrictions, or insufficient evidence make waiting reasonable.
- **Investigate another cause:** the electrical pattern, inspection, or failed cleaning test contradicts soiling.

Cleaning-scheduling research explicitly models weather uncertainty and operating costs; its optimized benefits are model results, not proof that our agents will realize the same gains. [González-Castillo et al., 2023](https://www.sciencedirect.com/science/article/pii/S2352467723001558)

The comparison should use incremental AC export. If an inverter or grid limit already caps delivery, removing a DC loss may produce little additional export during those intervals. Any result should distinguish measured post-work energy from the estimated energy that would otherwise have been produced.

## 7. What a drone can contribute—and what remains uncertain

### 7.1 Different inspections answer different questions

| Evidence | Useful question | What it does not establish by itself |
| --- | --- | --- |
| RGB images | Are deposits, vegetation, shading, or visible damage present? | Exact electrical loss or an internal defect |
| Radiometric infrared images | Are there abnormal temperature patterns under the recorded conditions? | One uniquely identified cause or guaranteed recoverable energy |
| I–V measurements | How does electrical behavior differ from the expected curve? | Every physical cause without other context |
| Electroluminescence, using specialized equipment | Are cell-level defects visible through their electrical response? | Their complete effect on normal exported production |
| Ground inspection and targeted electrical tests | Are hidden connections, cables, or specific circuits abnormal? | Whole-farm health from a limited sample |

These methods are complementary. Infrared and electroluminescence have different acquisition requirements and interpretations. [IEA PVPS, IR and EL imaging for field applications](https://iea-pvps.org/key-topics/review-on-ir-and-el-imaging-for-pv-field-applications/)

A 10 MW plant study cross-checked aerial thermal findings with field electrical and electroluminescence evidence when evaluating warranty eligibility. The accessible abstract supports that distinction; it does not justify replacing every thermally unusual module. [Rane et al., 2025](https://www.sciencedirect.com/science/article/abs/pii/S305047592500137X)

### 7.2 Thermal patterns depend on the measurement conditions

A thermal camera infers temperature from radiation. Reflections, viewing angle, emissivity assumptions, wind, changing sunlight, and spatial resolution can alter the observation. A bright patch is not automatically a defective cell.

Vergura's field examples show apparent aerial temperature differences that were not supported by closer checks, and patterns affected by camera position. A different view or a repeat inspection under suitable conditions may be the appropriate next step. Poorly captured detail cannot be reconstructed reliably by simply asking the model to be more confident. [Vergura, Criticalities of Outdoor Infrared Inspection, 2022](https://www.mdpi.com/1996-1073/15/14/5086)

For our project, Field Ops should retain the capture time, sensor type, asset association, available operating conditions, and any reason the frame is inconclusive. An ordinary colorized image without radiometric metadata should not be treated as a precise temperature measurement.

### 7.3 Localization and context are part of the inspection result

A mapping study covered **35,084 modules across four open-space plants and one rooftop installation**. Absolute geographical errors were materially larger than relative errors within a row. Repetitive rows and overlapping views make duplicate or misplaced findings an operational concern.

The same study illustrates why small normalized image crops can miss uniformly hotter modules or string-level patterns that become apparent in wider temperature context. A cropped module and a whole-string view can support different conclusions. [Bommes et al., Georeferencing of Photovoltaic Modules, arXiv:2204.02733](https://arxiv.org/html/2204.02733v1)

**Project implication:** preserve the wider scene as well as selected detail. Associate evidence with a stable asset identifier and the electrical map. Geographic location alone does not establish which inverter input owns a module.

### 7.4 Vision performance must not be confused with field validation

Research using images from multiple farms found that performance changed across plants and that small hotspots and diode anomalies could be missed. Repeated video views also require careful separation during evaluation so the same module does not effectively appear in both training and testing. [Bommes et al., Anomaly Detection in IR Images, arXiv:2112.02922](https://arxiv.org/html/2112.02922v1)

For this hackathon, real vision calls demonstrate how evidence enters an investigation. Generated frames and simulated faults cannot establish a real-farm detection accuracy or savings rate. A normal-looking aerial image also cannot clear components hidden beneath the modules.

Commercial-scale aerial research describes acquisition and upload delays that can exceed image-processing time. Its 6,155-site pipeline used mainly crewed aircraft, with drones where appropriate; it should not be described as a drone-only trial. [Corley et al., Aerial Infrared Health Monitoring at Scale, arXiv:2503.02128](https://arxiv.org/html/2503.02128v1)

Our drone capability should serve a diagnostic question. Automatically ordering more imagery is not always the fastest path to resolution.

## 8. What poor maintenance costs, and what a well-operated farm does differently

### 8.1 Losses extend beyond a stopped inverter

Poor operation can leave recoverable underproduction unresolved, allow a recurring fault to consume repeated visits, or misdirect work toward the wrong component. It can also compromise the records needed to support warranties and later diagnosis.

The consequences to consider are:

- **Lost energy and revenue:** the difference between credible available export and actual delivery.
- **Longer restoration:** delays in identifying the fault, obtaining parts, arranging access, or securing specialist support.
- **Unnecessary expenditure:** ineffective cleaning, unsuitable replacement, repeat travel, or poorly prepared work.
- **Equipment damage and reliability risk:** a connection or thermal problem may require more than restoring today's output.
- **Reduced asset knowledge:** missing configuration and maintenance history makes future investigations harder.

These are categories of operating consequence, not a claim that every shortfall is avoidable by AI. The connector research and maintenance-record studies above provide concrete examples of how diagnosis and work coordination affect them.

**Illustrative arithmetic, not a measured farm:** suppose an affected block would otherwise export 4 MWh per day in the prevailing conditions. A persistent 10% recoverable deficit over 20 comparable days represents 8 MWh. The financial consequence depends on the actual energy value and contract. A real calculation must account for changing conditions, limits, outages, and uncertainty rather than assume constant daily production.

The relevant quantity is the area between actual export and a defensible counterfactual over time. It is not simply “installed MW × outage hours,” and a modeled loss estimate is not the same as a measured recovery.

### 8.2 Good operations are visible in decisions and outcomes

| Dimension | Strong operation | Weak operation |
| --- | --- | --- |
| Understanding performance | Explains losses against credible weather and operating expectations | Treats being online as sufficient |
| Evidence quality | Knows which sensors, images, and records are trustworthy | Converts every alarm into an assumed physical defect |
| Investigation | Narrows causes and selects the next useful check | Repeats generic tests or immediately replaces the reporting device |
| Work preparation | Provides the right asset, evidence, history, parts, and expertise | Sends a poorly scoped visit |
| Prioritization | Weighs consequences, recoverable energy, costs, and practical constraints | Treats every alert identically |
| Closure | Confirms the outcome and tracks recurrence | Equates a closed ticket with a resolved loss |

This is our synthesis, not an industry certification or universal ranking. Farms should be compared with regard to resource, design, age, measurement definitions, and operating restrictions.

A 100,000-system reliability study found that recorded failure frequency and production consequences differed across system sizes; utility-scale sites could experience more reported component failures yet lower production impacts. The authors point to monitoring and O&M as a likely explanation, not a controlled proof of causation. Counting alerts alone is a poor measure of maintenance quality. [Jordan et al., PV field reliability status, 2020](https://onlinelibrary.wiley.com/doi/10.1002/pip.3262)

Maintenance economics research on fixed-tilt ground-mounted plants also shows that travel, spare parts, configuration, and energy value can change the preferred intervention strategy. These are scenario-dependent simulation results. There is no universal rule that the fastest possible visit is always the most economical response. [Peters and Madlener, 2017](https://www.sciencedirect.com/science/article/pii/S0306261917304579)

## 9. The operational gap our agents should address

The research supports a specific gap: **evidence is fragmented across monitoring, weather, electrical maps, images, equipment documents, and work history, while someone must keep the investigation moving to a justified conclusion.**

Existing analytics can detect many abnormalities. A visual model can identify suspicious regions. Neither automatically resolves whether the reference data are trustworthy, which component is responsible, what intervention is worthwhile, and whether that intervention worked.

Our proposed contribution is continuity across those decisions.

### 9.1 Three agents with distinct responsibilities

| Agent | Responsibility | What a useful result contains |
| --- | --- | --- |
| **Farm Manager** | Own the case; coordinate specialists; prioritize next steps; provide incident updates and daily summaries to the operator | Established findings, unresolved questions, current action, estimated consequence with assumptions, and outcome |
| **Platform Engineer** | Interpret telemetry/weather; check data quality and constraints; localize loss; compare explanations; verify recovery | Evidence for and against each explanation, affected electrical scope, confidence limits, and post-action assessment |
| **Field Ops Manager** | Choose useful inspection/tests; analyze selected frames with vision tools; prepare and execute simulated crew actions | Correct asset association, observations with limitations, work performed, and evidence returned for verification |

The latest brainstorm has three agents: one coordinator and two specialists. Drone/image analysis is a capability used by Field Ops; it does not require a fourth managerial agent.

All three need a shared investigation record. It should preserve facts separately from hypotheses, retain unsuccessful attempts, and connect evidence to assets and time. Numerical models and device data should supply calculations; the agents interpret their meaning and coordinate the next step.

### 9.2 How the four initial situations use the same investigation

| Situation | Main uncertainty | Appropriate investigation/action | What establishes the outcome |
| --- | --- | --- | --- |
| Dirty panels | Is the loss removable contamination, and where is cleaning worthwhile? | Compare weather-adjusted behavior, images, and history; choose targeted test, cleaning, or wait | A credible normalized improvement, or evidence that cleaning did not resolve the loss |
| Faulty panel or string | Which circuit/component is affected, and which explanations remain plausible? | Localize electrically; use relevant images, ground checks, or electrical tests; simulate justified service | Restored branch behavior and supported production recovery |
| Inverter issue | Internal equipment problem, external circuit issue, operating limit, or bad telemetry? | Reconcile alarms, temperatures, input/output, commands, meter evidence, and history; simulate appropriate service | Stable intended operation with the affected output recovered |
| Weather-related false alarm | Does weather adequately explain the change? | Check irradiance, temperature, operating limits, and comparable equipment; wait/reassess if supported | No unexplained deficit under the applicable conditions; persistent discrepancies remain open |

These are investigation categories, not four guaranteed success scripts. A dirty-panel case can reveal an additional electrical problem. An inverter alarm can lead to a connector inspection. A weather explanation can be rejected when the residual loss persists.

### 9.3 A concrete example of the intended behavior

A monitored branch falls below its credible expected contribution while its inverter stays online. Platform Engineer checks data quality, operating restrictions, and comparable branches before estimating a local deficit.

Field Ops reviews relevant frames. Deposits are visible, but the image cannot quantify the removable loss. The agents choose a simulated cleaning test on a representative affected area. Platform Engineer compares the subsequent electrical behavior under suitable conditions.

If the improvement supports the hypothesis, Farm Manager can justify further targeted cleaning and track its outcome. If the discrepancy remains, the case continues with another explanation and test. If measurements are too noisy to decide, the system says verification is inconclusive.

This is how the agents could help a farm perform better: shorten avoidable investigation delays, prepare more useful field work, avoid unsupported interventions, preserve operational knowledge, and prevent premature closure. Those are objectives to demonstrate, not established performance claims.

## 10. Research selection and limits

This expanded review screened **55 distinct papers/preprints and five technical research reports**, counting journal/arXiv versions of the same work once. Three subagents covered electrical fault diagnosis, aerial/field inspection, and fleet performance/O&M; the parent review covered soiling and cleaning. Relevant methods, results, and limitations were read in selected accessible full texts. Other records were screened through primary-source abstracts or available excerpts. This is not a claim that every one of the 60 publications was read cover to cover.

Only findings relevant to this project's farm and investigation loop appear above. Sources are linked beside the claims they support. The brief excludes unrelated battery, generic agent, grid-benchmark, drone-navigation, and repowering material. Useful research reports, manufacturer instructions, and first-party operating evidence supplement the papers.

The strongest context comes from actual operating-plant studies and maintenance records. Simulations, controlled experiments, small systems, and abstract-only findings are labeled where used. They can explain mechanisms without establishing utility-fleet prevalence or commercial savings.

We have not selected a real farm with validated equipment, sensor coverage, tariff, climate history, or maintenance records. Consequently, the project should not inherit a universal cleaning interval, fault threshold, loss percentage, or ROI from a paper. The evidence establishes why the operational problem is worth addressing; real-farm validation would be needed to establish how well our agents address it.
