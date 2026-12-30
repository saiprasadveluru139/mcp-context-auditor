"""The demo MCP server served over streamable HTTP.

Same three tools as ``demo_server.py`` (two small, one deliberately
bloated), spoken over the streamable HTTP transport instead of stdio:
every JSON-RPC message arrives as an HTTP POST, answers go back as
plain JSON, and the server assigns a session identifier on the
``initialize`` response that the client must send back afterwards.
Run the auditor against it:

    python examples/demo_http_server.py --port 8765 &
    mcp-context-auditor --server-url http://127.0.0.1:8765/mcp
"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from demo_server import handle_request

DEMO_SESSION_IDENTIFIER = "demo-session-identifier"


class DemoHttpRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format_text: str, *arguments: object) -> None:
        pass  # keep the demo output clean

    def do_POST(self) -> None:  # noqa: N802 - name fixed by BaseHTTPRequestHandler
        content_length = int(self.headers.get("Content-Length") or 0)
        request_body = self.rfile.read(content_length) if content_length else b""
        try:
            message = json.loads(request_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json_response(400, {"error": "request body is not JSON"})
            return
        response = handle_request(message)
        if response is None:
            # A notification: accepted, no body to send back.
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        response_headers = {}
        if message.get("method") == "initialize":
            response_headers["Mcp-Session-Id"] = DEMO_SESSION_IDENTIFIER
        self._send_json_response(200, response, response_headers)

    def _send_json_response(
        self,
        status_code: int,
        document: dict,
        additional_headers: dict[str, str] | None = None,
    ) -> None:
        encoded_document = json.dumps(document).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded_document)))
        for header_name, header_value in (additional_headers or {}).items():
            self.send_header(header_name, header_value)
        self.end_headers()
        self.wfile.write(encoded_document)


def main() -> int:
    argument_parser = argparse.ArgumentParser(
        description="Serve the demo MCP server over streamable HTTP."
    )
    argument_parser.add_argument("--port", type=int, default=8765)
    arguments = argument_parser.parse_args()
    http_server = ThreadingHTTPServer(
        ("127.0.0.1", arguments.port), DemoHttpRequestHandler
    )
    print(
        f"demo HTTP server listening on http://127.0.0.1:{arguments.port}/mcp",
        flush=True,
    )
    try:
        http_server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
