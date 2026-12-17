#!/usr/bin/env python3
"""Diagnose DataHub transport and the existing Backend token/list contract."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlencode, urlsplit

try:
    from app.core.config import get_settings
    MISSING_MODULE = None
except ImportError as exc:
    get_settings = None
    MISSING_MODULE = exc.name or "Backend dependency"

STAGES = ("C01", "C02", "C03", "C04", "C05", "C06")
PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
           "http_proxy", "https_proxy", "all_proxy", "no_proxy")
WRITE_OUT = "|".join(("%{http_code}", "%{remote_ip}", "%{time_namelookup}",
                      "%{time_connect}", "%{time_appconnect}",
                      "%{time_starttransfer}", "%{time_total}"))
FIELDS = ("sso", "name", "phone", "email", "instName")
PRODUCTION_TOKEN_URL = "https://datahub.its.sinica.edu.tw/datahubcenter/accesstoken"
PRODUCTION_LIST_URL = "https://datahub.its.sinica.edu.tw/datahubcenter/read/sinicacal.json"
TOKEN_PREVIEW_BYTES = 4096
HINTS = {
    "MISSING_DEPENDENCY": "請確認 curl、Python 3.12 與 Backend 依賴已安裝；curl 須支援診斷時間欄位",
    "MISSING_CONFIGURATION": "請檢查 ENV_FILE 指向的設定檔與列出的變數；不需在命令列提供憑證",
    "UNEXPECTED_URL": "請修正正式機設定檔中的 DataHub URL 後重新執行測試",
    "DNS_ERROR": "請檢查目標主機名稱、DNS 解析與執行環境的 DNS 設定",
    "NETWORK_ERROR": "請檢查目標 IP/port、防火牆與執行環境的網路路徑",
    "PROXY_FAILURE": "請檢查此執行使用者的 Proxy/NO_PROXY 設定及 Proxy 可達性",
    "TLS_ERROR": "請檢查憑證信任鏈、主機名稱與系統時間；不要使用 --insecure",
    "TCP_TIMEOUT": "DNS 已解析但尚未建立 TCP；請檢查路由、防火牆與 connect timeout",
    "REQUEST_TIMEOUT": "TCP 已建立但未在期限內收到 HTTP 首次回應；請檢查服務或 total timeout",
    "TIMEOUT_UNDETERMINED": "現有時間資訊不足以定位；請比對 DNS、TCP、TLS 與首次回應的累積時間",
    "HTTP_ERROR": "已收到 HTTP 回應；請依狀態碼檢查端點、方法及服務狀態",
    "AUTHENTICATION_FAILURE": "請檢查 DataHub Client ID/Secret 或 Token 是否有效；不要印出憑證",
    "AUTHORIZATION_FAILURE": "請檢查 DataHub 系統名稱、名單端點及授權範圍",
    "API_ERROR": "服務已回應應用錯誤；請向 DataHub 管理者核對 API 契約與授權",
    "INVALID_JSON": "請依名單原始內容或 Token 回應診斷資訊核對 JSON 格式；Token 回應本文不會印出",
    "TOKEN_MISSING": "請核對 Token API 的 accessToken 欄位及正式回應契約",
    "INVALID_LIST_RESPONSE": "請核對名單陣列及必要欄位的回傳契約",
    "AUTH_ERROR": "請檢查 DataHub 憑證或 Token 的授權狀態",
    "LIST_API_ERROR": "請核對名單端點、權限及回應契約",
}


def report(results: dict, stage: str, status: str, reason: str = "") -> None:
    results[stage] = status
    print(f"{stage} {status}" + (f" {reason}" if reason else ""))
    if status == "FAIL":
        hint = HINTS.get(reason.split()[0])
        if hint:
            print(f"  提示：{hint}")


def endpoint(url: str | None) -> tuple[str, int, str] | None:
    parsed = urlsplit(url or "")
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None
    try:
        return parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), parsed.path or "/"
    except ValueError:
        return None


def allowed_endpoint(settings: object, url: str | None) -> bool:
    return bool(endpoint(url)) and (urlsplit(url).scheme == "https" or settings.app_env.lower() in {"dev", "test"})


def token_response_preview(raw: bytes) -> str:
    preview = raw[:TOKEN_PREVIEW_BYTES].decode("utf-8", errors="replace")
    masked = []
    in_string = False
    escaped = False
    for character in preview:
        if in_string and escaped:
            masked.append("*")
            escaped = False
        elif in_string and character == "\\":
            masked.append("*")
            escaped = True
        elif character == '"':
            masked.append(character)
            in_string = not in_string
        elif in_string and character.isspace():
            masked.append(f"<U+{ord(character):04X}>")
        elif in_string:
            masked.append("*")
        elif character in ' \n{}[],:<>':
            masked.append(character)
        elif character.isspace():
            masked.append(f"<U+{ord(character):04X}>")
        else:
            masked.append("*")
    if len(raw) > TOKEN_PREVIEW_BYTES:
        masked.append("\n<truncated>")
    return "".join(masked)


def dns_tcp(host: str, port: int, timeout: float) -> tuple[str, str]:
    resolved = []
    finished = threading.Event()

    def lookup() -> None:
        try:
            resolved.append(sorted({item[4][0] for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}))
        except socket.gaierror:
            resolved.append([])
        finally:
            finished.set()

    threading.Thread(target=lookup, daemon=True).start()
    if not finished.wait(timeout):
        return "FAIL", "TIMEOUT_UNDETERMINED DNS lookup"
    addresses = resolved[0]
    if not addresses:
        return "FAIL", "DNS_ERROR"
    for address in addresses:
        try:
            with socket.create_connection((address, port), timeout=timeout):
                return "PASS", f"resolved={','.join(addresses)} connected={address}"
        except OSError:
            pass
    return "FAIL", f"NETWORK_ERROR resolved={','.join(addresses)}"


def classify(exit_code: int, status: int, timing: list[float], connect: float, total: float) -> str:
    if exit_code == 0:
        return "PROXY_FAILURE" if status == 407 else "" if 200 <= status < 300 else "HTTP_ERROR"
    if exit_code in {5, 67}:
        return "PROXY_FAILURE"
    if exit_code == 6:
        return "DNS_ERROR"
    if exit_code == 7:
        return "NETWORK_ERROR"
    if exit_code in {35, 51, 58, 60}:
        return "TLS_ERROR"
    if exit_code == 28:
        dns, tcp, _, first, elapsed = timing
        if tcp > 0 and first == 0:
            return "REQUEST_TIMEOUT"
        if dns > 0 and tcp == 0 and connect < total and connect - 0.1 <= elapsed < total - 0.1:
            return "TCP_TIMEOUT"
        return "TIMEOUT_UNDETERMINED"
    return "NETWORK_ERROR"


def request(url: str, mode: str, connect: float, total: float, *,
            method: str = "GET", body: dict | None = None,
            token: str | None = None, form: dict | None = None,
            is_list_request: bool = False) -> tuple[int, str, object | None]:
    parts = endpoint(url)
    if parts is None:
        return 0, "MISSING_CONFIGURATION", None
    host, port, path = parts
    with tempfile.TemporaryDirectory(prefix="datahub-check-") as directory:
        response_file = Path(directory) / "response"
        args = ["curl", "--silent", "--show-error", "--output", str(response_file),
                "--write-out", WRITE_OUT, "--connect-timeout", str(connect),
                "--max-time", str(total), "--max-redirs", "0"]
        if mode == "direct":
            args += ["--noproxy", "*"]
        config = []
        if body is not None:
            payload_file = Path(directory) / "payload"
            payload_file.write_text(json.dumps(body), encoding="utf-8")
            payload_file.chmod(0o600)
            config += ['header = "Content-Type: application/json"', f'data-binary = "@{payload_file}"']
        if token is not None:
            # A Bearer token must not inject curl configuration directives.
            if not token or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~+/=" for c in token):
                return 0, "TOKEN_MISSING", None
            config.append(f'header = "Authorization: Bearer {token}"')
        if form is not None:
            config += ['header = "Content-Type: application/x-www-form-urlencoded"',
                       f'data = "{urlencode(form)}"']
        if config:
            args += ["--config", "-"]
        args += ["--request", method, url]
        try:
            process = subprocess.run(args, input="\n".join(config) + "\n" if config else None,
                                     text=True, capture_output=True, check=False)
        except OSError:
            return 0, "MISSING_DEPENDENCY", None
        fields = process.stdout.split("|")
        malformed_timing = False
        try:
            status = int(fields[0])
            remote_ip = fields[1] or "none"
            timing = [float(value) for value in fields[2:7]]
            if len(timing) != 5:
                raise ValueError
        except (ValueError, IndexError):
            status, remote_ip, timing = 0, "unknown", [0.0] * 5
            malformed_timing = True
        error = "MISSING_DEPENDENCY" if malformed_timing else classify(process.returncode, status, timing, connect, total)
        # curl times are cumulative milestones, not per-stage durations.
        print(f"  mode={mode} host={host} port={port} path={path} remote_ip={remote_ip} "
              f"http={status} curl_exit={process.returncode} dns_at_s={timing[0]:.3f} "
              f"tcp_at_s={timing[1]:.3f} tls_at_s={timing[2]:.3f} "
              f"first_byte_at_s={timing[3]:.3f} total_s={timing[4]:.3f} category={error or 'NONE'}")
        if is_list_request and response_file.exists():
            print("  LIST RESPONSE BODY BEGIN")
            print(response_file.read_text(encoding="utf-8", errors="replace"))
            print("  LIST RESPONSE BODY END")
        elif not is_list_request:
            print("  TOKEN RESPONSE PREVIEW BEGIN (sensitive characters masked)")
            try:
                print(token_response_preview(response_file.read_bytes()))
            except OSError:
                print("<no response body>")
            print("  TOKEN RESPONSE PREVIEW END")
        if process.returncode or not 200 <= status < 300:
            return status, error, None
        try:
            return status, "", json.loads(response_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            if is_list_request:
                if isinstance(exc, json.JSONDecodeError):
                    print(f"  LIST JSON ERROR line={exc.lineno} column={exc.colno}")
                return status, "INVALID_JSON", None
            body_bytes = response_file.stat().st_size if response_file.exists() else 0
            position = f" line={exc.lineno} column={exc.colno}" if isinstance(exc, json.JSONDecodeError) else ""
            print(f"  TOKEN RESPONSE INVALID_JSON bytes={body_bytes}{position}")
            return status, "INVALID_JSON", None


def validate_list(payload: object) -> tuple[str, int]:
    if isinstance(payload, dict) and "errMsg" in payload:
        return "LIST_API_ERROR list errMsg", 0
    if not isinstance(payload, list):
        return "INVALID_LIST_RESPONSE expected=array", 0
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            return f"INVALID_LIST_RESPONSE item={index} expected=object", 0
        for field in FIELDS:
            if not isinstance(item.get(field), str):
                return f"INVALID_LIST_RESPONSE item={index} field={field} expected=string", 0
        if not item["sso"].strip():
            return f"INVALID_LIST_RESPONSE item={index} field=sso expected=non-empty-string", 0
    return "", len(payload)


def configuration_issues(settings: object) -> list[str]:
    issues = []
    list_url = settings.datahub_list_url
    if not (list_url or "").strip():
        issues.append("missing=DATAHUB_LIST_URL")
    elif not allowed_endpoint(settings, list_url):
        issues.append("invalid=DATAHUB_LIST_URL (URL/HTTPS)")
    if not (settings.datahub_client_id or "").strip():
        issues.append("missing=DATAHUB_CLIENT_ID")
    if not (settings.datahub_client_secret or "").strip():
        issues.append("missing=DATAHUB_CLIENT_SECRET")
    method = (settings.datahub_list_method or "").strip().upper() or "GET"
    if method not in {"GET", "POST"}:
        issues.append("invalid=DATAHUB_LIST_METHOD (must be GET or POST)")
    return issues


def run_mode(mode: str, settings: object, connect: float, total: float, *, probe_only: bool = False) -> dict:
    results = {stage: "NOT_RUN" for stage in STAGES}
    print(f"MODE {mode}" + (" probe-only" if probe_only else ""))
    print("  proxy_env=" + (",".join(key for key in PROXIES if os.environ.get(key)) or "none"))
    token_url, list_url = settings.datahub_token_url, settings.datahub_list_url
    if not shutil.which("curl"):
        report(results, "C01", "FAIL", "MISSING_DEPENDENCY missing=curl")
    elif not (token_url or "").strip():
        report(results, "C01", "FAIL", "MISSING_CONFIGURATION missing=DATAHUB_TOKEN_URL")
    elif not allowed_endpoint(settings, token_url):
        report(results, "C01", "FAIL", "MISSING_CONFIGURATION invalid=DATAHUB_TOKEN_URL (URL/HTTPS)")
    elif settings.app_env.lower() == "prod" and token_url != PRODUCTION_TOKEN_URL:
        report(results, "C01", "FAIL", f"UNEXPECTED_URL DATAHUB_TOKEN_URL expected={PRODUCTION_TOKEN_URL}")
    elif settings.app_env.lower() == "prod" and list_url != PRODUCTION_LIST_URL:
        report(results, "C01", "FAIL", f"UNEXPECTED_URL DATAHUB_LIST_URL expected={PRODUCTION_LIST_URL}")
    elif not probe_only and (issues := configuration_issues(settings)):
        report(results, "C01", "FAIL", "MISSING_CONFIGURATION " + ", ".join(issues))
    else:
        report(results, "C01", "PASS", f"curl available; mode={mode}")
    if results["C01"] == "FAIL":
        for stage in STAGES[1:]:
            report(results, stage, "SKIP", "C01 prerequisite")
        return results
    host, port, _ = endpoint(token_url)
    status, reason = dns_tcp(host, port, connect)
    report(results, "C02", status, reason)
    if mode == "direct" and status == "FAIL":
        for stage in STAGES[2:]:
            report(results, stage, "SKIP", "C02 prerequisite")
        return results
    if probe_only:
        http, error, payload = request(token_url, mode, connect, total)
    else:
        http, error, payload = request(token_url, mode, connect, total, method="POST",
                                       body={"clientId": settings.datahub_client_id,
                                             "clientSecret": settings.datahub_client_secret})
    if http and (error in {"", "INVALID_JSON"} or probe_only and error == "HTTP_ERROR"):
        report(results, "C03", "PASS", f"http={http}" + (" credential-free probe" if probe_only else ""))
    else:
        category = "AUTH_ERROR" if http in {401, 403} else error or "NETWORK_ERROR"
        report(results, "C03", "FAIL", f"{category} http={http}")
        for stage in STAGES[3:]:
            report(results, stage, "SKIP", "C03 prerequisite")
        return results
    if probe_only:
        for stage in STAGES[3:]:
            report(results, stage, "SKIP", "compare uses credential-free default probe")
        return results
    method = (settings.datahub_list_method or "").strip().upper() or "GET"
    if error:
        report(results, "C04", "FAIL", f"{error} http={http}")
    elif isinstance(payload, dict) and "errMsg" in payload:
        report(results, "C04", "FAIL", "API_ERROR token errMsg")
    elif not isinstance(payload, dict) or not isinstance(payload.get("accessToken"), str) or not payload["accessToken"].strip():
        payload_type = "object" if isinstance(payload, dict) else type(payload).__name__
        field_type = type(payload.get("accessToken")).__name__ if isinstance(payload, dict) else "absent"
        report(results, "C04", "FAIL", f"TOKEN_MISSING payload_type={payload_type} accessToken_type={field_type}")
    else:
        report(results, "C04", "PASS")
    if results["C04"] == "FAIL":
        for stage in STAGES[4:]:
            report(results, stage, "SKIP", "C04 prerequisite")
        return results
    form = {"systemName": "opendatacenter", "user": settings.datahub_client_id,
            "action": "GET", "object": "/read/sinicacal.json"}
    http, error, listing = request(list_url, mode, connect, total, method=method,
                                    token=payload["accessToken"], form=form,
                                    is_list_request=True)
    if error and error != "INVALID_JSON":
        reason = "AUTH_ERROR" if http in {401, 403} else "LIST_API_ERROR" if error == "HTTP_ERROR" else error
        report(results, "C05", "FAIL", f"{reason} http={http}")
        report(results, "C06", "SKIP", "C05 prerequisite")
    else:
        report(results, "C05", "PASS", f"http={http}")
        report(results, "C06", "FAIL" if error else "PASS",
               "INVALID_JSON" if error else "JSON syntax valid; list schema not checked")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--direct", action="store_true", help="bypass proxies (default)")
    group.add_argument("--default", action="store_true", help="use environment proxy settings")
    group.add_argument("--compare", action="store_true", help="full direct check plus credential-free default probe")
    parser.add_argument("--connect-timeout", type=float, default=3.0, metavar="SECONDS")
    parser.add_argument("--total-timeout", type=float, default=10.0, metavar="SECONDS")
    args = parser.parse_args()
    if args.connect_timeout <= 0 or args.total_timeout <= 0 or args.connect_timeout > args.total_timeout:
        parser.error("timeouts must be positive and connect timeout must not exceed total timeout")
    if get_settings is None:
        results = {stage: "NOT_RUN" for stage in STAGES}
        report(results, "C01", "FAIL", f"MISSING_DEPENDENCY missing=Python-module:{MISSING_MODULE}")
        for stage in STAGES[1:]:
            report(results, stage, "SKIP", "C01 prerequisite")
        print("OVERALL FAIL shell_exit=1")
        return 1
    try:
        settings = get_settings()
    except Exception:
        results = {stage: "NOT_RUN" for stage in STAGES}
        report(results, "C01", "FAIL", "MISSING_CONFIGURATION settings-load-failed (check ENV_FILE/.env format)")
        for stage in STAGES[1:]:
            report(results, stage, "SKIP", "C01 prerequisite")
        print("OVERALL FAIL shell_exit=1")
        return 1
    mode = "compare" if args.compare else "default" if args.default else "direct"
    if mode == "default":
        selected = run_mode("default", settings, args.connect_timeout, args.total_timeout)
        checked_stages = STAGES[0:1] + STAGES[2:5]
    else:
        selected = run_mode("direct", settings, args.connect_timeout, args.total_timeout)
        checked_stages = STAGES[:5]
    partial = all(selected[stage] == "PASS" for stage in checked_stages) and selected["C06"] == "PASS"
    if mode == "compare":
        default = run_mode("default", settings, args.connect_timeout, args.total_timeout, probe_only=True)
        partial = partial and default["C03"] == "PASS"
    print(f"OVERALL {'PARTIAL' if partial else 'FAIL'} mode={mode} shell_exit=1")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
