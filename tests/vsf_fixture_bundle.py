"""The platform's own test history (Solar-Farm tests/conftest.py::history), as a VSF_DATA_DIR bundle.

INV-09 and EMI-01 report every 5 minutes from 09:45 (+08:00) for 40 points on 2026-11-26..29.
On 11-29 strings PV07..PV12 drop to 6.4 A, and scenario.json declares the matching soiling fault.
"""

import csv
import json
from datetime import datetime
from pathlib import Path

DATES = ("2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29")
CLOCK_START = "2026-11-29T09:45:00+08:00"


def _epoch(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp())


def write_fixture_bundle(folder: Path) -> Path:
    (folder / "history").mkdir(parents=True, exist_ok=True)
    inverter, emi = [], []
    for date in DATES:
        start = _epoch(f"{date}T09:45:00+08:00")
        for index in range(40):
            at = start + index * 300
            row = dict(collectTime=at * 1000, devName="INV-09", inverter_state=512, active_power=110, mppt_power=115.2,
                       efficiency=95.5, day_cap=100 + index * 110 / 12, total_cap=10000 + index * 110 / 12, temperature=45)
            for pv in range(1, 19):
                row[f"pv{pv}_u"] = 800
                row[f"pv{pv}_i"] = 6.4 if date == "2026-11-29" and 7 <= pv <= 12 else 8
            inverter.append(row)
            emi.append(dict(collectTime=at * 1000, devName="EMI-01", radiant_line=600, radiant_total=6, temperature=30,
                            pv_temperature=45, wind_speed=1))
    for kind, rows in (("inverter", inverter), ("emi", emi)):
        with (folder / "history" / f"{kind}_5min.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    (folder / "scenario.json").write_text(json.dumps({"faults": [dict(
        type="soiling", targets=[f"INV-09.PV{pv:02d}" for pv in range(7, 13)],
        start="2026-11-29T00:00:00+08:00", loss_ratio=.2)]}))
    return folder
