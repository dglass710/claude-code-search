# Claude Code Search

A search primitive for agents, not a search engine for humans.

Search your [Claude Code](https://docs.anthropic.com/en/docs/claude-code) conversation history across all projects. Returns snippets, session IDs, and ready-to-run resume commands. Works as a **standalone CLI** or as a **global MCP server** that gives every Claude Code session the ability to recall past conversations.

## Why a primitive, not a product

Claude Code's built-in `--resume` shows roughly 20 recent sessions with truncated titles. No content search. No way to find that session from last week where you discussed the database migration. This pain point has spawned 35+ tools across GitHub, npm, PyPI, and the MCP ecosystem.

Those tools ship impressive feature lists: terminal UIs with vim-style navigation, fuzzy matching, SQLite FTS5 indexes, BM25 and TF-IDF ranking, vector embeddings via local MiniLM models, semantic search, AI-generated session summaries, desktop GUIs, background indexing daemons, web dashboards, and conversation analytics. Every one of those features solves a real problem — for a human reader. TUIs exist so a person can scan results quickly. Fuzzy matching exists because people misremember phrases. Ranking algorithms exist because a person won't read past the fifth hit. Semantic search exists because a person can't always think of the exact keyword. Pre-built summaries exist because reading raw transcripts is slow.

None of that applies when an LLM is the one running the search and reading the output. The model already does fuzzy reasoning, semantic understanding, and relevance ranking natively, in the same call where it interprets the user's natural-language request. You ask "which session was that thing about the OCI ARM setup," it issues a couple of keyword searches, sees that one session has 34 hits on relevant terms while two others have one stray mention each, and tells you with high confidence which session it is and hands you the resume command. No ranking algorithm needed. No embedding index needed. No fuzzy matcher needed. The model *is* the ranking algorithm, and a better one than anything you could hand-code, because it understands what you actually meant.

This is the Unix philosophy applied to LLM tooling. A small, sharp primitive that does one thing well, composed by something smarter. The competing tools are closed mini-applications that bundle the search engine, the UI, and the ranking logic into one system designed for a human end-user. This tool is a primitive, and the model is the application. That architecture gets better for free as models improve — no update needed, because the intelligence lives in the consumer of the tool, not the tool itself. Features that competitors ship as code, this tool gets for free as emergent model capability: semantic search, cross-session threading, structured digests, follow-up disambiguation.

## What it searches

Claude Code stores full conversation transcripts as JSONL files under `~/.claude/projects/`. This tool scans those files and searches:

- **User messages** and **assistant responses** (default)
- **Tool calls** — tool names, inputs (shell commands, file paths), and outputs (`--include-tools`)
- **Thinking blocks** — Claude's internal reasoning (`--include-thinking`)

Each result returns the role, match count, context snippet, session ID, and a copy-paste resume command — raw signal for the model (or you) to reason over.

## Zero install

Two Python files. Standard library only for the CLI. No index to build, no daemon to run, no embedding model to download, no compiler toolchain, no Node runtime.

Clone the repo:

```bash
git clone https://github.com/dglass710/claude-code-search.git
cd claude-code-search
```

### CLI

No install needed. Run directly:

```bash
python search.py "your search term"
```

### MCP server (global, all projects)

The MCP server requires one dependency:

```bash
pip install mcp
```

Add the server to your `~/.claude.json` (the user-level Claude Code config). If the file already exists, add the `claude-code-search` entry inside the existing `mcpServers` object:

```json
{
  "mcpServers": {
    "claude-code-search": {
      "type": "stdio",
      "command": "python",
      "args": ["/absolute/path/to/claude-code-search/mcp_server.py"]
    }
  }
}
```

Replace `/absolute/path/to/` with the actual path where you cloned the repo.

Restart Claude Code. The `search_conversations` tool will be available in every project.

## CLI usage

```bash
python search.py "keyword"                                    # basic search
python search.py "TODO" --role user --since 2026-04-01        # user messages after a date
python search.py "error.*timeout" --regex --project my-app    # regex, scoped to project
python search.py "git push" --include-tools                   # find tool calls
python search.py "refactor" --context 200 --max-results 50    # more context, more results
python search.py "tradeoff" --include-thinking                # search thinking blocks
```

### CLI flags

| Flag | Description |
|---|---|
| `--regex` | Treat keyword as a regular expression |
| `--case-sensitive` | Match case exactly |
| `--role {user,assistant,both}` | Filter by message role (default: `both`) |
| `--project NAME` | Filter by project (substring match on working directory) |
| `--since YYYY-MM-DD` | Only include messages after this date |
| `--until YYYY-MM-DD` | Only include messages before this date |
| `--context N` | Characters of context around match (default: 100) |
| `--max-results N` | Maximum sessions to display (default: 20) |
| `--include-tools` | Also search tool calls and their outputs |
| `--include-thinking` | Also search Claude's thinking blocks |

### Example output

```
======================================================================
  job-search  [2026-04-08 11:52]  (3 matches)
  Session: 51f25749-83d3-41f1-b46e-ac243e05becc

  [user] ...this directory is not being tracked by git or gh...
  [assistant] ...Let me check the current git state...

  > cd "C:\Users\dglas\Documents\git\job-search" && claude -r 51f25749-83d3-41f1-b46e-ac243e05becc
```

Each result includes a copy-paste-ready resume command.

## MCP server usage

Once configured, Claude Code agents can call `search_conversations` directly. The server auto-scopes searches to the current project by default — pass `*` as the project to search everything.

The agent sees these parameters:

| Parameter | Type | Default | Description |
|---|---|---|---|
| `query` | string | *(required)* | Search term |
| `project` | string | `""` | Working directory path, or `*` for all projects |
| `regex` | boolean | `false` | Treat query as regex |
| `role` | enum | `both` | `user`, `assistant`, or `both` |
| `include_tools` | boolean | `false` | Search tool calls and outputs |
| `include_thinking` | boolean | `false` | Search thinking blocks |
| `since` | string | `""` | After this date (YYYY-MM-DD) |
| `until` | string | `""` | Before this date (YYYY-MM-DD) |
| `case_sensitive` | boolean | `false` | Exact case matching |
| `context_chars` | integer | `100` | Context around match |
| `max_results` | integer | `20` | Max sessions returned |

## How it works

Claude Code stores conversations in `~/.claude/projects/<encoded-cwd>/<session-id>.jsonl`. Each JSONL file is a full session transcript with user messages, assistant responses, tool calls, and thinking blocks.

This tool scans those files line by line (no index, no database) and extracts searchable text from each entry. The encoded directory names are lossy, so the actual working directory is always read from inside the JSONL entries.

## Not for everyone

This is a deliberately minimal, opinionated tool. If you want a terminal UI to browse sessions yourself, a desktop app with analytics dashboards, or a pre-built semantic search engine, other tools exist for that and some of them are excellent. This is for people who want the agent as the interface and need a clean primitive underneath.

## Running tests

```bash
pip install pytest
python -m pytest tests/ -v
```

## License

MIT
