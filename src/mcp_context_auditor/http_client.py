"""A minimal Model Context Protocol client over streamable HTTP.

The streamable HTTP transport sends every JSON-RPC message as an HTTP
POST to one endpoint. A response comes back either as a single JSON
document or as a server-sent-events stream carrying the JSON-RPC
response. If the server assigns a session identifier in a response
header, it is sent back on every later request, as the protocol
requires. Just enough of the protocol for measuring a catalog:
initialize, then list tools. No third-party dependencies.

The older HTTP-with-server-sent-events transport (a long-lived GET
stream with a separate posting endpoint) is not supported here; a
server that only speaks it is reported as a setup error.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Iterable, Iterator

from . import __version__
from .client import ServerCommunicationError

ACCEPT_HEADER_VALUE = "application/json, text/event-stream"
DEFAULT_RESPONSE_TIMEOUT_SECONDS = 30.0


def parse_server_sent_event_blocks(
    event_stream_lines: Iterable[str],
) -> Iterator[tuple[str, str]]:
    """Yield ``(event_name, data_text)`` pairs from server-sent-events lines."""
    event_name = "message"
    data_lines: list[str] = []
    for raw_line in event_stream_lines:
        line = raw_line.rstrip("\r\n")
        if line == "":
            if data_lines:
                yield event_name, "\n".join(data_lines)
            event_name = "message"
            data_lines = []
            continue
        if line.startswith(":"):
            continue  # comment / keep-alive line
        field_name, _, field_value = line.partition(":")
        if field_value.startswith(" "):
            field_value = field_value[1:]
        if field_name == "event":
            event_name = field_value
        elif field_name == "data":
            data_lines.append(field_value)
    if data_lines:
        yield event_name, "\n".join(data_lines)


def parse_additional_request_headers(
    header_arguments: list[str],
) -> dict[str, str]:
    """Parse repeated ``--header 'Name: value'`` arguments into a mapping.

    Header values are sent with every request and are never written into
    any report or baseline by this tool.
    """
    additional_request_headers: dict[str, str] = {}
    for header_argument in header_arguments:
        header_name, separator, header_value = header_argument.partition(":")
        header_name = header_name.strip()
        header_value = header_value.strip()
        if not separator or not header_name or not header_value:
            raise ServerCommunicationError(
                f"the header {header_argument!r} is not in 'Name: value' form"
            )
        additional_request_headers[header_name] = header_value
    return additional_request_headers


class StreamableHttpServerClient:
    """List the tools offered by one MCP server reached over HTTP."""

    def __init__(
        self,
        server_url: str,
        additional_request_headers: dict[str, str] | None = None,
        response_timeout_seconds: float = DEFAULT_RESPONSE_TIMEOUT_SECONDS,
    ) -> None:
        if not server_url:
            raise ServerCommunicationError("a server URL is required")
        self.server_url = server_url
        self.additional_request_headers = dict(additional_request_headers or {})
        self.response_timeout_seconds = response_timeout_seconds
        self.session_identifier: str | None = None
        self.next_request_identifier = 1

    def list_tools(self) -> list[dict[str, Any]]:
        """Complete the handshake over HTTP and return the server's tools."""
        initialize_response = self._send_request_and_wait_for_response(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "mcp-context-auditor",
                    "version": __version__,
                },
            },
        )
        self._raise_for_error_response(initialize_response, "initialize")
        self._send_notification("notifications/initialized")
        tools_response = self._send_request_and_wait_for_response("tools/list", {})
        self._raise_for_error_response(tools_response, "tools/list")
        result = tools_response.get("result") or {}
        tool_definitions = result.get("tools")
        if not isinstance(tool_definitions, list):
            raise ServerCommunicationError(
                "the server answered tools/list without a tools list"
            )
        return tool_definitions

    def _raise_for_error_response(
        self, response_message: dict[str, Any], method_name: str
    ) -> None:
        if "error" in response_message:
            raise ServerCommunicationError(
                f"the server returned an error for {method_name}: "
                f"{response_message['error']}"
            )

    def _build_request_headers(self) -> dict[str, str]:
        request_headers = {
            "Content-Type": "application/json",
            "Accept": ACCEPT_HEADER_VALUE,
        }
        request_headers.update(self.additional_request_headers)
        if self.session_identifier:
            request_headers["Mcp-Session-Id"] = self.session_identifier
        return request_headers

    def _remember_session_identifier(self, response_headers: Any) -> None:
        if response_headers is None:
            return
        session_identifier = response_headers.get("Mcp-Session-Id")
        if session_identifier:
            self.session_identifier = session_identifier

    def _post_message(self, message: dict[str, Any]) -> Any:
        encoded_message = json.dumps(message).encode("utf-8")
        http_request = urllib.request.Request(
            self.server_url,
            data=encoded_message,
            headers=self._build_request_headers(),
            method="POST",
        )
        try:
            return urllib.request.urlopen(
                http_request, timeout=self.response_timeout_seconds
            )
        except urllib.error.HTTPError as http_error:
            return http_error  # an HTTPError is also a readable response
        except (urllib.error.URLError, OSError) as connection_error:
            raise ServerCommunicationError(
                f"could not reach the server at {self.server_url}: "
                f"{connection_error}"
            ) from connection_error

    def _send_notification(self, method_name: str) -> None:
        notification_message = {"jsonrpc": "2.0", "method": method_name}
        http_response = self._post_message(notification_message)
        self._remember_session_identifier(http_response.headers)
        status_code = http_response.getcode()
        http_response.close()
        if status_code >= 400:
            raise ServerCommunicationError(
                f"the server answered HTTP {status_code} for the "
                f"{method_name} notification"
            )

    def _send_request_and_wait_for_response(
        self, method_name: str, parameters: dict[str, Any]
    ) -> dict[str, Any]:
        request_identifier = self.next_request_identifier
        self.next_request_identifier += 1
        request_message = {
            "jsonrpc": "2.0",
            "id": request_identifier,
            "method": method_name,
            "params": parameters,
        }
        http_response = self._post_message(request_message)
        self._remember_session_identifier(http_response.headers)
        status_code = http_response.getcode()
        if status_code >= 400:
            error_body_text = http_response.read().decode("utf-8", "replace")
            http_response.close()
            raise ServerCommunicationError(
                f"the server answered HTTP {status_code} for {method_name}: "
                f"{error_body_text[:500]}"
            )
        content_type = (http_response.headers.get("Content-Type") or "").lower()
        if "text/event-stream" in content_type:
            return self._read_response_message_from_event_stream(
                http_response, request_identifier, method_name
            )
        response_body_text = http_response.read().decode("utf-8", "replace")
        http_response.close()
        try:
            response_message = json.loads(response_body_text)
        except json.JSONDecodeError as decode_error:
            raise ServerCommunicationError(
                f"the server returned a non-JSON response for {method_name}: "
                f"{response_body_text[:500]}"
            ) from decode_error
        if not isinstance(response_message, dict):
            raise ServerCommunicationError(
                f"the server returned an unexpected response for "
                f"{method_name}: {response_message!r}"
            )
        return response_message

    def _read_response_message_from_event_stream(
        self,
        http_response: Any,
        expected_request_identifier: int,
        method_name: str,
    ) -> dict[str, Any]:
        decoded_lines = (
            raw_line.decode("utf-8", "replace") for raw_line in http_response
        )
        try:
            for _event_name, data_text in parse_server_sent_event_blocks(decoded_lines):
                try:
                    event_message = json.loads(data_text)
                except json.JSONDecodeError:
                    continue
                if (
                    isinstance(event_message, dict)
                    and event_message.get("id") == expected_request_identifier
                    and ("result" in event_message or "error" in event_message)
                ):
                    return event_message
        finally:
            http_response.close()
        raise ServerCommunicationError(
            f"the event stream from the server ended without a response "
            f"for {method_name}"
        )
