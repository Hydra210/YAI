"""Yuki's native tool runtime.

The model sees one compact entry point. Yuki owns discovery, validation, dispatch,
execution limits, and result formatting; individual skill schemas stay inside the
runtime instead of being sent to the model one-by-one.
"""
from __future__ import annotations

import json
from typing import Iterable

import llm_recovery

TOOL_NAME = "yuki_tool"
MAX_BATCH_STEPS = 4


def schema(available_skills: Iterable) -> dict:
    """Build the single model-facing tool schema from the skills available this turn."""
    skills = list(available_skills)
    names = [skill.name for skill in skills]
    catalog = []
    for skill in skills:
        fields = []
        for key, spec in skill.params.items():
            kind = spec.get("type", "string")
            required = " required" if key in skill.required else ""
            detail = " ".join((spec.get("description") or "").split())[:100]
            field = f"{key}:{kind}{required}"
            if spec.get("enum"):
                field += " [" + "|".join(map(str, spec["enum"])) + "]"
            if detail:
                field += " — " + detail
            fields.append(field)
        signature = "; ".join(fields) if fields else "no arguments"
        summary = " ".join((skill.description or "").split())[:200]
        catalog.append(f"- {skill.name}: {summary} Args: {signature}")
    description = (
        "Yuki's native tool interface. Use this single function to run one or more "
        "of the listed tools. Put steps in execution order; Yuki validates and runs "
        "them sequentially, then returns compact results. Use only tool names in the "
        "catalog. Each step has a tool name and an arguments object. Batch independent "
        "or already-planned steps together. Do not batch a step whose arguments depend on an earlier result; wait for that result first. Do not invent arguments.\n\n"
        "AVAILABLE TOOLS:\n" + "\n".join(catalog)
    )
    return {
        "type": "function",
        "function": {
            "name": TOOL_NAME,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    "steps": {
                        "type": "array",
                        "description": "Ordered tool operations to execute, maximum four.",
                        "minItems": 1,
                        "maxItems": MAX_BATCH_STEPS,
                        "items": {
                            "type": "object",
                            "properties": {
                                # Groq has intermittently rejected nested array-item enums
                                # during tool-call validation. Keep the provider schema simple;
                                # parse_request enforces this exact per-turn allow-list locally.
                                "tool": {"type": "string"},
                                "arguments": {
                                    "type": "object",
                                    "description": "Arguments for the selected tool. Use {} when it takes none.",
                                    "additionalProperties": True,
                                },
                            },
                            "required": ["tool", "arguments"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["steps"],
                "additionalProperties": False,
            },
        },
    }


def available_names(tool_schema: dict) -> set[str]:
    """Read the allow-list from the runtime-generated tool catalog."""
    try:
        description = tool_schema["function"]["description"]
    except (KeyError, TypeError):
        return set()
    names = set()
    in_catalog = False
    for line in description.splitlines():
        if line.strip() == "AVAILABLE TOOLS:":
            in_catalog = True
            continue
        if in_catalog and line.startswith("- "):
            name = line[2:].split(":", 1)[0].strip()
            if name:
                names.add(name)
    return names


def parse_request(raw, allowed_names: set[str]) -> tuple[list[dict] | None, str | None]:
    """Parse a native request. A legacy single-tool envelope is accepted for recovery."""
    payload, why = llm_recovery.parse_tool_args(raw)
    if payload is None:
        return None, f"invalid Yuki tool request: {why}"
    if not isinstance(payload, dict):
        return None, "invalid Yuki tool request: expected an object"

    steps = payload.get("steps")
    if steps is None and "tool" in payload:
        steps = [{"tool": payload.get("tool"), "arguments": payload.get("arguments", {})}]
    if not isinstance(steps, list) or not steps:
        return None, "invalid Yuki tool request: provide a non-empty steps array"
    if len(steps) > MAX_BATCH_STEPS:
        return None, f"invalid Yuki tool request: at most {MAX_BATCH_STEPS} steps are allowed"

    normalized = []
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            return None, f"invalid Yuki tool request: step {index} must be an object"
        name = step.get("tool")
        if not isinstance(name, str) or not name.strip():
            return None, f"invalid Yuki tool request: step {index} is missing its tool name"
        name = name.strip()
        if name not in allowed_names:
            return None, f"tool '{name}' is not available in this context"
        args = step.get("arguments", {})
        if isinstance(args, str):
            args, arg_error = llm_recovery.parse_tool_args(args)
            if args is None:
                return None, f"invalid arguments for {name}: {arg_error}"
        if not isinstance(args, dict):
            return None, f"invalid arguments for {name}: expected an object"
        normalized.append({"tool": name, "arguments": args})
    return normalized, None


def normalize_tool_call(function_name: str, raw, allowed_names: set[str]) -> tuple[list[dict] | None, str | None]:
    """Normalize native and provider-emitted direct skill calls into the same validated envelope."""
    payload, why = llm_recovery.parse_tool_args(raw)
    if payload is None:
        return None, f"invalid tool arguments: {why}"

    if function_name == TOOL_NAME:
        return parse_request(payload, allowed_names)

    if function_name not in allowed_names:
        return None, f"tool '{function_name}' is not available in this context"

    # Some Groq responses name the skill directly even though only yuki_tool was advertised.
    # Accept a valid native envelope only when it contains exactly this one requested skill.
    if isinstance(payload, dict) and ("steps" in payload or "tool" in payload):
        steps, error = parse_request(payload, allowed_names)
        if error:
            return None, error
        if len(steps) != 1 or steps[0]["tool"] != function_name:
            return None, f"direct call '{function_name}' contained a mismatched tool envelope"
        return steps, None

    return parse_request(
        {"steps": [{"tool": function_name, "arguments": payload}]},
        allowed_names,
    )


def step_key(step: dict) -> tuple[str, str]:
    """Stable deduplication key for one operation within a reply."""
    encoded = json.dumps(step["arguments"], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return step["tool"], encoded


def arguments_json(step: dict) -> str:
    return json.dumps(step["arguments"], ensure_ascii=False, separators=(",", ":"))
