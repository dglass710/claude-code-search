#!/usr/bin/env python3
"""Search Claude Code conversation history across all projects."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, date
from pathlib import Path

PROJECTS_DIR = Path.home() / ".claude" / "projects"

_TTY = sys.stdout.isatty()
BOLD = "\033[1m" if _TTY else ""
DIM = "\033[2m" if _TTY else ""
YELLOW = "\033[1;33m" if _TTY else ""
GREEN = "\033[32m" if _TTY else ""
RESET = "\033[0m" if _TTY else ""


@dataclass
class Match:
    timestamp: str
    role: str
    snippet: str


@dataclass
class SessionResult:
    session_id: str
    cwd: str
    first_timestamp: str
    match_count: int = 0
    matches: list[Match] = field(default_factory=list)


def encode_cwd(cwd: str) -> str:
    """Encode a path the way Claude Code names project directories."""
    return re.sub(r"[^a-zA-Z0-9]", "-", cwd)


def format_tool_call(name: str, input_data: dict) -> str:
    """Format a tool call as searchable text: [Name] key: value | key: value"""
    parts: list[str] = []
    for key, value in input_data.items():
        s = str(value)
        if len(s) > 500:
            s = s[:500] + "..."
        parts.append(f"{key}: {s}")
    text = f"[{name}] {' | '.join(parts)}" if parts else f"[{name}]"
    return text[:2000]


def extract_texts(
    entry: dict,
    include_tools: bool = False,
    include_thinking: bool = False,
) -> list[tuple[str, str]]:
    """Extract searchable (role, text) pairs from a session entry.

    Roles: "user", "assistant", "tool_call", "tool_output", "thinking"
    """
    entry_type = entry.get("type")
    if entry_type not in ("user", "assistant"):
        return []

    content = entry.get("message", {}).get("content")
    if content is None:
        return []

    results: list[tuple[str, str]] = []

    if entry_type == "user":
        if isinstance(content, str):
            if content.strip():
                results.append(("user", content))
        elif isinstance(content, list):
            texts: list[str] = []
            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text":
                    t = item.get("text", "")
                    if t.strip():
                        texts.append(t)
                elif item.get("type") == "tool_result" and include_tools:
                    c = item.get("content", "")
                    if isinstance(c, str) and c.strip():
                        results.append(("tool_output", c))
                    elif isinstance(c, list):
                        for sub in c:
                            if isinstance(sub, dict) and sub.get("type") == "text":
                                t = sub.get("text", "")
                                if t.strip():
                                    results.append(("tool_output", t))
            if texts:
                results.insert(0, ("user", "\n".join(texts)))

    elif entry_type == "assistant":
        if isinstance(content, list):
            texts = []
            for item in content:
                if not isinstance(item, dict):
                    continue
                item_type = item.get("type")
                if item_type == "text":
                    t = item.get("text", "")
                    if t.strip():
                        texts.append(t)
                elif item_type == "tool_use" and include_tools:
                    results.append((
                        "tool_call",
                        format_tool_call(item.get("name", "?"), item.get("input", {})),
                    ))
                elif item_type == "thinking" and include_thinking:
                    t = item.get("thinking", "")
                    if t.strip():
                        results.append(("thinking", t))
            if texts:
                results.insert(0, ("assistant", "\n".join(texts)))

    return results


def make_snippet(text: str, match_start: int, match_end: int, context: int) -> str:
    """Create a context snippet around a match position."""
    start = max(0, match_start - context)
    end = min(len(text), match_end + context)

    # Extend to word boundaries
    if start > 0:
        space = text.rfind(" ", max(0, start - 20), start)
        if space != -1:
            start = space + 1
    if end < len(text):
        space = text.find(" ", end, min(len(text), end + 20))
        if space != -1:
            end = space

    snippet = text[start:end]
    snippet = re.sub(r"\s+", " ", snippet).strip()

    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return f"{prefix}{snippet}{suffix}"


def highlight_matches(text: str, pattern: re.Pattern[str]) -> str:
    """Highlight regex matches with ANSI yellow bold."""
    if not _TTY:
        return text
    return pattern.sub(lambda m: f"{YELLOW}{m.group()}{RESET}", text)


def parse_iso_timestamp(ts: str) -> datetime | None:
    """Parse ISO 8601 timestamp to datetime. Returns None on failure."""
    try:
        if ts.endswith("Z"):
            ts = ts[:-1] + "+00:00"
        return datetime.fromisoformat(ts)
    except (ValueError, TypeError):
        return None


def search_session_file(
    filepath: Path,
    pattern: re.Pattern[str],
    role_filter: str,
    project_filter: str | None,
    since: date | None,
    until: date | None,
    context_chars: int,
    max_snippets: int,
    include_tools: bool = False,
    include_thinking: bool = False,
) -> SessionResult | None:
    """Search a single session JSONL file. Returns None if no matches."""
    session_id: str | None = None
    cwd: str | None = None
    cwd_checked = False
    first_timestamp: str | None = None
    match_count = 0
    matches: list[Match] = []

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue

                # Extract metadata from first entry that has it
                if session_id is None and "sessionId" in entry:
                    session_id = entry["sessionId"]
                if cwd is None and "cwd" in entry:
                    cwd = entry["cwd"]

                # Early bail if project filter doesn't match
                if not cwd_checked and cwd is not None:
                    cwd_checked = True
                    if project_filter and project_filter.lower() not in cwd.lower():
                        return None

                # Date filter (once per entry, before text extraction)
                ts_str = entry.get("timestamp", "")
                if since or until:
                    ts = parse_iso_timestamp(ts_str)
                    if ts:
                        ts_date = ts.date()
                        if since and ts_date < since:
                            continue
                        if until and ts_date > until:
                            continue

                # Extract and search all content from this entry
                for role, text in extract_texts(entry, include_tools, include_thinking):
                    # Role filter applies to text messages only;
                    # tool_call/tool_output/thinking are gated by their include flags
                    if role in ("user", "assistant"):
                        if role_filter != "both" and role != role_filter:
                            continue

                    m = pattern.search(text)
                    if m:
                        match_count += 1
                        if first_timestamp is None:
                            first_timestamp = ts_str
                        if len(matches) < max_snippets:
                            snippet = make_snippet(text, m.start(), m.end(), context_chars)
                            matches.append(Match(timestamp=ts_str, role=role, snippet=snippet))
    except (OSError, UnicodeDecodeError):
        return None

    if match_count == 0 or not session_id or not cwd:
        return None

    return SessionResult(
        session_id=session_id,
        cwd=cwd,
        first_timestamp=first_timestamp or "",
        match_count=match_count,
        matches=matches,
    )


def find_session_files() -> list[Path]:
    """Find all session JSONL files (top-level only, skips subagent files)."""
    if not PROJECTS_DIR.exists():
        return []
    files: list[Path] = []
    for project_dir in PROJECTS_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        for f in project_dir.glob("*.jsonl"):
            if f.is_file():
                files.append(f)
    return files


def find_project_session_files(cwd: str) -> list[Path]:
    """Find session files for a specific project by exact cwd path."""
    if not PROJECTS_DIR.exists():
        return []
    encoded = encode_cwd(cwd)
    project_dir = PROJECTS_DIR / encoded
    if not project_dir.is_dir():
        return []
    return [f for f in project_dir.glob("*.jsonl") if f.is_file()]


def format_results(
    results: list[SessionResult], pattern: re.Pattern[str], max_results: int
) -> str:
    """Format search results for terminal output."""
    if not results:
        return "No matches found."

    results.sort(key=lambda r: r.first_timestamp, reverse=True)
    shown = results[:max_results]
    lines: list[str] = []

    for r in shown:
        project_name = Path(r.cwd).name
        ts = r.first_timestamp[:16].replace("T", " ") if r.first_timestamp else "?"
        plural = "es" if r.match_count != 1 else ""

        lines.append(f"{'=' * 70}")
        lines.append(
            f"  {BOLD}{project_name}{RESET}  {DIM}[{ts}]{RESET}  "
            f"({r.match_count} match{plural})"
        )
        lines.append(f"  {DIM}Session: {r.session_id}{RESET}")
        lines.append("")

        for m in r.matches:
            highlighted = highlight_matches(m.snippet, pattern)
            lines.append(f"  [{m.role}] {highlighted}")

        remaining = r.match_count - len(r.matches)
        if remaining > 0:
            plural_r = "es" if remaining != 1 else ""
            lines.append(f"  {DIM}... +{remaining} more match{plural_r}{RESET}")

        lines.append("")
        lines.append(
            f"  {GREEN}> cd \"{r.cwd}\" && claude -r {r.session_id}{RESET}"
        )
        lines.append("")

    if len(results) > max_results:
        hidden = len(results) - max_results
        lines.append(
            f"{DIM}({hidden} more sessions not shown — "
            f"use --max-results to increase){RESET}"
        )

    return "\n".join(lines)


def parse_date_arg(s: str) -> date:
    """Parse YYYY-MM-DD string to date, or raise argparse error."""
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError(f"Invalid date: {s} (expected YYYY-MM-DD)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Search Claude Code conversation history across all projects.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
examples:
  python search.py "database migration"
  python search.py "TODO" --role user --since 2026-04-01
  python search.py "error.*timeout" --regex --project job-search
  python search.py "refactor" --context 200 --max-results 50""",
    )
    parser.add_argument(
        "keyword", help="Search term (case-insensitive substring by default)"
    )
    parser.add_argument(
        "--regex", action="store_true", help="Treat keyword as a regular expression"
    )
    parser.add_argument(
        "--case-sensitive", action="store_true", help="Match case exactly"
    )
    parser.add_argument(
        "--role",
        choices=["user", "assistant", "both"],
        default="both",
        help="Filter by message role (default: both)",
    )
    parser.add_argument(
        "--project", help="Filter by project (substring match on cwd)"
    )
    parser.add_argument(
        "--since", type=parse_date_arg, help="Only after this date (YYYY-MM-DD)"
    )
    parser.add_argument(
        "--until", type=parse_date_arg, help="Only before this date (YYYY-MM-DD)"
    )
    parser.add_argument(
        "--context",
        type=int,
        default=100,
        help="Characters of context around match (default: 100)",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=20,
        help="Max sessions to display (default: 20)",
    )
    parser.add_argument(
        "--include-tools",
        action="store_true",
        help="Also search tool calls (names + inputs) and their outputs",
    )
    parser.add_argument(
        "--include-thinking",
        action="store_true",
        help="Also search Claude's thinking blocks",
    )

    args = parser.parse_args()

    # Build search pattern
    flags = 0 if args.case_sensitive else re.IGNORECASE
    try:
        raw = args.keyword if args.regex else re.escape(args.keyword)
        pattern = re.compile(raw, flags)
    except re.error as e:
        print(f"Invalid regex: {e}", file=sys.stderr)
        sys.exit(1)

    # Discover and search
    session_files = find_session_files()
    if not session_files:
        print("No session files found under ~/.claude/projects/", file=sys.stderr)
        sys.exit(1)

    results: list[SessionResult] = []
    for filepath in session_files:
        result = search_session_file(
            filepath=filepath,
            pattern=pattern,
            role_filter=args.role,
            project_filter=args.project,
            since=args.since,
            until=args.until,
            context_chars=args.context,
            max_snippets=3,
            include_tools=args.include_tools,
            include_thinking=args.include_thinking,
        )
        if result:
            results.append(result)

    # Output
    print(format_results(results, pattern, args.max_results))

    n_projects = len({f.parent.name for f in session_files})
    total_matches = sum(r.match_count for r in results)
    print(
        f"\n{DIM}Searched {len(session_files)} sessions across {n_projects} projects. "
        f"Found {total_matches} matches in {len(results)} sessions.{RESET}"
    )


if __name__ == "__main__":
    main()
