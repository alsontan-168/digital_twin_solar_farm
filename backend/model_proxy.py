"""Where agent model calls go: the local CLI Proxy or OpenAI's API, read from the environment or the git-ignored .env."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
OPENAI_HOST = "api.openai.com"


@dataclass(frozen=True, repr=False)
class ProxySettings:
    base_url: str
    key: str

    @classmethod
    def load(cls):
        url = setting("OPENAI_BASE_URL") or ""
        key = setting("OPENAI_API_KEY")
        try:
            parsed = urlsplit(url)
            port = parsed.port
        except ValueError:
            return None
        if not key or parsed.username or parsed.password or parsed.query or parsed.fragment:
            return None
        if parsed.path.rstrip("/") != "/v1":
            return None
        local = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        # OpenAI's own API, with an API key: only over https and only to OpenAI's host.
        openai = parsed.scheme == "https" and parsed.hostname == OPENAI_HOST and port is None
        return cls(url, key) if local or openai else None


def setting(name: str) -> str | None:
    """A model setting from the environment, else from the git-ignored .env."""
    return os.environ.get(name) or dotenv_values(ENV_FILE, interpolate=False).get(name) or None
