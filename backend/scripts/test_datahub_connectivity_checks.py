"""Offline acceptance checks for the operator diagnostic, using local HTTP only."""

import json
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import test_datahub_connectivity as diagnostic


@pytest.fixture
def hub():
    state = {"token_status": 200, "token": {"accessToken": "fixture-token"},
             "list_status": 200, "list": [], "delay": 0, "seen": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def respond(self):
            if state["delay"]:
                time.sleep(state["delay"])
            path = self.path.split("?")[0]
            size = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(size) if size else b""
            state["seen"].append((self.command, path, dict(self.headers), body))
            if path == "/token" and self.command == "GET" and not body:
                status, payload = 401, {"errMsg": "missing credentials"}
            elif path == "/token" and self.command == "GET":
                status, payload = state["token_status"], state["token"]
            elif path == "/token":
                status, payload = 405, {"errMsg": "method not allowed"}
            else:
                status, payload = state["list_status"], state["list"]
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(payload if isinstance(payload, bytes) else json.dumps(payload).encode())

        do_GET = respond
        do_POST = respond

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    settings = SimpleNamespace(
        app_env="test",
        datahub_token_url=f"http://127.0.0.1:{server.server_port}/token",
        datahub_list_url=f"http://127.0.0.1:{server.server_port}/list",
        datahub_client_id="fixture-id", datahub_client_secret="fixture-secret",
        datahub_list_method="GET",
    )
    yield state, settings
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def run_cli(monkeypatch, capsys, settings, *args):
    monkeypatch.setattr(diagnostic, "get_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["diagnostic", *args])
    code = diagnostic.main()
    return code, capsys.readouterr().out


def test_t01_t10_t11_direct_and_empty_list(hub, monkeypatch, capsys):
    state, settings = hub
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and all(f"{stage} PASS" in output for stage in diagnostic.STAGES[:5])
    assert "C03 PASS http=200 JSON syntax valid; list schema not checked" in output
    assert "OVERALL PARTIAL mode=direct shell_exit=1" in output
    assert "LIST RESPONSE BODY BEGIN\n[]\n  LIST RESPONSE BODY END" in output
    assert "TOKEN RESPONSE PREVIEW BEGIN" in output
    assert output.index("TOKEN RESPONSE PREVIEW END") < output.index("C02 PASS")
    assert "fixture-token" not in output
    assert state["seen"][0][0:2] == ("GET", "/token")
    assert state["seen"][0][2]["Content-Type"] == "application/json"
    assert json.loads(state["seen"][0][3]) == {"clientId": "fixture-id", "clientSecret": "fixture-secret"}
    assert state["seen"][1][2]["Authorization"] == "Bearer fixture-token"
    assert state["seen"][1][2]["Accept"] == "application/json"
    assert state["seen"][1][2]["Content-Type"].startswith("multipart/form-data; boundary=")
    assert b'name="systemName"' in state["seen"][1][3]
    assert b"opendatacenter" in state["seen"][1][3]
    assert b'name="object"' in state["seen"][1][3]
    assert b"/read/notfinish.json" in state["seen"][1][3]


def test_list_content_is_shown_without_schema_validation(hub, monkeypatch, capsys):
    state, settings = hub
    state["list"] = [{"sso": "001", "name": "", "phone": "", "email": "", "instName": ""}]
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and "C03 PASS http=200 JSON syntax valid; list schema not checked" in output
    assert '"sso": "001"' in output


def test_t02_t19_compare_proxy_failure(hub, monkeypatch, capsys):
    state, settings = hub
    for key in diagnostic.PROXIES:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")
    code, output = run_cli(monkeypatch, capsys, settings, "--compare")
    assert code == 1 and "MODE direct" in output and "MODE default probe-only" in output
    assert "C03 PASS http=200 JSON syntax valid; list schema not checked" in output and "MODE default probe-only" in output
    assert "C02 FAIL NETWORK_ERROR" in output
    assert len(state["seen"]) == 2  # failed proxy never reaches the local fixture


def test_compare_probe_accepts_unauthenticated_http_response(hub, monkeypatch, capsys):
    state, settings = hub
    for key in diagnostic.PROXIES:
        monkeypatch.delenv(key, raising=False)
    code, output = run_cli(monkeypatch, capsys, settings, "--compare")
    assert code == 1 and "C02 PASS http=401 credential-free probe" in output
    assert "OVERALL PARTIAL mode=compare shell_exit=1" in output
    assert [request[0] for request in state["seen"]] == ["GET", "GET", "GET"]
    assert state["seen"][2][1] == "/token" and not state["seen"][2][3]


def test_t03_dns_failure(hub, monkeypatch, capsys):
    _, settings = hub
    monkeypatch.setattr(diagnostic, "dns_tcp", lambda *_: ("FAIL", "DNS_ERROR"))
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and "C01 FAIL DNS_ERROR" in output and "C02 SKIP" in output


def test_t04_tcp_failure(hub, monkeypatch, capsys):
    _, settings = hub
    monkeypatch.setattr(diagnostic, "dns_tcp", lambda *_: ("FAIL", "NETWORK_ERROR"))
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and "C01 FAIL NETWORK_ERROR" in output


def test_t05_tls_verification_failure(hub, monkeypatch, capsys):
    _, settings = hub
    if not shutil.which("openssl"):
        pytest.skip("openssl unavailable for local certificate fixture")
    with tempfile.TemporaryDirectory() as directory:
        cert, key = Path(directory) / "cert.pem", Path(directory) / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", str(key), "-out", str(cert), "-days", "1",
                        "-subj", "/CN=localhost"], check=True, capture_output=True)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            settings.datahub_token_url = f"https://127.0.0.1:{server.server_port}/token"
            code, output = run_cli(monkeypatch, capsys, settings)
            assert code == 1 and "C02 FAIL TLS_ERROR" in output and "curl_exit=60" in output
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


