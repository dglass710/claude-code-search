#!/usr/bin/env python3
"""MCP server for searching Claude Code conversation history."""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from pathlib import Path

from mcp.server.fastmcp import FastMCP


class Role(str, Enum):
    user = "user"
    assistant = "assistant"
    both = "both"

from search import (
    SessionResult,
    find_project_session_files,
    find_session_files,
    search_session_file,
)

mcp = FastMCP(
    "claude-code-search",
    instructions=(
        "This server searches Claude Code conversation history stored in "
        "~/.claude/projects/. Use it when the user asks about past conversations, "
        "wants to find a previous session, recall what was discussed or decided, "
        "look up a command that was run, or resume a prior session.\n\n"
        "IMPORTANT: Always pass the current working directory as the 'project' "
        "parameter to scope results to the current project. Only pass '*' when "
        "the user explicitly asks to search across all projects.\n\n"
        "Each result includes a resume command: cd \"<path>\" && claude -r <id>"
    ),
)


@mcp.tool()
def search_conversations(
    query: str,
    project: str = "",
    regex: bool = False,
    role: Role = Role.both,
    include_tools: bool = False,
    include_thinking: bool = False,
    since: str = "",
    until: str = "",
    case_sensitive: bool = False,
    context_chars: int = 100,
    max_results: int = 20,
) -> str:
    """Search Claude Code conversation history for a keyword or pattern.

    Use this tool to find past sessions by topic, recall previous decisions,
    look up commands that were run, or locate a session to resume.

    By default searches user messages and assistant text responses. Enable
    include_tools to also search tool names, inputs (e.g. shell commands),
    and outputs. Enable include_thinking to search Claude's thinking blocks.

    Examples:
        - Find sessions about a topic: query="database migration"
        - Find a command that was run: query="git push", include_tools=True
        - Find what Claude considered: query="tradeoff", include_thinking=True
        - Search with regex: query="error.*timeout", regex=True
        - Search all projects: query="auth", project="*"

    Args:
        query: Search term (case-insensitive substring by default)
        project: Current working directory path to scope search to this project.
                 Pass '*' to search across ALL projects. You should almost always
                 pass the current working directory here.
        regex: Treat query as a regular expression
        role: Message role filter: 'user', 'assistant', or 'both'
        include_tools: Also search tool calls (names + inputs) and tool outputs
        include_thinking: Also search Claude's thinking blocks
        since: Only include messages after this date (YYYY-MM-DD)
        until: Only include messages before this date (YYYY-MM-DD)
        case_sensitive: Match case exactly
        context_chars: Characters of context around each match (default 100)
        max_results: Maximum number of sessions to return (default 20)
    """
    # Build pattern
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        raw = query if regex else re.escape(query)
        pattern = re.compile(raw, flags)
    except re.error as e:
        return f"Invalid regex: {e}"

    # Parse dates
    since_date = None
    until_date = None
    if since:
        try:
            since_date = datetime.strptime(since, "%Y-%m-%d").date()
        except ValueError:
            return f"Invalid since date: {since} (expected YYYY-MM-DD)"
    if until:
        try:
            until_date = datetime.strptime(until, "%Y-%m-%d").date()
        except ValueError:
            return f"Invalid until date: {until} (expected YYYY-MM-DD)"

    # Find session files — scoped to project or all
    if project and project != "*":
        # Exact project path — use directory encoding for fast lookup
        session_files = find_project_session_files(project)
        project_filter = None  # no substring filter needed
    else:
        session_files = find_session_files()
        project_filter = None

    if not session_files:
        if project and project != "*":
            return f"No sessions found for project: {project}"
        return "No session files found under ~/.claude/projects/"

    # Search
    results: list[SessionResult] = []
    for filepath in session_files:
        result = search_session_file(
            filepath=filepath,
            pattern=pattern,
            role_filter=role.value,
            project_filter=project_filter,
            since=since_date,
            until=until_date,
            context_chars=context_chars,
            max_snippets=3,
            include_tools=include_tools,
            include_thinking=include_thinking,
        )
        if result:
            results.append(result)

    if not results:
        scope = f"project {Path(project).name}" if project and project != "*" else "all projects"
        return f"No matches for \"{query}\" in {scope}."

    # Format output
    results.sort(key=lambda r: r.first_timestamp, reverse=True)
    shown = results[:max_results]
    lines: list[str] = []

    for r in shown:
        project_name = Path(r.cwd).name
        ts = r.first_timestamp[:16].replace("T", " ") if r.first_timestamp else "?"
        plural = "es" if r.match_count != 1 else ""

        lines.append(f"--- {project_name} [{ts}] ({r.match_count} match{plural}) ---")
        lines.append(f"Session: {r.session_id}")

        for m in r.matches:
            lines.append(f"  [{m.role}] {m.snippet}")

        remaining = r.match_count - len(r.matches)
        if remaining > 0:
            lines.append(f"  ... +{remaining} more")

        lines.append(f"Resume: cd \"{r.cwd}\" && claude -r {r.session_id}")
        lines.append("")

    if len(results) > max_results:
        lines.append(f"({len(results) - max_results} more sessions not shown)")

    total = sum(r.match_count for r in results)
    n_projects = len({Path(r.cwd).name for r in results})
    lines.append(
        f"Found {total} matches in {len(results)} sessions "
        f"across {n_projects} project(s)."
    )

    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run()
