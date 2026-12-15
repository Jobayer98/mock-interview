# Mock Interview AI

A local English practice interview for junior software engineers. Choose a duration and difficulty, add an optional resume, and practise technical reasoning, problem solving, practical work, communication, behavior and adaptability. Inspect the quotes behind the feedback and try the recommended drills.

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

Open [the local studio](http://127.0.0.1:8765/). Choose at least one topic and allow two minutes plus three per topic. Review the data notice before consenting. PDF, DOCX and TXT are supported up to 5 MB. For speech, enable dictation, finish each recording, correct the transcript and send it. If recognition is unavailable, type instead. This browser path uses browser speech services and explicit submission. The separate LiveKit worker tests continuous voice.

Reload the same tab to recover the last committed turn. Unsaved edits can be lost. Keep the tab and its cookies until the session ends. The report offers print to PDF and JSON download. Store exports privately. Stop the server with Ctrl+C.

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
