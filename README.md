# Mock Interview AI

A local English practice interview for software engineering, data and product roles. Choose a duration and difficulty, add an optional resume, and practise technical reasoning, problem solving, practical work, communication, behavior and adaptability. Inspect the quotes behind the feedback and try the recommended drills.

**Development preview.** The rubrics and automated grades still need human review. Use synthetic examples while testing. This application is for preparation and self-assessment. Do not use it to make hiring decisions or expose the local server to a network.

## Install

Use Python 3.12 and uv from a checkout containing `pyproject.toml`. The project declares Python 3.11 or newer. Python 3.12 is the reference environment.

```sh
uv sync --locked --extra dev
uv run --locked mockinterview --help
```

To try the interview loop without credentials, start the text harness, enter `skip` at every prompt and submit with a blank line. The introduction and skips run locally. Substantive answers require a model.

```sh
uv run --locked mockinterview --phases technical practical --minutes 12 --no-save
```

The default CLI invokes a locally authenticated Claude CLI for development. For API mode, set `ANTHROPIC_API_KEY` in the process environment using your preferred secret manager. Model and speech services can incur costs. Set your provider spending limits before using them. The project does not load a local .env file automatically.

## Browser practice

For private developer testing with a signed-in Claude CLI, run the following without an API key.

```sh
uv run --locked python -m mockinterview.web --provider cli
```

For API mode, set ANTHROPIC_API_KEY and run the default command.

```sh
uv run --locked python -m mockinterview.web
```

Open [the local studio](http://127.0.0.1:8765/). Choose a role and level, then choose at least one topic. Allow two minutes plus one per topic, with a minimum of five minutes. A ten-minute interview can include all six topics. Review the data notice before consenting. PDF, DOCX and TXT are supported up to 5 MB.

### How the interview adapts

The interviewer greets you, invites an introduction and explores a project, job, course or learning experience before the scored questions. Mentioning a project listed on your resume can steer the discussion toward it. The opening is ungraded. You can ask for time, request a repeat, skip a single question or say “Go straight to the technical questions.”

Software engineering supports intern, junior, mid, senior and lead levels. The other profiles are junior backend engineer, junior frontend engineer, junior data analyst, senior data scientist and mid product manager. Set the role explicitly. A job description helps choose topics within it. The additional profiles use draft rubrics.

The duration is a budget. The interviewer can add cases when answers are short and move to closing when the remaining time is tight. It can finish early. Extra cases share a competency's weight. A partial interview produces partial feedback.

See the [engineering verification report](docs/engineering-fixes.md) for the role matrix, timing and reliability results. See the [interview lifecycle](docs/interview-lifecycle.md) for the decision rules, time limits and offline checks.

### Live speech in the browser

Choose a voice provider on the dashboard. Set its key in the server environment before launch. Claude handles interview planning, text turn decisions and scoring. The browser needs no LiveKit worker.

The interview rotates opening prompts and checks saved question IDs for the same role and level. In the browser, history is scoped to the local browser cookie. Active plans also count toward rotation. When several questions fit the same phase and difficulty equally well, your introduction and recent answers help select the topic. Mentioning PostgreSQL can lead to a SQL question. A small question pool can still lead to repeats.

During a live interview the voice model can propose a follow-up tied to something you just said. The server checks the transcript, screens for duplicate questions and enforces the phase budget locally. The interview room counts follow-ups separately, and new reports pair them with your replies.

| Mode | Server environment | Audio path |
| --- | --- | --- |
| OpenAI Realtime | `OPENAI_API_KEY`, optional `OPENAI_REALTIME_MODEL` (default `gpt-realtime-2.1`) | WebRTC |
| Gemini 3.8 Live | `GEMINI_API_KEY` | Gemini Live WebSocket |
| Read aloud & dictate | No additional key | Browser speech services with manual review |
| Text only | No additional key | No microphone |

For a private developer checkout with keys in a local, untracked `.env` and a signed-in Claude CLI, run `uv run --env-file .env python -m mockinterview.web --provider cli`. For Anthropic API mode use `--provider api` and set `ANTHROPIC_API_KEY`.

Start an interview and grant microphone permission. In live modes, the selected provider receives audio and prompts directly. Pauses can submit speech automatically. Use headphones and mute before a private conversation. The engine stores transcript text locally and uses it as evidence. Recognition errors can affect scores. After a reload, select **Reconnect** to re-enable the microphone. Switch to text if a connection fails. See [browser voice architecture](docs/browser-voice.md) for limits and verification.

Reload the same tab to recover the last committed turn. Unsaved edits can be lost. Keep the tab and its cookies until the session ends. The report offers print to PDF and JSON download. Store exports privately. Stop the server with Ctrl+C.

Live providers wait for 1200 ms of silence by default (`MOCKINTERVIEW_VOICE_PAUSE_MS`, 300–2000 ms). The browser then holds the answer until you have been quiet for about 2.2 seconds, or up to 4.5 seconds when the sentence sounds unfinished, so thinking pauses do not end it. The voice model selects follow-ups within the engine's limits while Claude prepares optional probes and grades completed questions in the background.

## React frontend development

The Python server serves the compiled React app directly. Running the app from a checkout or installed wheel does not require Node.js. The HTML file mounts React and supplies provider availability and the CLI notice flag.

Edit the React and TypeScript components in `frontend/src/`. Use Node.js 22 and run these commands from the repository root.

```sh
npm ci --prefix frontend
npm run build --prefix frontend
```

For development, start the Python server on port 8765, run `npm run dev --prefix frontend` in another terminal, and open [Vite](http://127.0.0.1:5173/). Vite provides React Fast Refresh and proxies requests to the local backend. Use the same port throughout an interview because tab storage is scoped to the origin.

Run `npm run typecheck --prefix frontend` for a standalone TypeScript check. The production build checks types and writes `src/mockinterview/web/app.js`. Commit that bundle alongside the source changes. CI checks that they match.

The stylesheet, icons, font and microphone AudioWorklet remain in `src/mockinterview/web/`. The server supplies the API and static files at the same origin.

## Text practice and local reports

```sh
uv run --locked mockinterview --provider api --minutes 20 --difficulty standard --phases technical behavioral --resume evals/resumes/junior_backend_01.txt --goals "SQL and teamwork"
uv run --locked mockinterview --history
uv run --locked mockinterview --report SESSION_ID
uv run --locked mockinterview --export SESSION_ID feedback.html
```

Replace SESSION_ID with an ID from the report or history. HTML exports are printable and JSON is also supported. The CLI keeps the legacy two-category planner when you supply `--technical` or `--behavioral`. CLI arguments can appear in shell history. Keep sensitive text out of flags.

Local JSON files are stored under `~/.mockinterview/sessions` unless you set `MOCKINTERVIEW_HOME`. Protect this directory using your OS account. Data is unencrypted at the application layer. Earlier checkout-based files remain under `data/sessions` and are outside the new history and cleanup commands. No automatic expiry is enabled. With the server stopped, `--delete-session SESSION_ID` removes one record, and `--purge-older-than 30` removes completed and unfinished sessions at least 30 days old. Exports, provider records and backups require separate handling. Use `--no-save` on the text path to avoid local session persistence.

## Project references

- [Configuration, API and reviewer instructions](docs/local-operations.md)
- [Architecture and release boundaries](docs/07-candidate-platform.md)
- [Progress and remaining gates](todo.md)
- [Contributing and tests](CONTRIBUTING.md) · [Conduct](CODE_OF_CONDUCT.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