def test_t06_request_timeout(hub, monkeypatch, capsys):
    state, settings = hub
    state["delay"] = 0.3
    code, output = run_cli(monkeypatch, capsys, settings, "--connect-timeout", "0.1", "--total-timeout", "0.2")
    assert code == 1 and "C02 FAIL REQUEST_TIMEOUT" in output


@pytest.mark.parametrize(("token_status", "token", "reason"), [
    (401, {"errMsg": "bad"}, "AUTH_ERROR"),
    (403, {"errMsg": "bad"}, "AUTH_ERROR"),
    (200, {"errMsg": "bad"}, "API_ERROR"),
    (200, {"notToken": "x"}, "TOKEN_MISSING"),
    (200, {"accessToken": ""}, "TOKEN_MISSING"),
    (200, {"accessToken": None}, "TOKEN_MISSING"),
    (200, b"not-json", "INVALID_JSON"),
])
def test_t07_t08_token_failures(hub, monkeypatch, capsys, token_status, token, reason):
    state, settings = hub
    state.update(token_status=token_status, token=token)
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and f"C02 FAIL {reason}" in output and "C03 SKIP" in output
    if reason == "INVALID_JSON":
        assert "TOKEN RESPONSE INVALID_JSON bytes=8 line=1 column=1" in output
        assert "not-json" not in output
        assert "TOKEN RESPONSE PREVIEW BEGIN" in output
    assert len(state["seen"]) == 1


def test_token_preview_preserves_structure_and_masks_sensitive_text():
    preview = diagnostic.token_response_preview(b'{"accessToken":"secret-123+/="}')
    assert preview.startswith('{"') and preview.endswith('"}')
    assert "accessToken" not in preview and "secret-123+/=" not in preview
    assert "+" not in preview and "/" not in preview and "=" not in preview
    assert diagnostic.token_response_preview(b"secret-123+/=") == "*************"
    assert diagnostic.token_response_preview("a\u2028b".encode()) == "*<U+2028>*"
    assert diagnostic.token_response_preview(b'{"value":"a\nb"}') == '{"*****":"*<U+000A>*"}'


def test_list_http_failure_still_fails(hub, monkeypatch, capsys):
    state, settings = hub
    state.update(list_status=403, list={"errMsg": "OPA denied"})
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and "C03 FAIL AUTH_ERROR" in output and "OVERALL FAIL" in output
    assert "LIST RESPONSE BODY BEGIN" in output


