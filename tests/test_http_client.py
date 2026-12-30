import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from mcp_context_auditor.cli import main
from mcp_context_auditor.client import ServerCommunicationError
from mcp_context_auditor.http_client import (
    StreamableHttpServerClient,
    parse_additional_request_headers,
    parse_server_sent_event_blocks,
)

TOOL_DEFINITIONS = [
    {
        "name": "get_weather",
        "description": "Return the current weather for one city.",
        "inputSchema": {
            "type": "object",
            "properties": {"city_name": {"type": "string"}},
            "required": ["city_name"],
        },
    }
]

SESSION_IDENTIFIER = "test-session-identifier"


def build_response_document(message):
    method_name = message.get("method")
    if method_name == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": message.get("id"),
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "test-server", "version": "0.1.0"},
            },
        }
    if method_name == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": message.get("id"),
            "result": {"tools": TOOL_DEFINITIONS},
        }
    return None


class RecordingHttpRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    response_mode = "json"
    received_headers_by_method = {}

    def log_message(self, format_text, *arguments):
        pass

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length") or 0)
        request_body = self.rfile.read(content_length) if content_length else b""
        message = json.loads(request_body.decode("utf-8"))
        type(self).received_headers_by_method[message.get("method")] = dict(
            self.headers.items()
        )
        response_document = build_response_document(message)
        if response_document is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if type(self).response_mode == "event-stream":
            event_stream_body = (
                "event: message\n"
                f"data: {json.dumps(response_document)}\n\n"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(event_stream_body)))
            self.end_headers()
            self.wfile.write(event_stream_body)
            return
        encoded_document = json.dumps(response_document).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded_document)))
        if message.get("method") == "initialize":
            self.send_header("Mcp-Session-Id", SESSION_IDENTIFIER)
        self.end_headers()
        self.wfile.write(encoded_document)


@pytest.fixture()
def http_server_url():
    RecordingHttpRequestHandler.response_mode = "json"
    RecordingHttpRequestHandler.received_headers_by_method = {}
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingHttpRequestHandler)
    server_thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    server_thread.start()
    yield f"http://127.0.0.1:{http_server.server_address[1]}/mcp"
    http_server.shutdown()
    http_server.server_close()


def test_streamable_http_client_lists_tools_from_json_responses(http_server_url):
    server_client = StreamableHttpServerClient(http_server_url)
    tool_definitions = server_client.list_tools()
    assert [tool["name"] for tool in tool_definitions] == ["get_weather"]
    # The session identifier assigned on initialize is sent back afterwards.
    tools_list_headers = RecordingHttpRequestHandler.received_headers_by_method[
        "tools/list"
    ]
    assert tools_list_headers.get("Mcp-Session-Id") == SESSION_IDENTIFIER


def test_streamable_http_client_reads_event_stream_responses(http_server_url):
    RecordingHttpRequestHandler.response_mode = "event-stream"
    server_client = StreamableHttpServerClient(http_server_url)
    tool_definitions = server_client.list_tools()
    assert [tool["name"] for tool in tool_definitions] == ["get_weather"]


def test_streamable_http_client_sends_additional_headers(http_server_url):
    server_client = StreamableHttpServerClient(
        http_server_url,
        additional_request_headers={"Authorization": "Bearer test-token"},
    )
    server_client.list_tools()
    initialize_headers = RecordingHttpRequestHandler.received_headers_by_method[
        "initialize"
    ]
    assert initialize_headers.get("Authorization") == "Bearer test-token"


def test_unreachable_server_is_a_communication_error():
    server_client = StreamableHttpServerClient(
        "http://127.0.0.1:1/mcp", response_timeout_seconds=2.0
    )
    with pytest.raises(ServerCommunicationError):
        server_client.list_tools()


def test_parse_additional_request_headers_rejects_malformed_values():
    assert parse_additional_request_headers(["X-Api-Key: abc"]) == {
        "X-Api-Key": "abc"
    }
    with pytest.raises(ServerCommunicationError):
        parse_additional_request_headers(["no-colon-here"])
    with pytest.raises(ServerCommunicationError):
        parse_additional_request_headers(["Empty-Value:"])


def test_parse_server_sent_event_blocks_joins_multi_line_data():
    event_blocks = list(parse_server_sent_event_blocks([
        ": keep-alive\n",
        "event: message\n",
        'data: {"part":\n',
        'data: 1}\n',
        "\n",
    ]))
    assert event_blocks == [("message", '{"part":\n1}')]


def test_cli_measures_a_server_over_http(http_server_url, capsys):
    exit_code = main(["--server-url", http_server_url, "--format", "json"])
    assert exit_code == 0
    document = json.loads(capsys.readouterr().out)
    assert document["tool_costs"][0]["tool_name"] == "get_weather"


def test_cli_rejects_a_header_without_a_server_url(capsys):
    assert main(["--header", "X-Api-Key: abc"]) == 2


def test_cli_rejects_two_sources_at_once(http_server_url, tmp_path):
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(json.dumps({"tools": TOOL_DEFINITIONS}), encoding="utf-8")
    assert main([
        "--server-url", http_server_url,
        "--catalog-file", str(catalog_path),
    ]) == 2


def test_cli_unreachable_http_server_is_a_setup_error():
    assert main([
        "--server-url", "http://127.0.0.1:1/mcp",
    ]) == 2
