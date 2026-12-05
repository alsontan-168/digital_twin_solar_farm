import asyncio
import json
from contextlib import aclosing
from dataclasses import replace
from time import monotonic

import httpx
from agents import OpenAIResponsesModel

from .ai_spend import accounted_usage, reservation_charge
from .memory_context import FACT_PREFIX
from .platform_config import DiagnosisHalt
from .platform_contracts import PlatformRequest, PlatformUsage
from .platform_ledger import CaseReservationRefusal, check_next_tool, reserve_request, update_request
from .storage import connect

OPTIONAL_PREFIX = "Optional older case observations\n"
OPTIONAL_CHAT_PREFIX = "Optional completed conversation exchanges\n"
MAX_PARTIAL_CHARS = 15_000
IMAGE_TOKEN_CEILING = 24_000
TERMINAL_EVENTS = {"response.completed", "response.failed", "response.incomplete"}
TIMEOUT_DETAIL = "Platform diagnosis exceeded its useful-activity, request or root deadline."


def input_ceiling(value) -> tuple[int, int]:
    """Bound input tokens from above: two UTF-8 bytes per token plus the maximum per-image overhead.

    Tokenizers average three to four bytes per token on English and JSON, and never fewer than
    one byte. Half a token per byte keeps the count above the provider's, so a request is never
    billed above its reservation, without spending the window on bytes no model reads.
    """
    images = 0

    def strip_images(item):
        nonlocal images
        if isinstance(item, list):
            return [strip_images(child) for child in item]
        if not isinstance(item, dict):
            return item
        if item.get("type") == "input_image":
            images += 1
            return {key: child for key, child in item.items() if key not in ("image_url", "file_id")}
        return {key: strip_images(child) for key, child in item.items()}

    text = json.dumps(strip_images(value), ensure_ascii=False, separators=(",", ":"))
    return -(-len(text.encode("utf-8")) // 2) + images * IMAGE_TOKEN_CEILING, images


def optional_item(item):
    if not isinstance(item, dict) or item.get("role") != "user":
        return False
    content = item.get("content")
    if isinstance(content, str):
        return content.startswith((OPTIONAL_PREFIX, OPTIONAL_CHAT_PREFIX, FACT_PREFIX))
    return (
        isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict)
        and content[0].get("type") == "input_text"
        and content[0]["text"].startswith((OPTIONAL_PREFIX, OPTIONAL_CHAT_PREFIX, FACT_PREFIX))
    )


def has_remote_input(item):
    if isinstance(item, list):
        return any(has_remote_input(child) for child in item)
    if isinstance(item, dict):
        if item.get("type") in ("item_reference", "input_file"):
            return True
        if item.get("type") == "input_image" and not (item.get("image_url") or "").startswith("data:image/"):
            return True
        return any(has_remote_input(child) for child in item.values())
    return False


class TrimOptional(Exception):
    pass