@pytest.mark.parametrize("listing", [b"not-json", {"items": []}])
def test_list_response_is_printed_by_default_for_json_diagnosis(hub, monkeypatch, capsys, listing):
    state, settings = hub
    state["list"] = listing
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1
    assert "LIST RESPONSE BODY BEGIN" in output
    expected = "not-json" if isinstance(listing, bytes) else '{"items": []}'
    assert expected in output
    assert "LIST RESPONSE BODY END" in output
    if isinstance(listing, bytes):
        assert "C03 FAIL http=200 INVALID_JSON" in output and "OVERALL FAIL" in output
        assert "LIST JSON ERROR line=1 column=1" in output
    else:
        assert "C03 PASS http=200 JSON syntax valid; list schema not checked" in output
        assert "OVERALL PARTIAL" in output
    assert output.index("LIST RESPONSE BODY END") < output.index("C03 ")
    assert "fixture-token" not in output and "fixture-secret" not in output


def test_t14_missing_credentials(hub, monkeypatch, capsys):
    state, settings = hub
    settings.datahub_client_secret = None
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and "C01 FAIL MISSING_CONFIGURATION missing=DATAHUB_CLIENT_SECRET" in output
    assert "提示：請檢查 ENV_FILE" in output
    assert len(state["seen"]) == 0


def test_missing_configuration_lists_each_field_without_values(hub, monkeypatch, capsys):
    state, settings = hub
    settings.datahub_list_url = None
    settings.datahub_client_id = " "
    settings.datahub_client_secret = " "
    settings.datahub_list_method = "DELETE"
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1
    assert all(f"missing={name}" in output for name in
               ("DATAHUB_LIST_URL", "DATAHUB_CLIENT_ID", "DATAHUB_CLIENT_SECRET"))
    assert "invalid=DATAHUB_LIST_METHOD" in output
    assert "C03 SKIP C01 prerequisite" in output
    assert len(state["seen"]) == 0


def test_bad_list_only_reports_raw_response(hub, monkeypatch, capsys):
    state, settings = hub
    state["list"] = [{"sso": "private-sso", "name": "private-name"}]
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1
    assert "C03 PASS http=200 JSON syntax valid; list schema not checked" in output
    assert "private-sso" in output and "private-name" in output
    assert "OVERALL PARTIAL" in output


def test_production_rejects_cleartext_urls(hub, monkeypatch, capsys):
    state, settings = hub
    settings.app_env = "prod"
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and "C01 FAIL MISSING_CONFIGURATION" in output
    assert not state["seen"]


@pytest.mark.parametrize("args", [(), ("--default",), ("--compare",)])
def test_production_rejects_unexpected_token_url_before_requests(hub, monkeypatch, capsys, args):
    state, settings = hub
    settings.app_env = "prod"
    settings.datahub_token_url = "https://datahub.its.sinica.edu.tw/datahubcenter/other-token"
    code, output = run_cli(monkeypatch, capsys, settings, *args)
    assert code == 1
    assert f"C01 FAIL UNEXPECTED_URL DATAHUB_TOKEN_URL expected={diagnostic.PRODUCTION_TOKEN_URL}" in output
    assert "提示：請修正正式機設定檔中的 DataHub URL" in output
    assert "C02 SKIP C01 prerequisite" in output
    assert "C03 SKIP C01 prerequisite" in output
    assert not state["seen"]


@pytest.mark.parametrize("args", [(), ("--default",), ("--compare",)])
def test_production_uses_configured_list_url(hub, monkeypatch, capsys, args):
    _, settings = hub
    settings.app_env = "prod"
    settings.datahub_token_url = diagnostic.PRODUCTION_TOKEN_URL
    settings.datahub_list_url = "https://datahub.example/new-list"
    seen = []

    def fake_request(url, mode, connect, total, **kwargs):
        seen.append((url, kwargs))
        if url == settings.datahub_token_url:
            return 200, "", {"accessToken": "fixture-token"}
        return 200, "", []

    monkeypatch.setattr(diagnostic.shutil, "which", lambda _: "/usr/bin/curl")
    monkeypatch.setattr(diagnostic, "dns_tcp", lambda *_: ("PASS", "connected"))
    monkeypatch.setattr(diagnostic, "request", fake_request)
    code, output = run_cli(monkeypatch, capsys, settings, *args)
    assert code == 1 and "OVERALL PARTIAL" in output
    assert any(url == settings.datahub_list_url and kwargs.get("token") == "fixture-token"
               for url, kwargs in seen)


