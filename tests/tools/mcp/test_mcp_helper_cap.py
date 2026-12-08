"""Maiavm fork helper fan-out cap (#23): in-flight stdio connects count against
the cap across register passes, not only already-spawned helpers.

Regression for the 2026-12-08 sync review (M2): pass 1 selects up to the cap
into ``_store.connecting``; before those spawn into ``_stdio_pids``, pass 2
recomputed the budget from live pids alone (full cap again) and overshot.
"""

from __future__ import annotations

import pytest

from tests.tools.mcp.fixtures import reset_mcp_state
from tools.mcp import manager as mgr


@pytest.fixture(autouse=True)
def _clean_mcp():
    with reset_mcp_state():
        yield


def _servers(n: int) -> dict:
    return {f"s{i}": {"command": "fake-server"} for i in range(n)}


def test_cap_counts_inflight_connects_across_passes(monkeypatch):
    monkeypatch.setattr(mgr._lifecycle, "max_live_helpers", lambda: 3)
    monkeypatch.setattr(mgr._lifecycle, "live_stdio_helper_count", lambda: 0)

    first = mgr._select_new_servers(_servers(5))
    assert len(first) == 3

    # The 3 selected are in flight (connecting, not yet live pids): the next
    # pass must not spend the full budget again on the remaining candidates.
    second = mgr._select_new_servers(_servers(5))
    assert second == {}


def test_cap_still_defers_when_live_helpers_fill_it(monkeypatch):
    monkeypatch.setattr(mgr._lifecycle, "max_live_helpers", lambda: 2)
    monkeypatch.setattr(mgr._lifecycle, "live_stdio_helper_count", lambda: 2)

    assert mgr._select_new_servers(_servers(3)) == {}


def test_cap_counts_other_scope_inflight_conservatively(monkeypatch):
    from tools.mcp.models import get_runtime_store

    monkeypatch.setattr(mgr._lifecycle, "max_live_helpers", lambda: 3)
    monkeypatch.setattr(mgr._lifecycle, "live_stdio_helper_count", lambda: 0)
    # Another profile's selected-but-unspawned connects: no config in this pass
    # to classify them, so they count against the budget conservatively.
    get_runtime_store().connecting.update({("foreign", "profile-b"), ("foreign2", "profile-b")})

    assert len(mgr._select_new_servers(_servers(5))) == 1


def test_http_candidates_are_not_capped(monkeypatch):
    monkeypatch.setattr(mgr._lifecycle, "max_live_helpers", lambda: 1)
    monkeypatch.setattr(mgr._lifecycle, "live_stdio_helper_count", lambda: 99)

    servers = {f"h{i}": {"url": "http://127.0.0.1:9/mcp"} for i in range(3)}
    assert len(mgr._select_new_servers(servers)) == 3
