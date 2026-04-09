# Claude Code Search

Search your [Claude Code](https://docs.anthropic.com/en/docs/claude-code) conversation history across all projects. Find past sessions by keyword, topic, date, or project, then jump straight back in with `claude -r`.

Works as a **standalone CLI** or as a **global MCP server** that gives every Claude Code session the ability to recall past conversations.

## What it searches

Claude Code stores full conversation transcripts as JSONL files under `~/.claude/projects/`. This tool scans those files and searches:

- **User messages** and **assistant responses** (default)
- **Tool calls** — tool names, inputs (shell commands, file paths), and outputs (`--include-tools`)
- **Thinking blocks** — Claude's internal reasoning (`--include-thinking`)

## Requirements

- Python 3.10+
- No external dependencies for the CLI (`search.py` uses stdlib only)
- The MCP server requires the [`mcp`](https://pypi.org/project/mcp/) package (`pip install mcp`)

## Installation

Clone the repo:

```bash
git clone https://github.com/dglass710/claude-code-search.git
cd claude-code-search
```

### CLI only

No install needed. Run directly:

```bash
python search.py "your search term"
```

### MCP server (global, all projects)

1. Install the MCP dependency:

   ```bash
   pip install mcp
   ```

2. Add the server to your `~/.claude.json` (the user-level Claude Code config). If the file already exists, add the `claude-code-search` entry inside the existing `mcpServers` object:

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

3. Restart Claude Code. The `search_conversations` tool will be available in every project.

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

Once configured, Claude Code agents can call `search_conversations` directly. The server scopes searches to the current project by default — pass `*` as the project to search everything.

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

## Running tests

```bash
pip install pytest
python -m pytest tests/ -v
```

## License

MIT
