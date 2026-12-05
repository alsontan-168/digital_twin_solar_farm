"""Where the platform is and which role tokens this app holds."""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, get_args

from pydantic import SecretStr

from ..agent_definitions import definitions

Role = Literal["pe", "ops", "mgr", "human"]
ROLES: tuple[Role, ...] = get_args(Role)
# Each agent's platform role, from its agent.json, in the platform's role order.
AGENT_ROLES: dict[str, Role] = dict(sorted(
    ((agent_id, definition.platform_role) for agent_id, definition in definitions().items()),
    key=lambda item: ROLES.index(item[1])))

DEFAULT_URL = "http://127.0.0.1:8001"
DEFAULT_PLANT = "plant-a"


class VsfConfigError(ValueError):
    """The platform settings are missing or unsafe."""


@dataclass(frozen=True)
class VsfSettings:
    url: str
    plant_id: str
    tokens: Mapping[Role, SecretStr] = field(repr=False)
    hold_clock: bool

    @classmethod
    def load(cls, env: Mapping[str, str] = os.environ) -> "VsfSettings":
        location = env.get("SOLAR_VSF_CREDENTIALS_FILE")
        if not location:
            raise VsfConfigError("Set SOLAR_VSF_CREDENTIALS_FILE to the platform role-token file.")
        path = Path(location)
        try:
            raw = json.loads(path.read_text())
        except FileNotFoundError:
            raise VsfConfigError(f"The platform credentials file {path} does not exist.") from None
        except (OSError, json.JSONDecodeError):
            raise VsfConfigError(f"The platform credentials file {path} is not readable JSON.") from None
        if not isinstance(raw, dict):
            raise VsfConfigError("The platform credentials file must map each role to its token.")
        missing = [role for role in ROLES if not isinstance(raw.get(role), str) or not raw[role]]
        if missing:
            raise VsfConfigError(f"The platform credentials file has no token for: {', '.join(missing)}.")
        if len({raw[role] for role in ROLES}) != len(ROLES):
            raise VsfConfigError("Each platform role needs a distinct token.")
        return cls(url=env.get("SOLAR_VSF_URL", DEFAULT_URL).rstrip("/"),
                   plant_id=env.get("SOLAR_VSF_PLANT_ID", DEFAULT_PLANT),
                   tokens={role: SecretStr(raw[role]) for role in ROLES},
                   hold_clock=env.get("SOLAR_VSF_HOLD_CLOCK", "0") == "1")
