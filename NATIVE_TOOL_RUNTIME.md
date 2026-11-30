# Yuki Native Tool Runtime

Yuki now exposes one model-facing function, `yuki_tool`, instead of sending a separate
function schema for every available skill. The Python application remains the source
of truth for what tools exist and how they execute.

## Request flow

1. `skills.select_skills()` chooses the capabilities relevant to the current message.
2. `tool_runtime.schema()` builds one compact function schema with a short, turn-scoped
   catalog of those capabilities.
3. The model returns an ordered `steps` array. A single request can contain up to four
   already-planned operations.
4. `tool_runtime.parse_request()` validates the envelope and checks every requested
   tool against the current allow-list.
5. `skills.call_skill()` performs the existing argument coercion, required-field checks,
   permission checks, timeout handling, status updates, and exception isolation.
6. The bot returns bounded results to the model and retains its existing research pacing,
   file-creation follow-up, and final-answer recovery behavior.

Example model request:

```json
{
  "steps": [
    {"tool": "web_search", "arguments": {"query": "Yuki bot architecture", "news": false}},
    {"tool": "get_server_info", "arguments": {}}
  ]
}
```

Steps run sequentially in the order supplied. The model should batch independent or
already-planned work; it should not assume a later step can inspect an earlier step's
result before that result is returned to the model.

## Adding a skill

Continue adding skills in `skills.py` with the existing `@skill(...)` decorator.
The runtime automatically includes a skill only when `select_skills()` makes it
available for the current request. No new model-facing function schema is needed.

The runtime is intentionally an adapter around the existing registry. It does not
bypass `skills.call_skill()`, Discord visibility checks, owner-only restrictions,
Python fallback controls, or per-skill timeouts.

## Reliability and limits

- Unknown or unavailable tool names are rejected before dispatch.
- Malformed envelopes and non-object arguments return a recoverable tool result.
- Existing argument coercion and required-argument validation remain in force.
- Exact repeated operations reuse their earlier result within the same reply, avoiding duplicate work without sharing results across users or turns.
- A maximum of four operations can be batched in one model call.
- Per-skill result limits remain in force; combined batch output is capped at 7,000
  characters before it is sent back to the model.
- Side-effecting skills are not blindly retried after execution, avoiding duplicate
  Discord actions or file creation.
- Existing Groq request/usage monitoring remains the source of actual token counts.

## Tests

Run the focused runtime tests with:

```bash
python -m unittest discover -s tests -p 'test_tool_runtime.py'
```

The runtime is integrated on the `yuki-native-tool-runtime` development branch. Keep
production on `main` until the branch has been exercised against the configured Groq
model and a Discord test server.
