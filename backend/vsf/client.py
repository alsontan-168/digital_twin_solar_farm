"""REST access to the platform as one role, unwrapping its {ok, data} envelope."""

from typing import Any

import httpx

from .config import Role, VsfSettings

TIMEOUT_SECONDS = 15


class VsfError(Exception):
    """An ok:false envelope or a non-2xx reply from the platform."""

    def __init__(self, status: int, code: str, message: str, hint: str | None = None):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.hint = hint


def _query(values: dict[str, Any]) -> dict[str, str]:
    # Manual §1.1: omit absent filters and send lists comma-joined.
    return {key: ",".join(map(str, value)) if isinstance(value, (list, tuple)) else str(value)
            for key, value in values.items() if value is not None}


def _unwrap(response: httpx.Response) -> Any:
    try:
        body = response.json()
    except ValueError:
        raise VsfError(response.status_code, "upstream_unavailable",
                       f"The platform answered {response.status_code} without JSON.") from None
    if not response.is_success or not isinstance(body, dict) or body.get("ok") is not True:
        error = body.get("error") if isinstance(body, dict) else None
        if not isinstance(error, dict):
            error = {}
        raise VsfError(response.status_code, str(error.get("code", "upstream_unavailable")),
                       str(error.get("message", f"The platform answered {response.status_code}.")), error.get("hint"))
    return body.get("data")


class VsfClient:
    def __init__(self, settings: VsfSettings, role: Role, *, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._role: Role = role
        self._transport = transport
        self._http: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "VsfClient":
        self._http = httpx.AsyncClient(
            base_url=self._settings.url, timeout=TIMEOUT_SECONDS, trust_env=False, transport=self._transport,
            headers={"Authorization": f"Bearer {self._settings.tokens[self._role].get_secret_value()}"})
        return self

    async def __aexit__(self, *_exc) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    @property
    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            raise RuntimeError("Use VsfClient inside `async with`.")
        return self._http

    async def _send(self, method: str, path: str, **kwargs) -> Any:
        try:
            response = await self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise VsfError(503, "upstream_unavailable", f"The platform is unreachable: {type(exc).__name__}.") from None
        return _unwrap(response)

    async def get(self, path: str, **query: Any) -> Any:
        return await self._send("GET", path, params=_query(query))

    async def post(self, path: str, body: dict | None = None, *, idempotency_key: str | None = None) -> Any:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return await self._send("POST", path, json=body or {}, headers=headers)

    async def patch(self, path: str, body: dict) -> Any:
        return await self._send("PATCH", path, json=body)

    async def health(self) -> dict:
        try:
            response = await self.http.get("/health", headers={"Authorization": ""})
        except httpx.HTTPError as exc:
            raise VsfError(503, "upstream_unavailable", f"The platform is unreachable: {type(exc).__name__}.") from None
        if not response.is_success:
            raise VsfError(response.status_code, "upstream_unavailable", "The platform health check failed.")
        return response.json()