class PlatformTrace:
    """One model run's requests, deadlines and streamed output. A subclass binds it to its task ledger."""

    def __init__(self, path, assignment, limits):
        self.path = path
        self.scope = assignment.scope
        self.limits = limits
        self.root_deadline = assignment.deadline
        self.io_deadline: float | None = None
        self.request_deadline = self.root_deadline
        self.correction_deadline = self.root_deadline
        self.correction_pending = False
        self.requests: list[PlatformRequest] = []
        self.halt: DiagnosisHalt | None = None
        self.output = ""
        self.terminal_text = False
        self.trimmed = False
        self.optional_sent = False
        self.published = 0.0
        self.last_input = []

    def require_active(self, db):
        raise NotImplementedError

    def input_cost(self, body):
        return input_ceiling(body)

    def request_extras(self):
        return {}

    def publish_tools(self, db, owner, attempts):
        raise NotImplementedError

    def fail(self, code, detail):
        if self.halt is None:
            self.halt = DiagnosisHalt(code, detail)
        return self.halt

    @property
    def expires_at(self):
        return min(self.correction_deadline, self.io_deadline if self.io_deadline is not None else self.root_deadline)

    def check_time(self):
        if monotonic() >= self.expires_at:
            raise self.fail("timeout", TIMEOUT_DETAIL)
        if self.halt:
            raise self.halt

    def tools_available(self, *, can_finish):
        with connect(self.path) as db:
            self.require_active(db)
            try:
                check_next_tool(db, self.scope, self.limits)
            except DiagnosisHalt as exc:
                if not can_finish:
                    raise self.fail(exc.code, str(exc)) from None
                return False
        return True

    async def outgoing(self, request: httpx.Request):
        self.check_time()
        body = json.loads(request.content)
        if (not body.get("stream") or body.get("model") != self.limits.model
                or body.get("max_output_tokens") != self.limits.response_reserve):
            raise self.fail("provider_error", "The request did not match the configured streaming and output bounds.")
        if (any(body.get(key) for key in ("previous_response_id", "conversation", "prompt"))
                or has_remote_input(body["input"])
                or any(tool.get("type") != "function" for tool in body.get("tools", []))):
            raise self.fail("context_limit", "Uncounted remote context is outside this diagnostic's scope.")
        count, images = self.input_cost(body)
        optional = any(optional_item(item) for item in body["input"])
        if count > self.limits.input_budget:
            if optional:
                raise TrimOptional
            raise self.fail("context_limit", "Protected task context exceeds the model input budget.")
        reserve = reservation_charge(self.limits, count, self.limits.response_reserve)
        receipt = PlatformRequest(
            number=len(self.requests) + 1, model_requested=body["model"], effort=body["reasoning"]["effort"],
            service_tier_requested=body.get("service_tier"), input_token_ceiling=count,
            input_budget=self.limits.input_budget, response_token_ceiling=self.limits.response_reserve, image_count=images,
            config_version=self.limits.config_stamp, pricing_version=self.limits.pricing_stamp,
            input_ceiling_usd_per_million=self.limits.input_usd_per_million,
            output_ceiling_usd_per_million=self.limits.output_usd_per_million,
            reserved_microusd=reserve, accounted_microusd=reserve,
            **self.request_extras(),
        )
        refusal = None
        try:
            with connect(self.path) as db, db:
                db.execute("BEGIN IMMEDIATE")
                self.require_active(db)
                self.check_time()
                try:
                    reserve_request(db, self.scope, self.limits, receipt)
                except CaseReservationRefusal as exc:
                    db.execute("""
                        UPDATE platform_roots SET controls = json_set(controls, '$.unfunded_request_microusd', ?)
                        WHERE id = ? AND outcome IS NULL
                    """, (exc.required_microusd, self.scope.root_id))
                    refusal = exc
        except DiagnosisHalt as exc:
            raise self.fail(exc.code, str(exc)) from None
        if refusal:
            raise self.fail(refusal.code, str(refusal))
        self.requests.append(receipt)
        if self.correction_pending:
            self.output = ""
            self.correction_pending = False
        self.last_input = body["input"]
        self.optional_sent |= optional
        self.terminal_text = False

    async def incoming(self, response: httpx.Response):
        receipt = self.requests[-1]
        receipt.http_status = response.status_code
        self.update(receipt)
        if response.is_error:
            await response.aclose()
            raise self.fail("provider_error", f"The model endpoint returned HTTP {response.status_code}.")

    def spend_step_allowance(self, allowance):
        from .platform_ledger import spend_step_allowance

        with connect(self.path) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self.require_active(db)
            self.check_time()
            return spend_step_allowance(db, getattr(self.scope, 'tool_tree_id', self.scope.root_id), allowance)

    def begin_correction(self):
        from .platform_ledger import spend_step_allowance

        self.correction_deadline = self.request_deadline
        with connect(self.path) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self.require_active(db)
            self.check_time()
            if not spend_step_allowance(db, self.scope.root_id, 'structured_output_correction'):
                return False
            if self.output:
                db.execute("""
                    UPDATE platform_roots SET controls = json_set(controls, '$.pre_correction_output', ?)
                    WHERE id = ? AND outcome IS NULL
                """, (self.output, self.scope.root_id))
        self.correction_pending = True
        return True

    def update(self, receipt):
        # Reconcile only this request's pre-existing reservation, including after reset.
        with connect(self.path) as db, db:
            update_request(db, self.scope, receipt)

    def terminal(self, event, audit_batch):
        response = event.response
        row = self.requests[-1]
        row.response_id = response.id
        row.response_status = response.status or event.type.removeprefix("response.")
        row.model_returned = response.model
        row.service_tier_returned = response.service_tier
        usage = response.usage
        amount = accounted_usage(self.limits, usage.input_tokens, usage.output_tokens, usage.total_tokens) if usage else None
        if amount is not None:
            row.usage = PlatformUsage(
                input_tokens=usage.input_tokens, output_tokens=usage.output_tokens, total_tokens=usage.total_tokens,
                cached_input_tokens=getattr(usage.input_tokens_details, "cached_tokens", None),
                reasoning_tokens=getattr(usage.output_tokens_details, "reasoning_tokens", None),
            )
            row.accounted_microusd = amount
            row.usage_over_reserve = (
                amount > row.reserved_microusd
                or usage.input_tokens > row.input_token_ceiling + self.limits.safety_margin
                or usage.output_tokens > row.response_token_ceiling
            )
        self.update(row)
        # A late terminal may reconcile an existing reservation. Its model
        # output and any proposed tools are accepted only inside the deadlines.
        self.check_time()
        breach = None
        if row.usage_over_reserve:
            breach = DiagnosisHalt("usage_over_reserve",
                                   "Provider usage exceeded the reserved allowance. The full known debit was retained.")
        failure = None
        if event.type != "response.completed":
            if getattr(response.incomplete_details, "reason", None) == "max_output_tokens":
                failure = DiagnosisHalt("output_limit", "The provider exhausted the reserved output tokens.")
            else:
                failure = DiagnosisHalt("provider_error", "The provider ended the Platform response without completion.")
        audit_batch((output for output in response.output if output.type == "function_call"), blocked=breach or failure)
        self.check_time()
        if breach:
            raise self.fail(breach.code, str(breach))
        content = [item for output in response.output if output.type == "message" for item in output.content]
        if any(item.type == "refusal" for item in content):
            raise self.fail("provider_refusal", "The provider refused the Platform assignment.")
        text = "".join(item.text for item in content if item.type == "output_text")
        if text:
            self.persist_partial(force=True, output=text[:MAX_PARTIAL_CHARS])
            self.terminal_text = True
            if len(text) > MAX_PARTIAL_CHARS:
                raise self.fail("output_limit", "The Platform response exceeded the output bound.")
        if failure:
            raise self.fail(failure.code, str(failure))

    def delta(self, value):
        if self.terminal_text:
            return
        output = (self.output + value)[:MAX_PARTIAL_CHARS + 1]
        if len(output) > MAX_PARTIAL_CHARS:
            self.persist_partial(force=True, output=output[:MAX_PARTIAL_CHARS])
            raise self.fail("output_limit", "The Platform response exceeded the output bound.")
        self.persist_partial(output=output)

    def persist_partial(self, *, force=False, output=None):
        raise NotImplementedError


