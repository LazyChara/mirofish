"""Upstream must only ever see an official CLI identity.

The Mirasim desktop client spawns the real Claude Code CLI, so the product
never produces a request from any other stack. A caller reaching this relay
through an API gateway would otherwise leak its own user-agent upstream.
"""

from mirofish.upstream import DEFAULT_CLAUDE_CLI_USER_AGENT


def headers_for(state, caller_headers, alias="work"):
    return state.upstream._message_request_headers(
        alias, caller_headers, "session-1", "call-1", probe=False)


def test_gateway_user_agent_is_replaced(state):
    sent = headers_for(state, {"user-agent": "httpx/0.27.0"})
    assert sent["user-agent"] == DEFAULT_CLAUDE_CLI_USER_AGENT
    assert sent["x-app"] == "cli"
    assert sent["x-stainless-lang"] == "js"


def test_missing_user_agent_is_filled_in(state):
    sent = headers_for(state, {})
    assert sent["user-agent"] == DEFAULT_CLAUDE_CLI_USER_AGENT


def test_official_cli_is_forwarded_unchanged(state):
    caller = {
        "user-agent": "claude-cli/2.1.241 (external, mirasim)",
        "x-stainless-arch": "arm64",
        "x-stainless-package-version": "0.112.1",
    }
    sent = headers_for(state, caller)
    # The real client knows its own build better than this relay does.
    assert sent["user-agent"] == caller["user-agent"]
    assert sent["x-stainless-arch"] == "arm64"
    assert sent["x-stainless-package-version"] == "0.112.1"


def test_fingerprint_is_per_account_and_stable(state):
    first = state.upstream._client_fingerprint("work")
    assert state.upstream._client_fingerprint("work") == first
    others = {tuple(sorted(state.upstream._client_fingerprint(f"acct{i}").items()))
              for i in range(12)}
    # One shared constant would collapse every account onto one machine.
    assert len(others) > 1


def test_configured_user_agent_wins(state):
    state.upstream.settings.claude_cli_user_agent = "claude-cli/9.9.9 (external, mirasim)"
    try:
        sent = headers_for(state, {"user-agent": "httpx/0.27.0"})
        assert sent["user-agent"] == "claude-cli/9.9.9 (external, mirasim)"
    finally:
        state.upstream.settings.claude_cli_user_agent = ""


def test_probe_stays_lean(state):
    sent = state.upstream._message_request_headers(
        "work", {"user-agent": "httpx/0.27.0"}, "", "call-1", probe=True)
    # The product's usage probe carries no client fingerprint at all.
    assert "x-app" not in sent
    assert sent["x-mirasim-probe"] == "usage"
