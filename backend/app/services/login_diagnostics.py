"""Safe, fixed diagnostics for failed pre-session logins."""

import logging

from sqlalchemy.exc import OperationalError, ProgrammingError, SQLAlchemyError


logger = logging.getLogger(__name__)

DATAHUB_KINDS = frozenset({
    "configuration", "timeout", "network", "authorization", "http", "service", "schema",
})
DATAHUB_SCHEMA_REASONS = frozenset({
    "invalid_json", "not_object", "missing_access_token", "empty_access_token",
    "not_array", "item_not_object", "empty_sso",
    *(f"missing_{field}" for field in ("sso", "name", "phone", "email", "instName")),
    *(f"invalid_type_{field}" for field in ("sso", "name", "phone", "email", "instName")),
})
SAFE_DETAILS = frozenset({
    "identity", "unexpected", "eligibility_query_failed", "audit_write_failed",
    "oauth_redirect_failed", "oauth_exchange_failed", "session_init_failed",
})
FAILURE_AREAS = frozenset({"training", "eligibility", "whitelist", "admin", "audit", "oauth", "session"})
FAILURE_KINDS = frozenset({"db_operational_error", "db_programming_error", "db_error", "unexpected"})


def stage_for_error_code(error_code: str | None) -> str | None:
    if error_code is None:
        return None
    if error_code == "LOGIN_AUDIT_UNAVAILABLE":
        return "audit"
    if error_code == "LOGIN_SESSION_UNAVAILABLE":
        return "session"
    if error_code in {"LOGIN_NOT_ELIGIBLE", "LOGIN_ELIGIBILITY_UNAVAILABLE"}:
        return "eligibility"
    if error_code.startswith("TRAINING_"):
        return "training"
    if error_code.startswith("OAUTH_") or error_code == "LOGIN_REDIRECT_UNAVAILABLE":
        return "oauth"
    return "unknown"


def safe_audit_detail(detail: str | None) -> str | None:
    if detail is None:
        return None
    if detail in SAFE_DETAILS or detail in DATAHUB_KINDS:
        return detail
    parts = detail.split(":")
    if len(parts) == 3:
        stage, kind, reason = parts
        if stage in {"token", "list"} and kind == "schema" and reason in DATAHUB_SCHEMA_REASONS:
            return detail
    if ":" in detail:
        stage, kind = detail.split(":", 1)
        if stage in {"token", "list"} and kind in DATAHUB_KINDS:
            return detail
        if detail == "eligibility:no_match":
            return detail
        if stage in FAILURE_AREAS and kind in FAILURE_KINDS:
            return detail
    return "unknown"


def exception_detail(area: str, exc: Exception) -> str:
    if area not in FAILURE_AREAS:
        raise ValueError("unsupported diagnostic area")
    if isinstance(exc, OperationalError):
        kind = "db_operational_error"
    elif isinstance(exc, ProgrammingError):
        kind = "db_programming_error"
    elif isinstance(exc, SQLAlchemyError):
        kind = "db_error"
    else:
        kind = "unexpected"
    return f"{area}:{kind}"


def log_login_failure(*, request_id: str, error_code: str, detail: str | None = None) -> None:
    logger.warning(
        "login_failure request_id=%r stage=%s error_code=%s detail=%s",
        request_id,
        stage_for_error_code(error_code),
        error_code,
        safe_audit_detail(detail),
    )
