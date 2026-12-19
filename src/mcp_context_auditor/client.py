"""A minimal Model Context Protocol client over standard input and output.

The client speaks newline-delimited JSON-RPC, the transport every local
MCP server implements: it sends ``initialize``, acknowledges with
``notifications/initialized``, then asks for ``tools/list``. It uses only
the standard library and keeps the server process alive only for the
duration of one listing.
"""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any


class ServerCommunicationError(Exception):
    """Raised when a server cannot be started or does not answer correctly."""


class StandardInputOutputServerClient:
    """List the tools offered by one MCP server launched as a command."""

    def __init__(self, server_command: list[str]) -> None:
        if not server_command:
            raise ServerCommunicationError("a server command is required")
        self.server_command = server_command
        self.next_request_identifier = 1

    def list_tools(self) -> list[dict[str, Any]]:
        """Start the server, complete the handshake, and return its tools."""
        try:
            server_process = subprocess.Popen(
                self.server_command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as error:
            raise ServerCommunicationError(
                f"could not start the server command {self.server_command!r}: {error}"
            ) from error
        try:
            self._send_message(server_process, self._build_request("initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "mcp-context-auditor", "version": "0.1.0"},
            }))
            self._read_response(server_process, "initialize")
            self._send_message(server_process, {
                "jsonrpc": "2.0",
                "method": "notifications/initialized",
            })
            self._send_message(server_process, self._build_request("tools/list", {}))
            tools_response = self._read_response(server_process, "tools/list")
        finally:
            server_process.terminate()
            try:
                server_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_process.kill()
        result = tools_response.get("result") or {}
        tool_definitions = result.get("tools")
        if not isinstance(tool_definitions, list):
            raise ServerCommunicationError(
                "the server answered tools/list without a tools list"
            )
        return tool_definitions

    def _build_request(self, method_name: str, parameters: dict[str, Any]) -> dict[str, Any]:
        request = {
            "jsonrpc": "2.0",
            "id": self.next_request_identifier,
            "method": method_name,
            "params": parameters,
        }
        self.next_request_identifier += 1
        return request

    def _send_message(self, server_process: subprocess.Popen, message: dict[str, Any]) -> None:
        if server_process.stdin is None:
            raise ServerCommunicationError("the server process has no input stream")
        server_process.stdin.write(json.dumps(message) + "\n")
        server_process.stdin.flush()

    def _read_response(self, server_process: subprocess.Popen, method_name: str) -> dict[str, Any]:
        if server_process.stdout is None:
            raise ServerCommunicationError("the server process has no output stream")
        while True:
            response_line = server_process.stdout.readline()
            if not response_line:
                error_text = ""
                if server_process.stderr is not None:
                    error_text = server_process.stderr.read().strip()
                raise ServerCommunicationError(
                    f"the server closed its output before answering {method_name}"
                    + (f": {error_text}" if error_text else "")
                )
            try:
                message = json.loads(response_line)
            except json.JSONDecodeError:
                continue
            if "id" not in message:
                continue
            if "error" in message:
                raise ServerCommunicationError(
                    f"the server returned an error for {method_name}: {message['error']}"
                )
            return message


def load_tool_definitions_from_catalog_file(catalog_file_path: str) -> list[dict[str, Any]]:
    """Load tool definitions from a saved tools/list document on disk.

    The file may hold the full ``tools/list`` result object
    (``{"tools": [...]}``), a JSON-RPC response carrying that result, or a
    bare list of tool definitions.
    """
    try:
        with open(catalog_file_path, encoding="utf-8") as catalog_file:
            catalog_document = json.load(catalog_file)
    except OSError as error:
        raise ServerCommunicationError(
            f"could not read the catalog file {catalog_file_path!r}: {error}"
        ) from error
    except json.JSONDecodeError as error:
        raise ServerCommunicationError(
            f"the catalog file {catalog_file_path!r} is not valid JSON: {error}"
        ) from error
    if isinstance(catalog_document, list):
        return catalog_document
    if isinstance(catalog_document, dict):
        if isinstance(catalog_document.get("tools"), list):
            return catalog_document["tools"]
        result = catalog_document.get("result")
        if isinstance(result, dict) and isinstance(result.get("tools"), list):
            return result["tools"]
    raise ServerCommunicationError(
        f"the catalog file {catalog_file_path!r} does not contain a tools list"
    )
