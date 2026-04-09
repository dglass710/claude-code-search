# Claude Code Conversation Search

Cross-project search tool for Claude Code conversation history. Searches full
transcripts (user messages, assistant responses) across all projects stored in
`~/.claude/projects/`, returning session IDs and ready-to-run resume commands.

## JSONL Schema (observed April 2026)

### `~/.claude/history.jsonl` — prompt log

One JSON object per line. Every prompt the user types.

| Field | Type | Example |
|-------|------|---------|
| `display` | string | Raw text typed (`"git push"`, `"/skills"`) |
| `pastedContents` | dict | Pasted text blocks (usually `{}`) |
| `timestamp` | int | Unix **milliseconds**: `1773410338845` |
| `project` | string | Windows path: `C:\Users\dglas\Documents\git\job-search` |
| `sessionId` | string | UUID: `1a6a63c8-75fa-4271-9895-11f734dd59b9` |

### `~/.claude/projects/<encoded-cwd>/<session-id>.jsonl` — full transcripts

One JSON object per line. Each line has a `type` field.

**Searchable entry types:**

#### `type: "user"` — user messages

```json
{
  "type": "user",
  "message": { "role": "user", "content": "<string or list>" },
  "timestamp": "2026-04-08T11:52:31.543Z",
  "cwd": "C:\\Users\\dglas\\Documents\\git\\job-search",
  "sessionId": "51f25749-83d3-41f1-b46e-ac243e05becc",
  "uuid": "...", "parentUuid": "...", "promptId": "...",
  "version": "...", "gitBranch": "...", "permissionMode": "...",
  "userType": "...", "entrypoint": "...", "isSidechain": false
}
```

`message.content` is **either**:
- A **string** — the user's actual text (may include system-injected XML tags
  like `<local-command-caveat>`, `<command-name>`, `<system-reminder>`)
- A **list** of items:
  - `{"type": "text", "text": "..."}` — user text (from skills, pasted content)
  - `{"type": "tool_result", "tool_use_id": "...", "content": "..."}` — tool
    output sent back to Claude (content is a string)

#### `type: "assistant"` — Claude's responses

```json
{
  "type": "assistant",
  "message": {
    "role": "assistant",
    "model": "claude-opus-4-6",
    "content": [{"type": "text", "text": "..."}]
  },
  "requestId": "...",
  "timestamp": "2026-04-08T11:52:35.574Z",
  "cwd": "...", "sessionId": "...", "uuid": "...", "parentUuid": "..."
}
```

`message.content` is always a **list**, but each entry contains only **one
content type** (never mixed in a single JSONL line):
- `[{"type": "text", "text": "..."}]` — response text (searchable)
- `[{"type": "thinking", "thinking": "..."}]` — thinking block (can be empty)
- `[{"type": "tool_use", "name": "Bash", "id": "...", "input": {...}}]` — tool call

#### `type: "system"` — system messages

Has `subtype` (e.g. `"local_command"`), `content` (string), `level`.

**Metadata entry types (not searched):**

| Type | Purpose |
|------|---------|
| `file-history-snapshot` | File state for undo (`snapshot.trackedFileBackups`) |
| `permission-mode` | Permission changes (`permissionMode` field) |
| `last-prompt` | Last prompt pointer (`lastPrompt` field) |
| `progress` | Hook execution data |
| `attachment` | File attachments |
| `agent-name` | Subagent session names (`agentName`) |
| `custom-title` | Custom session titles (`customTitle`) |
| `queue-operation` | Prompt queue ops (`operation`, `content`) |

### Subagent files

Located at `<session-id>/subagents/agent-*.jsonl` with a companion
`agent-*.meta.json` containing `{"agentType": "...", "description": "..."}`.
Same JSONL schema as parent sessions. **Not searched in v1.**

## Encoded-cwd rule

The folder name under `projects/` encodes the working directory by replacing
every non-alphanumeric character with `-`. This is **lossy** — dashes in real
paths collide with separator dashes.

**Rule: always read `cwd` from inside the JSONL entries, never decode the
folder name.**

## Resume command

`claude -r <session-id>` **must** be run from the original working directory.
Every search result includes a copy-paste-ready command:

```
cd "C:\Users\dglas\Documents\git\job-search" && claude -r 51f25749-...
```

## Timestamp formats

- `history.jsonl`: Unix **milliseconds** (int) — `1773410338845`
- Session JSONL: **ISO 8601** (string) — `"2026-04-08T11:52:31.543Z"`

## Project conventions

- Python 3.10+ with type annotations
- Single-script architecture: `search.py`
- No external dependencies (stdlib only)
- Tests in `tests/`, run with `python -m pytest`
- No database, no index — plain file scan

## Common commands

```bash
python search.py "keyword"                           # basic search
python search.py "TODO" --role user --since 2026-04-01
python search.py "error.*timeout" --regex --project job-search
python search.py "refactor" --context 200 --max-results 50
python -m pytest                                      # run tests
```

## Known edge cases

- User `message.content` can be string OR list — must handle both
- `tool_result` items in user content lists are tool output, not user text
- Assistant content is single-type per entry but code handles mixed for safety
- Some user entries are system-injected (slash commands, local command output)
  and contain XML tags — searched as-is
- `cwd` and `sessionId` are not on every entry type — only on `user`,
  `assistant`, `system`, `progress`, `attachment`
- Empty `thinking` blocks exist (empty string) — skipped by strip check
- All paths are Windows-style with backslashes in `cwd` field

## What NOT to do

- Don't add a database or indexing layer
- Don't build a TUI or interactive UI
- Don't wrap this in an MCP server
- Don't search subagent files (v2)
- Don't decode folder names to get cwd
