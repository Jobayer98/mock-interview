# Interview lifecycle

The web, live voice and command-line interviews share one Python engine. The interviewer asks one question at a time and keeps the assessment private. Setup explains the AI service and data use. The conversation stays professional and answers direct questions about identity and hiring honestly.

## How the opening works

| Moment | What the interviewer does |
| --- | --- |
| Welcome | Introduces the interviewer and selected topics, then asks how the candidate is doing. |
| Rapport | Responds to nerves or a first interview. A volunteered introduction can take the conversation straight to background. |
| Introduction | Lets the candidate describe their experience. Requests for time or clarification stay on the current question within the retry limit. |
| Background | Prefers a matching CV label. Otherwise it uses the planned CV question or draws on the introduction and learning history. |
| Follow-up | Checks for missing ownership, evidence for a numerical result, a challenge or reflection. A brief reply can finish the topic. |
| Goals | Asks about future work when there is time and the candidate has not already explained it. |
| Assessment | Chooses an eligible question using the selected competencies, difficulty and recent replies. A short transition connects relevant background to the first technical or practical question. |
| Close | Invites candidate questions, draws role facts from the job description and explains the interview summary. |

For example, a candidate who says “We improved checkout speed by 40%” can expect “Which part of that work were you personally responsible for?” If they explain both their contribution and how they timed requests, the interviewer can move to a challenge without asking how they measured the change again.

## Where to change behavior

- `interview/planning.py` prepares the fallback question and up to 16 screened resume labels for matching. A flagged resume supplies no labels.
- `interview/background.py` holds the English cues, questions, topic transitions and limits. It records the topics asked and the cues observed separately. These cues are approximate and can miss paraphrases, negation and implicit contributions.
- `interview/engine.py` owns timing, retries, memory, resumption and the handoff to assessment. Plans from `build_plan` use the full opening by default. Explicit `explore=False` keeps the short introduction for integrations that need it. `warmup=False` starts with the scored portion.
- `interview/interviewer.py` validates proposed background questions for text and voice. The next question must have an anchor in the latest answer. If the model is unavailable or the proposal fails validation, the engine can ask a fixed question. The live voice path requires no extra turn model call.
- `interview/adaptive.py` selects scored topics. `interview/calibration.py` adjusts difficulty from scored exchanges. Greeting, background and career answers never become graded responses.

The opening allows up to three probes on a background example. Before starting another background turn the engine checks a 25% share of total time, 45 seconds per selected scored phase and one minute for closing when enabled. These are scheduling limits. An answer in progress is never cut off by that check. A candidate can explicitly request an immediate transition.

## Verify and improve

Run `python -m pytest -q tests/test_background.py tests/test_lifecycle.py tests/test_web.py` in the project environment. These tests use local scripted responses. They cover the conversation and transport logic. Listen to real voice sessions separately to judge pacing and interruptions.

For product review, use consented transcripts or scripted examples. Compare runs with identical plans and different answers.

1. Check how often a scored question appears before a background opportunity. Separate explicit skips, exhausted budgets and early exits from unexpected jumps.
2. Review the first follow-up for a connection to the candidate's own example. Count repeated questions about facts already supplied, including after reconnects.
3. Check topic coverage and remaining time for candidate questions alongside follow-up depth. Increasing the number of probes alone can crowd out later topics.
4. Test the same answer in text and by voice. Check pauses, self-corrections and transcript accuracy before adjusting difficulty or scoring.
