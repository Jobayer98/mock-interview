# Browser voice architecture

The local preview supports two native audio transports. The candidate selects one before starting. A voice session has one active provider. The browser never sends raw audio to the local HTTP server.

```mermaid
sequenceDiagram
    participant B as Browser
    participant S as Local interview server
    participant V as Voice provider
    participant G as Claude planner and grader
    B->>S: Consent, preferences, optional resume
    S->>G: Analyze and personalize if requested
    S-->>B: Opening prompt and checkpoint
    B->>S: Provider, sequence, optional SDP offer
    S->>V: Negotiate with server credentials
    S-->>B: SDP answer or single-use token and phase plan
    S-)G: Prepare optional follow-ups in one background batch
    B->>V: Preload phase plan and opening prompt
    B->>V: Direct microphone audio
    V-->>B: Speaker audio
    V-->>B: Input transcription and next_turn call
    B->>S: Transcript, move, optional question and anchor, sequence
    S->>S: Check limits and select approved question locally
    S-)G: Grade closed questions in background
    S-->>B: Committed prompt, topic, progress
    B->>V: Tool result with approved prompt
    V-->>B: Spoken turn
    B->>S: Request report after closing microphone
    S-->>B: Report once outstanding grades settle
```

## Ownership and evidence

- **Browser** owns device permission, playback, mute, interruption, transcript display and switching to text. OpenAI uses [Realtime calls](https://developers.openai.com/api/reference/resources/realtime/subresources/calls/methods/create) and a WebRTC data channel. [Gemini 3.8 Live](https://aistudio.google.com/docs/models/gemini-3.8-live) uses 16 kHz mono PCM input and 24 kHz output over a WebSocket with [ephemeral credentials](https://aistudio.google.com/docs/live-api/ephemeral-tokens).
- **Voice model** can acknowledge speech immediately. It calls `next_turn` with a move and optionally drafts a short question with a verbatim anchor from the latest answer. Python checks the anchor, shared terms, wording, repetition and difficulty. Rejected drafts fall back to available prompts or advance. Only input transcripts supply answer evidence. The browser deduplicates tool IDs and pauses on missing transcripts or stalled calls.
- **Turn endings** are decided in the browser, not by the provider's pause alone. A tool call is held until the candidate has been quiet for 2.2 s (3.5 s when the transcript has no closing punctuation, 4.5 s when it trails off as in "and then", 0.9 s after a short command), and anything said meanwhile joins the same answer. If they talk over a question within 2.5 s of its audio starting, the words go to the previous answer (`continued`), that answer is graded again and the question is repeated. The first three words or fewer on a scored question never close it.
- **Silence** is never left unexplained. The interviewer gives a short nudge after 5 s of silence and moves on after 10 s (three times longer when the candidate asked for a moment). Any sound holds the question, a microphone that sends nothing is reported instead, and after two unanswered questions in a row the interview waits. Silence is saved as `[no answer]`, never as words. A prompt with no audio within 12 s is sent again once before reconnecting.
- **Claude** prepares optional follow-ups in a background batch during the opening. Bank prompts and phase-specific questions remain available if planning runs late or the topic changes. No live question depends on a Claude response. Text and manual dictation retain their existing turn model.
- **Adaptive selection** uses recent topic keywords to break ties between equally suitable questions before a phase starts. Personalized questions stay pinned. The checkpoint preserves the selected question and prior prompts across reconnects. English phrase cues help avoid requesting examples, reasons or trade-offs already given. Keyword overlap can miss paraphrases or misinterpret a mention. These cues never set scores.
- **Server** authorizes negotiation against the active checkpoint, owner cookie and expected turn. The engine owns pacing, question selection, follow-up limits, stop conditions and rubrics. One warm engine retains grading jobs for the active local interview. If it is evicted or restarted, the checkpoint retains outstanding work for settlement before reporting.
- **Evidence** is the provider's transcript. Recognition can mishear technical terms. The report records the engine's intended questions, which may differ from the spoken rendition. The local app stores no raw audio. Provider handling and retention depend on account terms. This client-mediated design is for personal practice. A browser can modify a transcript.

## Verification and operational limits

The remaining delay includes end-of-speech detection, transcription, provider inference, a local checkpoint write and playback. The microphone pauses during the local commit. Final scores can take longer than the conversation. A pending report is recoverable from the same tab after a server restart. Measure audible latency with each provider before setting an SLA.

Run `uv run --locked --extra dev pytest` and `uv run --no-project --with playwright python tests/check_browser.py`. The browser suite uses Chrome's synthetic microphone, mocked provider transports and a fake grader.

Before inviting candidates, run a paid canary with each provider and synthetic details. Verify the audible opening, long pauses, mid-sentence interruption, code terms, two people talking nearby, microphone denial, a lost connection during submission, reload, repeated tool events, end of interview and report evidence. Include at least one full 30-minute session per provider. The browser reconnects to the committed prompt on its own, up to three times in a row (a committed turn resets the count), then shows a manual Reconnect button. If the provider hears speech but never calls `next_turn`, the browser continues with the transcript instead of dropping the call. A new session loses provider audio context and unsent speech. [Gemini connection limits](https://aistudio.google.com/docs/live-api/session-management) can require reconnecting during longer sessions.

English is the validated design target for the question bank. Multilingual delivery needs separate review of transcript accuracy, interview control phrases, translations and grading. Do not infer competence from accent, pitch or perceived emotion.

## Product priorities

1. **Measure conversation quality.** Instrument speech end, tool arrival, engine commit, first audible response, interruption to silence, disconnects and spend per completed session. Keep telemetry free of answer text. Proposed pilot targets are p95 interruption to silence under 300 ms, p95 first acknowledgement under 1.5 seconds, and no duplicated scored turns in retry tests. Track actual next-question delay separately so acknowledgements cannot hide slow reasoning.
2. **Make improvement verifiable.** Start with junior engineering interviews. Show the exact quote, rubric criterion and missing detail. Let the candidate correct a transcription error with a visible revision, retry one question and then attempt a new question testing the same skill. Compare blind human and model ratings across both attempts. Publish the evaluation set and grader version. Track improvement on the unseen question.
3. **Graduate to a hosted pilot.** Replace the loopback owner with authenticated accounts, per-session serialization, revocable credentials, spend caps and durable idempotent grading jobs. Move tool execution and transcript verification to a trusted provider control channel or managed relay. Add retention controls and deletion auditing. Use API credentials for hosted workloads. Keep the signed-in Claude CLI confined to private development.
