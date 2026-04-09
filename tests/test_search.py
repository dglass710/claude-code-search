"""Tests for search.py — core functions with synthetic JSONL data."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest

# Adjust path so we can import search.py from the repo root
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from search import (
    Match,
    SessionResult,
    encode_cwd,
    extract_texts,
    format_tool_call,
    make_snippet,
    search_session_file,
    format_results,
)


# --- extract_texts ---


def test_extract_user_string_content():
    entry = {"type": "user", "message": {"role": "user", "content": "hello world"}}
    assert extract_texts(entry) == [("user", "hello world")]


def test_extract_user_list_content_text_items():
    entry = {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"type": "text", "text": "line one"}, {"type": "text", "text": "line two"}],
        },
    }
    assert extract_texts(entry) == [("user", "line one\nline two")]


def test_extract_user_list_skips_tool_result_by_default():
    entry = {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "x", "content": "output"}],
        },
    }
    assert extract_texts(entry) == []


def test_extract_user_list_includes_tool_result_when_flag_set():
    entry = {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "x", "content": "git push output"}],
        },
    }
    result = extract_texts(entry, include_tools=True)
    assert len(result) == 1
    assert result[0] == ("tool_output", "git push output")


def test_extract_user_list_mixed_text_and_tool_result():
    entry = {
        "type": "user",
        "message": {
            "role": "user",
            "content": [
                {"type": "text", "text": "actual text"},
                {"type": "tool_result", "tool_use_id": "x", "content": "output"},
            ],
        },
    }
    # Without flag: only text
    assert extract_texts(entry) == [("user", "actual text")]
    # With flag: text + tool output
    result = extract_texts(entry, include_tools=True)
    assert result == [("user", "actual text"), ("tool_output", "output")]


def test_extract_assistant_text():
    entry = {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": "response here"}],
        },
    }
    assert extract_texts(entry) == [("assistant", "response here")]


def test_extract_assistant_thinking_skipped_by_default():
    entry = {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "thinking", "thinking": "deep thoughts"}],
        },
    }
    assert extract_texts(entry) == []


def test_extract_assistant_thinking_when_flag_set():
    entry = {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "thinking", "thinking": "deep thoughts"}],
        },
    }
    result = extract_texts(entry, include_thinking=True)
    assert result == [("thinking", "deep thoughts")]


def test_extract_assistant_tool_use_skipped_by_default():
    entry = {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "name": "Bash", "id": "x", "input": {"command": "ls"}}],
        },
    }
    assert extract_texts(entry) == []


def test_extract_assistant_tool_use_when_flag_set():
    entry = {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "name": "Bash", "id": "x", "input": {"command": "git push"}}],
        },
    }
    result = extract_texts(entry, include_tools=True)
    assert len(result) == 1
    assert result[0][0] == "tool_call"
    assert "Bash" in result[0][1]
    assert "git push" in result[0][1]


def test_extract_skips_non_searchable_types():
    for t in ["system", "file-history-snapshot", "permission-mode", "progress"]:
        assert extract_texts({"type": t, "content": "something"}) == []


def test_extract_empty_string_content():
    entry = {"type": "user", "message": {"role": "user", "content": "   "}}
    assert extract_texts(entry) == []


def test_extract_none_content():
    entry = {"type": "user", "message": {"role": "user", "content": None}}
    assert extract_texts(entry) == []


def test_extract_empty_thinking_skipped():
    entry = {
        "type": "assistant",
        "message": {"role": "assistant", "content": [{"type": "thinking", "thinking": ""}]},
    }
    assert extract_texts(entry, include_thinking=True) == []


# --- format_tool_call ---


def test_format_tool_call_basic():
    result = format_tool_call("Bash", {"command": "git status"})
    assert result == "[Bash] command: git status"


def test_format_tool_call_multiple_inputs():
    result = format_tool_call("Grep", {"pattern": "TODO", "path": "src/"})
    assert "[Grep]" in result
    assert "pattern: TODO" in result
    assert "path: src/" in result


def test_format_tool_call_truncates_long_input():
    long_val = "x" * 1000
    result = format_tool_call("Write", {"content": long_val})
    assert len(result) <= 2000
    assert "..." in result


def test_format_tool_call_empty_input():
    assert format_tool_call("Read", {}) == "[Read]"


# --- encode_cwd ---


def test_encode_cwd_windows_path():
    assert encode_cwd(r"C:\Users\dglas\Documents\git\job-search") == "C--Users-dglas-Documents-git-job-search"


def test_encode_cwd_unix_path():
    assert encode_cwd("/home/user/projects/my-app") == "-home-user-projects-my-app"


# --- make_snippet ---


def test_snippet_short_text():
    text = "hello world"
    assert make_snippet(text, 0, 5, context=100) == "hello world"


def test_snippet_with_ellipsis():
    text = "a " * 200  # 400 chars
    snippet = make_snippet(text, 200, 202, context=20)
    assert snippet.startswith("...")
    assert snippet.endswith("...")


def test_snippet_at_start():
    text = "keyword is at the start of this long text that goes on and on and on"
    snippet = make_snippet(text, 0, 7, context=20)
    assert not snippet.startswith("...")
    assert "keyword" in snippet


def test_snippet_at_end():
    text = "this is a long text that goes on and on and ends with keyword"
    snippet = make_snippet(text, 53, 60, context=20)
    assert snippet.endswith("keyword")
    assert not snippet.endswith("...")


def test_snippet_collapses_whitespace():
    text = "word\n\n  match  \n\nword"
    snippet = make_snippet(text, 6, 11, context=100)
    assert "\n" not in snippet


# --- search_session_file ---


def _write_session(tmp_path: Path, entries: list[dict]) -> Path:
    """Write a list of dicts as JSONL and return the file path."""
    p = tmp_path / "test-session.jsonl"
    with open(p, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")
    return p


def _user_entry(text: str, ts: str = "2026-04-08T12:00:00.000Z") -> dict:
    return {
        "type": "user",
        "message": {"role": "user", "content": text},
        "timestamp": ts,
        "cwd": r"C:\Users\test\project",
        "sessionId": "aaaa-bbbb-cccc",
    }


def _assistant_entry(text: str, ts: str = "2026-04-08T12:00:01.000Z") -> dict:
    return {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": text}],
        },
        "timestamp": ts,
        "cwd": r"C:\Users\test\project",
        "sessionId": "aaaa-bbbb-cccc",
    }


def _tool_use_entry(name: str, input_data: dict, ts: str = "2026-04-08T12:00:02.000Z") -> dict:
    return {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "name": name, "id": "tool-1", "input": input_data}],
        },
        "timestamp": ts,
        "cwd": r"C:\Users\test\project",
        "sessionId": "aaaa-bbbb-cccc",
    }


def _tool_result_entry(output: str, ts: str = "2026-04-08T12:00:03.000Z") -> dict:
    return {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tool-1", "content": output}],
        },
        "timestamp": ts,
        "cwd": r"C:\Users\test\project",
        "sessionId": "aaaa-bbbb-cccc",
    }


def _thinking_entry(thinking: str, ts: str = "2026-04-08T12:00:01.500Z") -> dict:
    return {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "thinking", "thinking": thinking}],
        },
        "timestamp": ts,
        "cwd": r"C:\Users\test\project",
        "sessionId": "aaaa-bbbb-cccc",
    }


def test_search_basic_match(tmp_path):
    f = _write_session(tmp_path, [
        _user_entry("I want to fix the database migration"),
        _assistant_entry("Let me check the migration files"),
    ])
    result = search_session_file(
        f, re.compile("migration", re.IGNORECASE), "both", None, None, None, 100, 3
    )
    assert result is not None
    assert result.match_count == 2
    assert result.session_id == "aaaa-bbbb-cccc"
    assert result.cwd == r"C:\Users\test\project"
    assert len(result.matches) == 2
    assert result.matches[0].role == "user"
    assert result.matches[1].role == "assistant"


def test_search_role_filter(tmp_path):
    f = _write_session(tmp_path, [
        _user_entry("fix the bug"),
        _assistant_entry("I found the bug in line 42"),
    ])
    result = search_session_file(
        f, re.compile("bug", re.IGNORECASE), "assistant", None, None, None, 100, 3
    )
    assert result is not None
    assert result.match_count == 1
    assert result.matches[0].role == "assistant"


def test_search_project_filter_match(tmp_path):
    f = _write_session(tmp_path, [_user_entry("hello world")])
    result = search_session_file(
        f, re.compile("hello"), "both", "test", None, None, 100, 3
    )
    assert result is not None


def test_search_project_filter_miss(tmp_path):
    f = _write_session(tmp_path, [_user_entry("hello world")])
    result = search_session_file(
        f, re.compile("hello"), "both", "nonexistent", None, None, 100, 3
    )
    assert result is None


def test_search_date_since(tmp_path):
    f = _write_session(tmp_path, [
        _user_entry("old message", ts="2026-03-01T10:00:00.000Z"),
        _user_entry("new message", ts="2026-04-15T10:00:00.000Z"),
    ])
    result = search_session_file(
        f, re.compile("message"), "both", None, date(2026, 4, 1), None, 100, 3
    )
    assert result is not None
    assert result.match_count == 1
    assert "new" in result.matches[0].snippet


def test_search_date_until(tmp_path):
    f = _write_session(tmp_path, [
        _user_entry("old message", ts="2026-03-01T10:00:00.000Z"),
        _user_entry("new message", ts="2026-04-15T10:00:00.000Z"),
    ])
    result = search_session_file(
        f, re.compile("message"), "both", None, None, date(2026, 3, 31), 100, 3
    )
    assert result is not None
    assert result.match_count == 1
    assert "old" in result.matches[0].snippet


def test_search_no_match(tmp_path):
    f = _write_session(tmp_path, [_user_entry("nothing relevant here")])
    result = search_session_file(
        f, re.compile("zzzzz"), "both", None, None, None, 100, 3
    )
    assert result is None


def test_search_max_snippets(tmp_path):
    entries = [_user_entry(f"match number {i}") for i in range(10)]
    f = _write_session(tmp_path, entries)
    result = search_session_file(
        f, re.compile("match"), "both", None, None, None, 100, 2
    )
    assert result is not None
    assert result.match_count == 10
    assert len(result.matches) == 2


def test_search_handles_malformed_json(tmp_path):
    p = tmp_path / "bad.jsonl"
    with open(p, "w") as f:
        f.write("not json\n")
        f.write(json.dumps(_user_entry("valid line")) + "\n")
    result = search_session_file(
        p, re.compile("valid"), "both", None, None, None, 100, 3
    )
    assert result is not None
    assert result.match_count == 1


def test_search_include_tools(tmp_path):
    f = _write_session(tmp_path, [
        _user_entry("run the deploy"),
        _tool_use_entry("Bash", {"command": "git push origin main"}),
        _tool_result_entry("Everything up-to-date"),
    ])
    # Without flag: only user text matches
    result = search_session_file(
        f, re.compile("git push"), "both", None, None, None, 100, 3
    )
    assert result is None

    # With flag: tool call matches
    result = search_session_file(
        f, re.compile("git push"), "both", None, None, None, 100, 3,
        include_tools=True,
    )
    assert result is not None
    assert result.match_count == 1
    assert result.matches[0].role == "tool_call"


def test_search_include_tools_output(tmp_path):
    f = _write_session(tmp_path, [
        _tool_use_entry("Bash", {"command": "ls"}),
        _tool_result_entry("file1.py\nfile2.py\nREADME.md"),
    ])
    result = search_session_file(
        f, re.compile("README"), "both", None, None, None, 100, 3,
        include_tools=True,
    )
    assert result is not None
    assert result.match_count == 1
    assert result.matches[0].role == "tool_output"


def test_search_include_thinking(tmp_path):
    f = _write_session(tmp_path, [
        _user_entry("explain the architecture"),
        _thinking_entry("The user wants to understand the layered architecture pattern"),
        _assistant_entry("The codebase uses a layered architecture."),
    ])
    # Without flag: thinking not searched
    result = search_session_file(
        f, re.compile("layered architecture"), "both", None, None, None, 100, 3
    )
    assert result is not None
    assert result.match_count == 1  # only assistant text
    assert result.matches[0].role == "assistant"

    # With flag: thinking also searched
    result = search_session_file(
        f, re.compile("layered architecture"), "both", None, None, None, 100, 3,
        include_thinking=True,
    )
    assert result is not None
    assert result.match_count == 2  # assistant text + thinking
    roles = {m.role for m in result.matches}
    assert "thinking" in roles
    assert "assistant" in roles


def test_search_tools_bypass_role_filter(tmp_path):
    """Tool calls/outputs should appear even when role filter is set."""
    f = _write_session(tmp_path, [
        _user_entry("deploy it"),
        _tool_use_entry("Bash", {"command": "deploy.sh"}),
        _assistant_entry("Deployed successfully"),
    ])
    # role=user, but include_tools should still find the tool call
    result = search_session_file(
        f, re.compile("deploy"), "user", None, None, None, 100, 3,
        include_tools=True,
    )
    assert result is not None
    roles = {m.role for m in result.matches}
    assert "user" in roles
    assert "tool_call" in roles
    assert "assistant" not in roles  # filtered out by role=user


# --- format_results ---


def test_format_no_results():
    assert format_results([], re.compile("x"), 20) == "No matches found."


def test_format_shows_resume_command():
    r = SessionResult(
        session_id="abc-123",
        cwd=r"C:\Users\test\project",
        first_timestamp="2026-04-08T12:00:00.000Z",
        match_count=1,
        matches=[Match(timestamp="2026-04-08T12:00:00.000Z", role="user", snippet="test")],
    )
    output = format_results([r], re.compile("test"), 20)
    assert "claude -r abc-123" in output
    assert r"C:\Users\test\project" in output


def test_format_respects_max_results():
    results = [
        SessionResult(
            session_id=f"id-{i}",
            cwd=r"C:\test",
            first_timestamp=f"2026-04-0{i}T12:00:00.000Z",
            match_count=1,
            matches=[Match(timestamp="", role="user", snippet="x")],
        )
        for i in range(1, 6)
    ]
    output = format_results(results, re.compile("x"), 2)
    assert "3 more sessions not shown" in output
