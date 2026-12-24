#!/usr/bin/env python3
"""Minimal Streamable HTTP MCP JSON-RPC client for Strategy's official data server.

Endpoint: https://mcp.strategy.com/mcp (server name "strategy-btc").
Uses plain urllib with a timeout and retries; supports both application/json
and text/event-stream (SSE) responses, and carries an Mcp-Session-Id header
when the server issues one. No credentials needed.
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

ENDPOINT = "https://mcp.strategy.com/mcp"
PROTOCOL_VERSION = "2025-03-26"
USER_AGENT = "chartmaker-native-charts/1.0"


class StrategyMCPError(RuntimeError):
    pass


def _parse_body(raw: bytes, content_type: str, want_id: Optional[int]) -> Optional[dict]:
    text = raw.decode("utf-8", errors="replace")
    if "text/event-stream" in (content_type or "").lower():
        messages: List[dict] = []
        data_lines: List[str] = []
        for line in text.splitlines() + [""]:
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            elif line.strip() == "":
                if data_lines:
                    try:
                        messages.append(json.loads("\n".join(data_lines)))
                    except ValueError:
                        pass
                    data_lines = []
        for m in messages:
            if isinstance(m, dict) and (want_id is None or m.get("id") == want_id):
                return m
        return messages[-1] if messages else None
    if not text.strip():
        return None
    return json.loads(text)


class StrategyMCP:
    def __init__(self, endpoint: str = ENDPOINT, timeout: float = 45.0, retries: int = 3):
        self.endpoint = endpoint
        self.timeout = timeout
        self.retries = retries
        self.session_id: Optional[str] = None
        self._id = 0
        self._initialized = False

    def _post(self, payload: dict) -> Optional[dict]:
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": USER_AGENT,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self._initialized:
            headers["MCP-Protocol-Version"] = PROTOCOL_VERSION
        last_err: Optional[Exception] = None
        for attempt in range(self.retries):
            req = urllib.request.Request(self.endpoint, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    sid = resp.headers.get("Mcp-Session-Id")
                    if sid:
                        self.session_id = sid
                    return _parse_body(resp.read(), resp.headers.get("Content-Type", ""), payload.get("id"))
            except urllib.error.HTTPError as e:
                last_err = StrategyMCPError("HTTP %s from Strategy MCP: %r" % (e.code, e.read()[:200]))
                if e.code < 500 and e.code != 429:
                    raise last_err
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
                last_err = e
            time.sleep(1.5 * (attempt + 1))
        raise StrategyMCPError("Strategy MCP request failed after %d tries: %s" % (self.retries, last_err))

    def initialize(self) -> None:
        if self._initialized:
            return
        self._id += 1
        msg = self._post({
            "jsonrpc": "2.0",
            "id": self._id,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "chartmaker", "version": "1.0"},
            },
        })
        if not msg or "result" not in msg:
            raise StrategyMCPError("initialize failed: %r" % (msg,))
        self._initialized = True
        try:
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except StrategyMCPError:
            pass  # notification is best-effort

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Any:
        self.initialize()
        self._id += 1
        msg = self._post({
            "jsonrpc": "2.0",
            "id": self._id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        })
        if not msg:
            raise StrategyMCPError("%s: empty response" % name)
        if "error" in msg:
            raise StrategyMCPError("%s: %r" % (name, msg["error"]))
        result = msg.get("result") or {}
        if result.get("isError"):
            raise StrategyMCPError("%s: tool error %s" % (name, json.dumps(result)[:300]))
        if result.get("structuredContent") is not None:
            return result["structuredContent"]
        for c in result.get("content") or []:
            if c.get("type") == "text":
                try:
                    return json.loads(c["text"])
                except ValueError:
                    return c["text"]
        return result


_default: Optional[StrategyMCP] = None


def call_tool(name: str, arguments: Optional[Dict[str, Any]] = None) -> Any:
    global _default
    if _default is None:
        _default = StrategyMCP()
    return _default.call_tool(name, arguments)
