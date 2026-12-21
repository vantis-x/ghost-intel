# Move to Claude Opus 5.6 and Sonnet 5.6 (2026-12-21)

Guides read: https://platform.claude.com/docs/en/models/opus-5-6/migration-guide and
https://platform.claude.com/docs/en/models/sonnet-5-6/migration-guide

Ghost Intel never calls the Claude API itself. Every model call is one `claude -p` command, built at ghost/llm.py:142.

## Replaced spots (5.5 to 5.6)

| file:line | now | what it is |
|---|---|---|
| ghost/llm.py:31 | claude-sonnet-5-6 | the default model of every call |
| docs/privacy.md:13 | claude-sonnet-5-6 | the command shown to the user |
| tests/test_llm.py:64 | claude-sonnet-5-6 | expected command |
| tests/test_llm.py:70 | claude-sonnet-5-6 | expected cache key |
| tests/test_llm.py:213 | claude-sonnet-5-6 | expected cache key with a custom command |
| tests/test_lane_21d.py:263 | claude-opus-5-6 | writer model set in a test |
| tests/test_lane_21d.py:265 | claude-opus-5-6 | writer model expected back |

Kept: proof/curve-main-6042aa4.md:4 records which model made the 2026-12-13 measurement.

## Compatibility checks

Searched: ghost, scripts, bin, hooks, bench, skills, window, launchd, nightly.sh.

- `thinking: {type: "between_tools"}`: none found.
- `budget_tokens`: none found.
- Thinking turned off or disabled: none found.
- `temperature` as a request setting: none found.
- `top_p`: none found.
- `top_k`: none found.
- Assistant prefill (a last assistant message): none found. The prompt goes in on stdin as one user message.
- Forced tool use (`tool_choice` any or tool): none found. The picture call allows the Read tool and does not force it.
- `output_format`: none found.
- Nonstandard JSON schema keywords in structured outputs: none found. JSON is asked for in the prompt and read by `parse_json`.
- Editing earlier turns that carry thinking blocks: none found. Every call is a new one-message session.
- Code that reads `stop_reason` and needs a `refusal` branch: none found. The caller reads only the exit code and the reply text.
- Price or cost tables: none found. scripts/robot-report.py:83 prints the cost the CLI reports.

## Live calls

Made through `real_call` in ghost/llm.py with its own command, plus `--output-format json` to read back these fields.

| call shape | model returned | stop_reason | reply |
|---|---|---|---|
| text, default model | claude-sonnet-5-6 | end_turn | `{"pick": "A"}` |
| picture, Read tool on | claude-sonnet-5-6 | end_turn | `{"color": "blue"}` for a blue square |
| text, writer model set to Opus | claude-opus-5-6 | end_turn | `{"pick": "A"}` |
