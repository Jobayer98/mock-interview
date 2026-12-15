# Local operation and provider integration

## Configuration

The process reads environment variables directly. See [the example](../.env.example). Keep provider credentials outside the repository.

| Variable | Scope |
|---|---|
| ANTHROPIC_API_KEY | Browser and API-mode LLM access |
| MOCKINTERVIEW_HOME | Parent of the private sessions directory |
| MOCKINTERVIEW_GRADE_MODEL, MOCKINTERVIEW_TURN_MODEL | Browser model IDs. Verify access in your account. CLI equivalents are --model and --turn-model. |
| MOCKINTERVIEW_PROVIDER | Browser and LiveKit backend. Choose api for API access or cli for developer experiments. The browser flag --provider takes precedence. |
| LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET | Developer voice worker connection |
| MOCKINTERVIEW_STT, MOCKINTERVIEW_TTS, MOCKINTERVIEW_TTS_SPEED | LiveKit recognition, synthesis and speed overrides |
| MOCKINTERVIEW_RESUME | Optional local document for the developer voice worker. Never share one worker across candidates with this setting. |

For the optional worker, run `uv sync --locked --extra dev --extra live`, then `uv run --locked --extra live python -m mockinterview.live.agent dev`. Use only a private test room and disclose processing before joining. Browser speech is separate from this worker.

## Local browser API

The server listens on 127.0.0.1 port 8765. GET / issues an HttpOnly SameSite cookie. Keep requests on the same origin. POST JSON with a random 32-character lowercase hex session_id generated once in the tab. The cookie and browser identifier derive a separate storage ID. Keep using the original tab identifier for browser requests. The storage ID is for offline tools. This is local isolation, with no multi-account service or remote authentication.

| Route | Additional request fields | Response |
|---|---|---|
| /start | consent true, preferences object and optional resume with suffix and base64 content | Turn zero |
| /current | None | Last committed turn or final status |
| /answer | seq equal to previous sequence plus one, text up to 12,000 characters | Next turn. Repeating the last sequence returns the committed result. |
| /report | None | Cached or regenerated report. Suppressed feedback returns null. |
| /delete | None | Deletion confirmation |

Preferences include role, level, minutes, difficulty, phases, job_description and goals. Use the form to see valid choices. A turn includes lines, phase, finished, reason and session_id. The local server serializes work and limits requests to 60 per minute. Invalid data returns 400, origin or cookie failure 403, sequence or rate conflicts 409, oversized body 413, bad content type 415, and unavailable resume analysis 503. A model failure during grading leaves the item unscored.

## Data and providers

The browser sends the submitted file to the local Python process for temporary parsing. Raw audio can reach browser speech services before contact redaction. LiveKit sends audio through the configured speech providers. Job and goal matching use local keywords. Redacted resume text, question context and candidate answers can reach the selected model. Do not enter identifiers, confidential source code or secrets. Redaction is imperfect. The app keeps interview events, selected claims, answers, scores, review history and usage locally. It does not save raw audio. Acknowledged browser turns are checkpointed. Reports can be retried separately. A crash before a checkpoint may cause a repeated provider call.

Implement the LLM protocol in src/mockinterview/llm. Return LLMResult with text, latency, model and available usage. Raise a sanitized LLMError on incomplete responses. Register the adapter in the relevant entry point and use MeteredLLM for accounting. Unknown prices are tracked as unpriced calls. The Anthropic adapter implements [Messages](https://platform.claude.com/docs/en/api/messages/create) and consumes [streaming events](https://platform.claude.com/docs/en/build-with-claude/streaming). It buffers decisions until complete. Cancellation is cooperative between events and a socket timeout bounds waiting. Keep STT and TTS in the browser speech object or the LiveKit entry point. Never let a provider mutate SessionState.

## Review

Stop the local server before editing assessments. Read the saved session on the private machine. In the chosen question inspect the rubric, evaluation.signals, candidate answers and evaluation.answer_revision. Supply a JSON object with question_id, answer_revision, expected_revision (current number of reviews, initially zero), reviewer (pseudonym), reason, integer score from 1 to 4 and evidence. Evidence maps every credited signal ID to its quotation from one candidate turn. The reviewer is responsible for checking meaning. The software verifies the quotation and score ceiling.

Run `mockinterview --review SESSION_ID correction.json`. The application retains the original grade and rebuilds the report from the ordered corrections. Review files and earlier exports remain separate. Only existing graded phase items with valid evidence are supported. Reports with missing required evidence withhold the overall level.

## Offline inspection

Use `python -m mockinterview.replay FILE` to view a local session's interview lines, versions and grades on a private terminal. The [storage schema](schemas/session.schema.json) describes the completed JSON. `mockinterview --history` reports pending jobs, provider failures and unpriced calls. Review any failed session before using its report. The draft planner deprioritizes questions from the three latest local sessions. Difficulty can vary when avoiding repeats. Compare the actual difficulty shown in the report.
