"""Model-free compaction of older tool results when a run nears its input budget.

Architecture A.6 deferred this to after the hackathon; the user moved it into v1 on 2026-12-04. Before each model
request, once the counted input passes COMPACT_AT of the budget, the oldest tool results are replaced, one by one,
with a stub holding their summary, status and every ID they named, until the input is under COMPACT_TO. The newest
KEEP_NEWEST results and every message that is not a tool result stay as they were. The agent calls the tool again
when it needs a full result back. No model call is made, and nothing but counts is logged.
"""

import json
import logging
import re
from collections.abc import Callable, Iterable
from typing import Any, cast

from agents import TResponseInputItem
from agents.run import CallModelData, ModelInputData

from .platform_model import input_ceiling

logger = logging.getLogger(__name__)

COMPACT_AT = 0.8
COMPACT_TO = 0.6
KEEP_NEWEST = 2
SUMMARY_CHARS = 280
MAX_OTHER_IDS = 24
NOTE = "Older tool result shortened to fit the context. Call the tool again for the full result."
# Platform and evidence identifiers: INC-0002, APR-0001, D-01, INV-09.PV07, INV-12.PV03.M14.
ID_TEXT = re.compile(r"\b[A-Z]{1,4}-\d{2,}(?:\.[A-Z]{1,3}\d{2,})*\b")
# The records closure, approval and recovery steps cite. A stub keeps every one of these; other IDs (devices,
# assets) are capped, because the agent can read them again.
GATE_ID = re.compile(r"(?:INC|T|APR|ANO|VT|ISO|CMD|RPT|ALM)-\d+")
EVIDENCE_KEYS = ("evidence_id", "evidence_ids", "artifact_id", "artifact_ids")


def describe(tools: Iterable[Any]) -> list[dict]:
    """The part of each tool definition a request carries, for counting."""
    return [{"name": tool.name, "description": getattr(tool, "description", ""),
             "parameters": getattr(tool, "params_json_schema", None)} for tool in tools]


def counted(instructions: str | None, items: list, tools: list[dict]) -> int:
    request = {"instructions": instructions, "input": items, "tools": tools}
    return input_ceiling(json.loads(json.dumps(request, default=str)))[0]


def _collect_ids(value: Any, found: dict[str, bool]) -> None:
    """Every ID in a result, each marked True when a gate cites it."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "id" or key.endswith(("_id", "_ids")):
                for item in child if isinstance(child, list) else [child]:
                    if isinstance(item, str) and item:
                        found[item] = found.get(item, False) or key in EVIDENCE_KEYS or bool(GATE_ID.fullmatch(item))
            _collect_ids(child, found)
    elif isinstance(value, list):
        for child in value:
            _collect_ids(child, found)
    elif isinstance(value, str):
        for match in ID_TEXT.findall(value):
            found[match] = found.get(match, False) or bool(GATE_ID.fullmatch(match))


def _first(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        if isinstance(value.get(key), str | int | float | bool):
            return value[key]
        children = value.values()
    elif isinstance(value, list):
        children = value
    else:
        return None
    for child in children:
        if (found := _first(child, key)) is not None:
            return found
    return None


def stub(output: str) -> str:
    """A tool result reduced to its summary, status and IDs. Keeps the IDs closure and approval steps cite."""
    try:
        data: Any = json.loads(output)
    except ValueError:
        data = output
    found: dict[str, bool] = {}
    _collect_ids(data, found)
    gates = [item for item, gate in found.items() if gate]
    others = [item for item, gate in found.items() if not gate]
    summary = _first(data, "summary") if not isinstance(data, str) else None
    shortened = {
        "compacted": True,
        "status": _first(data, "status") if not isinstance(data, str) else None,
        "code": _first(data, "code") if not isinstance(data, str) else None,
        "summary": str(summary if summary is not None else output)[:SUMMARY_CHARS],
        "ids": gates + others[:MAX_OTHER_IDS],
        "more_ids": len(others) - MAX_OTHER_IDS if len(others) > MAX_OTHER_IDS else None,
        "note": NOTE,
    }
    return json.dumps({key: value for key, value in shortened.items() if value is not None}, ensure_ascii=False)


def _compactable(item: Any) -> bool:
    return (isinstance(item, dict) and item.get("type") == "function_call_output"
            and isinstance(item.get("output"), str) and not item["output"].startswith('{"compacted"'))


def compact(data: ModelInputData, tools: list[dict], budget: int) -> tuple[ModelInputData, tuple[int, int, int] | None]:
    """The request input with older tool results shortened, and (pruned, before, after) when anything changed."""
    items: list[Any] = list(data.input)  # dicts in the Responses input shape; _compactable checks each one
    before = counted(data.instructions, items, tools)
    if before <= COMPACT_AT * budget:
        return data, None
    outputs = [index for index, item in enumerate(items) if isinstance(item, dict)
               and item.get("type") == "function_call_output"]
    protected = set(outputs[-KEEP_NEWEST:])
    pruned, after = 0, before
    for index in outputs:
        if index in protected or not _compactable(items[index]):
            continue
        items[index] = {**items[index], "output": stub(items[index]["output"])}
        pruned += 1
        after = counted(data.instructions, items, tools)
        if after <= COMPACT_TO * budget:
            break
    if not pruned:
        return data, None
    return ModelInputData(input=cast(list[TResponseInputItem], items), instructions=data.instructions), (
        pruned, before, after)


def compaction_filter(budget: int, run_id: str) -> Callable[[CallModelData[Any]], ModelInputData]:
    """A RunConfig.call_model_input_filter that compacts before each model request of one run."""
    def apply(call: CallModelData[Any]) -> ModelInputData:
        result, stats = compact(call.model_data, describe(call.agent.tools), budget)
        if stats:
            pruned, before, after = stats
            logger.info("Compacted %d older tool results in run %s: %d -> %d counted input tokens of %d",
                        pruned, run_id, before, after, budget)
        return result
    return apply
