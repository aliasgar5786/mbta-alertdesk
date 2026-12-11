"""MCP server (stdio) exposing AlertDesk's tools to Claude Desktop, Claude Code or any MCP client.

  python -m alertdesk.mcp_server            snapshot data
  ALERTDESK_LIVE=1 python -m alertdesk.mcp_server   live MBTA API
Read tools are safe to call freely. draft_rider_post only queues a draft for a person to approve.
"""
from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer

from . import tools as T
from .store import AlertStore

mcp = MCPServer("alertdesk")
_store = AlertStore.live() if os.environ.get("ALERTDESK_LIVE") else AlertStore.snapshot()


@mcp.tool()
def search_alerts(route: str | None = None, station: str | None = None, effect: str | None = None, mode: str | None = None,
                  active_on: str | None = None, accessibility_only: bool = False) -> dict:
    """Filter current MBTA alerts by route ('211', 'Red', 'CR-Fitchburg'), station name, MBTA effect code
    (DETOUR, DELAY, ELEVATOR_CLOSURE...), mode (subway, light rail, bus, commuter rail, ferry) and date (YYYY-MM-DD)."""
    return T.search_alerts(_store, route, station, effect, mode, active_on, accessibility_only)


@mcp.tool()
def get_alert(alert_id: str) -> dict:
    """Full text of one alert."""
    return T.get_alert(_store, alert_id)


@mcp.tool()
def service_digest(mode: str | None = None) -> dict:
    """Alert counts by mode and effect plus the five most severe alerts."""
    return T.service_digest(_store, mode)


@mcp.tool()
def draft_rider_post(alert_id: str, text: str, channel: str = "social") -> dict:
    """Queue a rider-facing post about an alert. It is NOT published: a person must approve it."""
    return T.draft_rider_post(alert_id, text, channel)


if __name__ == "__main__":
    mcp.run()
