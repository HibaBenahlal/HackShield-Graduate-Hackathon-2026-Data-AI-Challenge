"""Shared helpers for the deterministic agents."""

from __future__ import annotations

import traceback
from datetime import date, datetime
from typing import Any, Callable

from vericlaim.schemas import AgentError, ErrorState, EvidenceStore


def unique_id(store: EvidenceStore, base_id: str) -> str:
    """Return base_id, or base_id-2, base_id-3... if it is already in the store."""
    existing = store.ids()
    if base_id not in existing:
        return base_id
    n = 2
    while f"{base_id}-{n}" in existing:
        n += 1
    return f"{base_id}-{n}"


def safe_run(agent_name: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> list[AgentError]:
    """Run an agent; any exception becomes an extraction_failed AgentError.

    The pipeline must never crash because of one agent.
    """
    try:
        result = fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - deliberate catch-all
        return [
            AgentError(
                agent=agent_name,
                state=ErrorState.EXTRACTION_FAILED,
                message=f"L'agent {agent_name} a échoué : {type(exc).__name__}: {exc}",
                details={"exception": type(exc).__name__, "traceback": traceback.format_exc()},
            )
        ]
    return list(result or [])


def parse_iso_date(value: Any) -> date | None:
    """Parse 'YYYY-MM-DD' or an ISO datetime ('2026-11-18T09:30:00Z'); None if invalid."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def fmt_amount(value: float) -> str:
    """1850.0 -> '1850', 1850.5 -> '1850.50'."""
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}"
