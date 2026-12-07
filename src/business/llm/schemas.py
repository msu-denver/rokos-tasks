"""
File: schemas.py
Description: JSON Schemas for the LLM's structured replies (plan, build,
    retry, solver, smoke). Azure's strict mode needs every property listed
    in "required" and "additionalProperties": false.
Author(s): Tyler Black
"""

from typing import Any


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    """Return a strict JSON Schema object with all properties required."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


_TEXT = {"type": "string"}
_PROGRAMS = {
    "check_script": _TEXT,
    "reference_program": _TEXT,
    "broken_program": _TEXT,
    "broken_bug": _TEXT,
}

PLAN_SCHEMA = _object(
    {
        "title": _TEXT,
        "project": _TEXT,
        "core_state": _TEXT,
        "stages": {
            "type": "array",
            "items": _object(
                {
                    "stage": {"type": "integer"},
                    "input": {
                        "type": "string",
                        "enum": ["none", "lines", "keys"],
                    },
                    "goal": _TEXT,
                    "prompt": _TEXT,
                    "check_plan": _TEXT,
                }
            ),
        },
    }
)
BUILD_SCHEMA = _object(dict(_PROGRAMS))
RETRY_SCHEMA = _object({"prompt": _TEXT, **_PROGRAMS})
SOLVER_SCHEMA = _object({"program": _TEXT})
SMOKE_SCHEMA = _object({"reply": _TEXT})