def test_t15_t16_missing_tool_and_skips(hub, monkeypatch, capsys):
    state, settings = hub
    monkeypatch.setattr(diagnostic.shutil, "which", lambda _: None)
    code, output = run_cli(monkeypatch, capsys, settings)
    assert code == 1 and "C01 FAIL MISSING_DEPENDENCY" in output
    assert all(f"{stage} SKIP" in output for stage in diagnostic.STAGES[1:])
    assert not state["seen"]


def test_missing_backend_python_dependency(hub, monkeypatch, capsys):
    _, settings = hub
    monkeypatch.setattr(diagnostic, "get_settings", None)
    monkeypatch.setattr(diagnostic, "MISSING_MODULE", "pydantic")
    monkeypatch.setattr(sys, "argv", ["diagnostic", "--direct"])
    code = diagnostic.main()
    output = capsys.readouterr().out
    assert code == 1 and "C01 FAIL MISSING_DEPENDENCY missing=Python-module:pydantic" in output
    assert "C03 SKIP C01 prerequisite" in output


def test_t17_t18_t20_exit_secrets_and_tls_option(hub, monkeypatch, capsys):
    state, settings = hub
    state["list"] = [{"sso": "private-id", "name": "private-name",
                      "phone": "private-phone", "email": "private@example.test",
                      "instName": "private-org"}]
    original = diagnostic.subprocess.run
    arguments = []
    payload_paths = []

    def inspect(args, **kwargs):
        arguments.append(args)
        config = kwargs.get("input") or ""
        for line in config.splitlines():
            if line.startswith('data-binary = "@'):
                path = Path(line.removeprefix('data-binary = "@').removesuffix('"'))
                payload_paths.append(path)
                assert stat.S_IMODE(path.stat().st_mode) == 0o600
        return original(args, **kwargs)

    monkeypatch.setattr(diagnostic.subprocess, "run", inspect)
    code, output = run_cli(monkeypatch, capsys, settings, "--direct")
    assert code == 1 and "OVERALL PARTIAL mode=direct shell_exit=1" in output
    assert all(secret not in output for secret in ("fixture-secret", "fixture-token"))
    assert all(value in output for value in
               ("private-id", "private-name", "private-phone", "private@example.test", "private-org"))
    assert all("fixture-secret" not in str(args) and "fixture-token" not in str(args) for args in arguments)
    assert all("--noproxy" in args for args in arguments)
    assert all("-k" not in args and "--insecure" not in args for args in arguments)
    assert payload_paths and all(not path.exists() for path in payload_paths)


def test_default_mode_and_post_method(hub, monkeypatch, capsys):
    state, settings = hub
    for key in diagnostic.PROXIES:
        monkeypatch.delenv(key, raising=False)
    settings.datahub_list_method = "POST"
    code, output = run_cli(monkeypatch, capsys, settings, "--default")
    assert code == 1 and "MODE default" in output and "OVERALL PARTIAL" in output
    assert state["seen"][1][0] == "POST"


def test_timeout_classification_requires_evidence():
    assert diagnostic.classify(28, 0, [0, 0, 0, 0, 1], 1, 1) == "TIMEOUT_UNDETERMINED"
    assert diagnostic.classify(28, 0, [0.1, 0, 0, 0, 1], 1, 5) == "TCP_TIMEOUT"
    assert diagnostic.classify(28, 0, [0, 0.1, 0, 0, 1], 1, 5) == "REQUEST_TIMEOUT"


def test_unsupported_curl_timing_fields_are_reported(monkeypatch, capsys):
    monkeypatch.setattr(diagnostic.subprocess, "run", lambda args, **kwargs:
                        subprocess.CompletedProcess(args, 0, "200|127.0.0.1|unsupported", ""))
    status, error, payload = diagnostic.request("https://example.test/token", "direct", 1, 2)
    assert status == 0 and error == "MISSING_DEPENDENCY" and payload is None
    assert "category=MISSING_DEPENDENCY" in capsys.readouterr().out
