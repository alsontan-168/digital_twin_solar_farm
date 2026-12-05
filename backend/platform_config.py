import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from os import environ


@dataclass(frozen=True)
class PlatformLimits:
    # USD per million tokens, equivalently whole microdollars per token. These
    # are accounting ceilings for the proxy, whose invoice is unavailable.
    version: str = "platform-limits-v6"
    pricing_version: str = "cli-proxy-conservative-ceiling-v3"
    model: str = "gpt-6.2-sol"
    effort: str = "high"
    tier: str = "fast"
    input_usd_per_million: int = 15
    output_usd_per_million: int = 90
    # A request whose input passes 272,000 tokens bills all of it at 2x input and 1.5x output.
    long_context_tokens: int = 272_000
    long_input_usd_per_million: int = 30
    long_output_usd_per_million: int = 135
    # gpt-6.2-sol: a 1,050,000-token window taking at most 922,000 input tokens. Measured on the CLI
    # Proxy on 2026-12-04: 899,891 input tokens accepted, 939,931 refused with context_too_large.
    input_target: int = 922_000
    context_window: int = 1_050_000
    response_reserve: int = 3_200
    safety_margin: int = 2_048
    # The user raised the turn limit to 50 on 2026-12-04: a 12-turn hourly check used its last turn on its write and
    # failed with no turn left to answer. The tool budget, case totals and deadline grow with it so they never stop
    # a run first. Chat keeps its own 12-turn, 24-tool limit (operations_runtime).
    root_turns: int = 50
    root_tools: int = 100
    case_starts: int = 12
    case_turns: int = 300
    case_tools: int = 750
    # Dollar stops per case and per UTC day. None means unlimited: on 2026-12-04 the user removed them.
    # Spend is still reserved, accounted and shown. SOLAR_PLATFORM_*_MICROUSD sets a cap again.
    case_microusd: int | None = None
    workspace_microusd: int | None = None
    consecutive_failures: int = 2
    inactivity_seconds: float = 60
    request_seconds: float = 120
    root_seconds: float = 900

    def __post_init__(self):
        if not 0 < self.inactivity_seconds <= self.request_seconds <= 180 or not 0 < self.root_seconds <= 900:
            raise ValueError("Invalid Platform request or root deadline.")
        if min(self.input_usd_per_million, self.output_usd_per_million, self.response_reserve, self.safety_margin) <= 0:
            raise ValueError("Platform requires positive pricing and context reserves.")
        if min(self.root_turns, self.consecutive_failures, self.input_target, self.context_window) <= 0:
            raise ValueError("Platform requires positive model capacities and a failure threshold.")
        if min(self.root_tools, self.case_starts, self.case_turns, self.case_tools) < 0 or any(
                cap is not None and cap < 0 for cap in (self.case_microusd, self.workspace_microusd)):
            raise ValueError("Platform allowances cannot be negative.")
        if not 0 < self.long_context_tokens or min(self.long_input_usd_per_million,
                                                    self.long_output_usd_per_million) <= 0:
            raise ValueError("Platform requires positive long-context pricing.")

    @property
    def input_budget(self) -> int:
        return min(self.input_target, self.context_window - self.response_reserve - self.safety_margin)

    @property
    def config_stamp(self) -> str:
        data = json.dumps(asdict(self), sort_keys=True).encode()
        return f"{self.version}:{sha256(data).hexdigest()[:12]}"

    @property
    def pricing_stamp(self) -> str:
        return (f"{self.pricing_version}:{self.input_usd_per_million}:{self.output_usd_per_million}:"
                f"{self.long_context_tokens}:{self.long_input_usd_per_million}:{self.long_output_usd_per_million}")

    @classmethod
    def configured(cls):
        # Set before the deployment starts. Both versions are copied onto receipts.
        options = {}
        for name in (
            "input_usd_per_million", "output_usd_per_million", "input_target", "context_window",
            "response_reserve", "safety_margin", "root_turns", "root_tools", "case_starts", "case_turns",
            "case_tools", "case_microusd", "workspace_microusd", "consecutive_failures",
        ):
            if value := environ.get(f"SOLAR_PLATFORM_{name.upper()}"):
                options[name] = int(value)
        for name in ("inactivity_seconds", "request_seconds", "root_seconds"):
            if value := environ.get(f"SOLAR_PLATFORM_{name.upper()}"):
                options[name] = float(value)
        for name in ("version", "pricing_version"):
            if value := environ.get(f"SOLAR_PLATFORM_{name.upper()}"):
                options[name] = value
        # The model and service tier follow the model endpoint's settings (OPENAI_MODEL, OPENAI_SERVICE_TIER).
        from .model_proxy import setting
        for name, variable in (("model", "OPENAI_MODEL"), ("tier", "OPENAI_SERVICE_TIER")):
            if value := setting(variable):
                options[name] = value
        return cls(**options)


class DiagnosisHalt(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
