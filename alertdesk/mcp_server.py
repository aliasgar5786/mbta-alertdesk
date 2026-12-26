"""MCP server (stdio) exposing AlertDesk's tools to Claude Desktop, Claude Code or any MCP client.

  python -m alertdesk.mcp_server            snapshot data
  ALERTDESK_LIVE=1 python -m alertdesk.mcp_server   live MBTA API
Read tools are safe to call freely. draft_rider_post only queues a draft for a person to approve.
"""
from __future__ import annotations

import os
from typing import Annotated

from pydantic import Field

from mcp.server.mcpserver import MCPServer

from . import tools as T
from .store import AlertStore

mcp = MCPServer("alertdesk")
_store = AlertStore.live() if os.environ.get("ALERTDESK_LIVE") else AlertStore.snapshot()


@mcp.tool()
def search_alerts(
    route: Annotated[str | None, Field(description="Route id or name, such as '211', 'Red' or 'CR-Fitchburg'.")] = None,
    station: Annotated[str | None, Field(description="Station or stop name, such as 'Alewife'.")] = None,
    effect: Annotated[str | None, Field(description="MBTA effect code, such as DETOUR, DELAY or ELEVATOR_CLOSURE.")] = None,
    mode: Annotated[str | None, Field(description="One of: subway, light rail, bus, commuter rail, ferry.")] = None,
    active_on: Annotated[str | None, Field(description="Date as YYYY-MM-DD; only alerts active that day.")] = None,
    accessibility_only: Annotated[bool, Field(description="True to return only elevator, escalator and accessibility alerts.")] = False,
) -> dict:
    """Filter current MBTA alerts by route ('211', 'Red', 'CR-Fitchburg'), station name, MBTA effect code
    (DETOUR, DELAY, ELEVATOR_CLOSURE...), mode (subway, light rail, bus, commuter rail, ferry) and date (YYYY-MM-DD)."""
    return T.search_alerts(_store, route, station, effect, mode, active_on, accessibility_only)


@mcp.tool()
def get_alert(
    alert_id: Annotated[str, Field(description="Alert id from search_alerts, such as '1001814'.")],
) -> dict:
    """Full text of one alert: header, description, effect, cause, active periods and affected routes and stops.
    Returns an error if the id is unknown."""
    return T.get_alert(_store, alert_id)


@mcp.tool()
def service_digest(
    mode: Annotated[str | None, Field(description="Limit to one mode: subway, light rail, bus, commuter rail or ferry.")] = None,
) -> dict:
    """Alert counts by mode and effect plus the five most severe alerts."""
    return T.service_digest(_store, mode)


@mcp.tool()
def draft_rider_post(
    alert_id: Annotated[str, Field(description="Alert the post is about, such as '1001814'.")],
    text: Annotated[str, Field(description="The rider-facing wording, plain language, no internal codes.")],
    channel: Annotated[str, Field(description="Where it would go once approved, such as 'social' (default) or 'web'.")] = "social",
) -> dict:
    """Queue a rider-facing post about an alert. It is NOT published: a person must approve it."""
    return T.draft_rider_post(alert_id, text, channel)


if __name__ == "__main__":
    mcp.run()
