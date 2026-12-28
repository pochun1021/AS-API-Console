"""Fail-closed DataHub access. The list endpoint contract awaits confirmation."""

from enum import StrEnum

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.outbound import validate_outbound_url


class DataHubErrorKind(StrEnum):
    CONFIGURATION = "configuration"
    TIMEOUT = "timeout"
    NETWORK = "network"
    AUTHORIZATION = "authorization"
    HTTP = "http"
    SERVICE = "service"
    SCHEMA = "schema"


class DataHubError(RuntimeError):
    def __init__(
        self, kind: DataHubErrorKind, *, stage: str | None = None, reason: str | None = None
    ) -> None:
        self.kind = kind
        self.stage = stage
        self.reason = reason
        super().__init__(kind.value)


class DataHubClient:
    """Return only SSO identifiers; never retain or log the response or token."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.transport = transport

    def fetch_incomplete_sso(self) -> frozenset[str]:
        settings = self.settings
        token_url = self._url(settings.datahub_token_url, "DATAHUB_TOKEN_URL", stage="token")
        list_url = self._url(settings.datahub_list_url, "DATAHUB_LIST_URL", stage="list")
        client_id = self._required(settings.datahub_client_id, stage="token")
        client_secret = self._required(settings.datahub_client_secret, stage="token")
        method = (settings.datahub_list_method or "").strip().upper() or "GET"
        if method not in {"GET", "POST"} or settings.datahub_timeout_seconds <= 0:
            raise DataHubError(DataHubErrorKind.CONFIGURATION, stage="list")

        form = {
            "systemName": "opendatacenter",
            "user": client_id,
            "action": "GET",
            "object": "/read/notfinish.json",
        }
        with httpx.Client(
            timeout=settings.datahub_timeout_seconds,
            follow_redirects=False,
            transport=self.transport,
        ) as client:
            token_response = self._request(
                client,
                "GET",
                token_url,
                stage="token",
                json={"clientId": client_id, "clientSecret": client_secret},
            )
            token_payload = self._json(token_response, stage="token")
            if isinstance(token_payload, dict) and "errMsg" in token_payload:
                raise DataHubError(DataHubErrorKind.SERVICE, stage="token")
            if not isinstance(token_payload, dict):
                raise DataHubError(DataHubErrorKind.SCHEMA, stage="token", reason="not_object")
            if not isinstance(token_payload.get("accessToken"), str):
                raise DataHubError(DataHubErrorKind.SCHEMA, stage="token", reason="missing_access_token")
            token = token_payload["accessToken"]
            if not token.strip():
                raise DataHubError(DataHubErrorKind.SCHEMA, stage="token", reason="empty_access_token")
            list_response = self._request(
                client,
                method,
                list_url,
                stage="list",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                files={name: (None, value) for name, value in form.items()},
            )
            payload = self._json(list_response, stage="list")

        if isinstance(payload, dict) and "errMsg" in payload:
            raise DataHubError(DataHubErrorKind.SERVICE, stage="list")
        if not isinstance(payload, list):
            raise DataHubError(DataHubErrorKind.SCHEMA, stage="list", reason="not_array")
        required = ("sso", "name", "phone", "email", "instName")
        identifiers: set[str] = set()
        for item in payload:
            if not isinstance(item, dict):
                raise DataHubError(DataHubErrorKind.SCHEMA, stage="list", reason="item_not_object")
            for key in required:
                if key not in item:
                    raise DataHubError(DataHubErrorKind.SCHEMA, stage="list", reason=f"missing_{key}")
                if not isinstance(item[key], str):
                    raise DataHubError(DataHubErrorKind.SCHEMA, stage="list", reason=f"invalid_type_{key}")
            if not item["sso"] or not item["sso"].strip():
                raise DataHubError(DataHubErrorKind.SCHEMA, stage="list", reason="empty_sso")
            identifiers.add(item["sso"])
        return frozenset(identifiers)

    @staticmethod
    def _required(value: str | None, *, stage: str) -> str:
        if not value or not value.strip():
            raise DataHubError(DataHubErrorKind.CONFIGURATION, stage=stage)
        return value

    @staticmethod
    def _url(value: str | None, name: str, *, stage: str) -> str:
        try:
            return validate_outbound_url(value, config_name=name)
        except (ApiError, OSError) as exc:
            raise DataHubError(DataHubErrorKind.CONFIGURATION, stage=stage) from exc

    @staticmethod
    def _request(client: httpx.Client, method: str, url: str, *, stage: str, **kwargs) -> httpx.Response:
        try:
            response = client.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise DataHubError(DataHubErrorKind.TIMEOUT, stage=stage) from exc
        except httpx.RequestError as exc:
            raise DataHubError(DataHubErrorKind.NETWORK, stage=stage) from exc
        if response.status_code in {401, 403}:
            raise DataHubError(DataHubErrorKind.AUTHORIZATION, stage=stage)
        if not 200 <= response.status_code < 300:
            raise DataHubError(DataHubErrorKind.HTTP, stage=stage)
        return response

    @staticmethod
    def _json(response: httpx.Response, *, stage: str) -> object:
        try:
            return response.json()
        except ValueError as exc:
            raise DataHubError(DataHubErrorKind.SCHEMA, stage=stage, reason="invalid_json") from exc
