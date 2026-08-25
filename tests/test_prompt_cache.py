"""Cache breakpoints restored for callers that cannot express them.

A gateway that translates Codex Responses or OpenAI Chat into Anthropic
Messages cannot carry a breakpoint over, because neither source protocol has
the concept. Without one every relayed turn is billed as a full cache miss.
"""

import json

from mirofish.upstream import _with_cache_breakpoints

LONG = "You are a meticulous reviewer. Answer in one short line. " * 60
SHORT = "Be terse."


def marks(payload):
    """Where breakpoints ended up, as readable labels."""
    found = []
    system = payload.get("system")
    if isinstance(system, list):
        for index, block in enumerate(system):
            if isinstance(block, dict) and "cache_control" in block:
                found.append(f"system[{index}]")
    for index, message in enumerate(payload.get("messages") or []):
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            for position, block in enumerate(content):
                if isinstance(block, dict) and "cache_control" in block:
                    found.append(f"messages[{index}][{position}]")
    return found


def test_long_system_gets_a_breakpoint():
    result = _with_cache_breakpoints({
        "model": "claude-opus-5", "system": LONG,
        "messages": [{"role": "user", "content": "hi"}]})
    assert marks(result) == ["system[0]"]
    # The string system is upgraded to blocks, keeping the caller's text.
    assert result["system"][0]["text"] == LONG


def test_long_last_user_turn_also_gets_one():
    result = _with_cache_breakpoints({
        "model": "claude-opus-5", "system": LONG,
        "messages": [{"role": "user", "content": LONG}]})
    assert marks(result) == ["system[0]", "messages[0][0]"]


def test_at_most_two_breakpoints():
    result = _with_cache_breakpoints({
        "model": "claude-opus-5", "system": LONG,
        "messages": [{"role": "user", "content": LONG},
                     {"role": "assistant", "content": LONG},
                     {"role": "user", "content": LONG}]})
    # Anthropic allows four; spend two on the prefix that actually repeats.
    assert len(marks(result)) == 2


def test_caller_breakpoints_are_left_alone():
    payload = {
        "model": "claude-opus-5",
        "system": [{"type": "text", "text": LONG,
                    "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": LONG}]}
    result = _with_cache_breakpoints(payload)
    # An official client manages its own strategy; adding to it would change
    # which prefix is cached.
    assert result is payload
    assert marks(result) == ["system[0]"]


def test_short_prompt_gets_none():
    # Below the model's minimum cacheable length a breakpoint only costs a write.
    result = _with_cache_breakpoints({
        "model": "claude-opus-5", "system": SHORT,
        "messages": [{"role": "user", "content": "hi"}]})
    assert marks(result) == []


def test_caller_payload_is_not_mutated():
    payload = {"model": "claude-opus-5", "system": LONG,
               "messages": [{"role": "user", "content": LONG}]}
    before = json.dumps(payload, sort_keys=True)
    _with_cache_breakpoints(payload)
    assert json.dumps(payload, sort_keys=True) == before