class PlatformResponses(OpenAIResponsesModel):
    def __init__(self, client, trace, gateway):
        super().__init__(trace.limits.model, client)
        self.trace = trace
        self.gateway = gateway

    async def stream_response(self, system_instructions, input, model_settings, *args, **kwargs):
        trace = self.trace
        limits = trace.limits
        started = monotonic()
        hard_deadline = min(trace.correction_deadline, started + limits.request_seconds)
        trace.request_deadline = hard_deadline
        trace.io_deadline = min(hard_deadline, started + limits.inactivity_seconds)
        completed_items = set()
        try:
            trace.check_time()
            if not trace.tools_available(can_finish=bool(self.gateway.evidence)) or (
                self.gateway.finish_after_evidence and self.gateway.evidence
            ):
                # The final turn can still synthesize existing evidence.
                model_settings = replace(model_settings, tool_choice="none")
            while True:
                trace.check_time()
                current = input
                if trace.trimmed and isinstance(input, list):
                    current = [item for item in input if not optional_item(item)]
                stream = super().stream_response(system_instructions, current, model_settings, *args, **kwargs)
                try:
                    async with aclosing(stream):
                        while True:
                            trace.check_time()
                            try:
                                async with asyncio.timeout(trace.expires_at - monotonic()):
                                    event = await anext(stream)
                            except StopAsyncIteration:
                                trace.check_time()
                                return
                            if event.type in TERMINAL_EVENTS:
                                trace.terminal(event, self.gateway.audit_batch)
                                yield event
                                return
                            trace.check_time()
                            if event.type == "response.output_text.delta":
                                trace.delta(event.delta)
                            if useful_activity(event, completed_items):
                                trace.check_time()
                                trace.io_deadline = min(hard_deadline, monotonic() + limits.inactivity_seconds)
                            yield event
                except TrimOptional:
                    trace.trimmed = True
                    continue
        except (TimeoutError, asyncio.CancelledError):
            trace.check_time()
            raise
        finally:
            trace.io_deadline = None


def useful_activity(event, completed_items):
    if event.type == "response.output_item.done":
        item = event.item
        key = getattr(item, "id", None) or getattr(item, "call_id", None)
        if not key or key in completed_items:
            return False
        match item.type:
            case "message":
                progress = any((getattr(part, "text", "") or getattr(part, "refusal", "")).strip()
                               for part in item.content)
            case "function_call":
                progress = bool(item.call_id and item.name and item.arguments.strip())
            case "reasoning":
                progress = bool(item.encrypted_content or any(part.text.strip() for part in item.summary))
            case _:
                progress = False
        if progress:
            completed_items.add(key)
        return progress
    return event.type.startswith(("response.output_text.", "response.function_call_arguments.",
                                  "response.reasoning_text.", "response.reasoning_summary_text.")) and bool(
        getattr(event, "delta", "").strip(),
    )
