# Interview engine review

This is the baseline review before the fixes. See the [implementation and verification report](engineering-fixes.md) for current results.

The product is suitable for a supervised junior software engineering pilot. The highest risk is confident feedback with weak evidence. Keep scores advisory until the evidence checks and calibration behavior are reliable.

## Findings in priority order

### 1. High • Scoring checks the words but misses their meaning

[Evaluator](../src/mockinterview/evaluate/evaluator.py#L154) and [scorecard](../src/mockinterview/report/scorecard.py#L43)

I supplied a faulty grade for a SQL joins question. The only answer was “I would look at a small example first.” The grader reused that quote for three distinct criteria. All three earned credit and the final report showed **4/4**. This reproduces a validation failure. It does not estimate a provider's error rate.

Require a claim and supporting span for each signal. Flag unrelated or repeated evidence supporting multiple distinct criteria. Permit a single sentence to support multiple criteria when it actually explains each. Verify ambiguous high scores separately after the interview and withhold an unsupported score. This costs more than substring matching, so validate uncertain cases first. Add this exact fixture to the release tests.

### 2. High • A follow-up can invent work history

[Scored drafts](../src/mockinterview/interview/interviewer.py#L117) and [background drafts](../src/mockinterview/interview/interviewer.py#L208)

The same SQL answer led to “Why did you choose Kubernetes for your deployment at Acme?” when a scripted model proposed it. Neither the technology nor the company appeared in the candidate's answer. The special quote check applies only to red-flag questions. A background draft also turned “I designed a portal” into “Why did you deploy the portal to production?” A shared noun passed the check even though the action was invented.

Use the same grounding contract for text and voice. A factual callback should identify the source turn or CV passage. Check the attributed action, owner, employer, tool and numbers. When uncertain, ask a neutral question such as “How far did the portal get beyond design?” Allow new facts in clearly hypothetical scenarios. Applying exact-word filters everywhere would suppress useful scenarios.

### 3. High • A slow grade stalls the web app

[Web dispatch](../src/mockinterview/web/server.py#L40), [checkpoint restoration](../src/mockinterview/interview/recovery.py#L152) and [grade scheduling](../src/mockinterview/interview/engine.py#L783)

The app-wide lock spans dispatch, including slow provider calls. In text mode the checkpoint restores the engine with inline grading and collects all speech before sending the HTTP response. A deliberately delayed 500 ms grade blocked a different session's current-turn request for **578 ms** in one local run. This demonstrates blocking, not typical provider latency. The same lock covers resume analysis and voice negotiation. Starting with a CV can require extraction, matching and three sequential question-generation and fit-check pairs before the greeting.

Keep per-session ordering and duplicate-request protection. Commit answer revisions and pending grade jobs atomically, then let a bounded worker process grades. Discard stale results by revision. Use one response deadline across retries and a safe fallback. A local app can use its existing checkpoint mechanism and a small worker pool. Distributed infrastructure would add operational cost prematurely.

Measure speech end to first useful question, plus start to greeting, grade duration, queue time and fallback rate. The [browser](../frontend/src/voice.js#L12) also deliberately waits for silence, typically 2.2 seconds or 4.5 seconds for trailing speech. Tune this against interruption rates. Reducing all pauses will cut off some candidates.

### 4. High • Difficulty depends on the adapter

[Question close](../src/mockinterview/interview/engine.py#L669) and [calibration](../src/mockinterview/interview/calibration.py#L31)

I supplied identical answers, a strong provisional impression and an eventual 2/4 grade. Inline grading chose foundation next. Background grading chose stretch. Both stored 2/4. Calibration runs immediately after scheduling and the asynchronous result does not revise that choice.

Use one explicit rule across adapters. A fast option is to use the provisional read consistently for the immediate transition, reconcile verified grades at the next boundary, and limit jumps across unrelated skills. Waiting for every grade improves consistency but makes conversation slower. Include tests with delayed, missing and contradictory grades.

### 5. High • Duration does not determine question count

[Preferences and plan](../src/mockinterview/interview/planning.py#L151), [time checks](../src/mockinterview/interview/engine.py#L519) and [probe limits](../src/mockinterview/interview/policy.py#L98)

Each selected phase gets one main question and at most two probes. The six phases carry score weights of 25%, 20%, 10%, 20%, 15% and 10% respectively. Time is divided evenly among remaining phases. Separate weighting can be sensible, but a single technical question supplies one quarter of a full assessment. The deep dive is optional and distributed across phases.

| Requested minutes | Six phases, brief | Six phases, probes | Six phases, long | Technical and practical, probes |
| --- | ---: | ---: | ---: | ---: |
| 10 | Rejected | Rejected | Rejected | 7m 50s |
| 15 | Rejected | Rejected | Rejected | 7m 50s |
| 20 | 6m 20s | 17m 50s | 22m 50s | 7m 50s |
| 30 | 6m 20s | 19m 50s | 29m 50s | 7m 50s |
| 45 | 6m 20s | 19m 50s | 43m 50s | 7m 50s |
| 60 | 6m 20s | 19m 50s | 57m 50s | 7m 50s |

These are virtual elapsed times. The opening took 100 seconds and a candidate declining questions took 10 seconds. Each scored exchange took 45 seconds with advance, 60 seconds with probes requested, or 210 seconds with probes requested. The engine could decline probes. The clock models entire exchanges and does not measure real speaking or network speed.

At 20 minutes with probes, the first five phases each received three minutes and adaptability received one. With 210-second exchanges, Q&A opened 160 seconds late and the end reason was empty. The last item exits before the timeout check. In a separate 300-second stress run, only four phases opened. Behavioral and adaptability were missed. The one-minute closing reserve affects the allocated share but cannot stop another main question starting near the deadline.

Decide whether duration means a maximum or a target. For a maximum, label it “up to” and allow early completion. For a target, offer short presets with two to four selected competencies, then add distinct optional questions when time permits. Estimate the next turn from recent durations before opening it. Reserve Q&A and record skipped coverage. Preserve phase weights when multiple items assess one competency.

### 6. Medium • Technical repetition trades away level fit

[Selection](../src/mockinterview/interview/planning.py#L156), [runtime choice](../src/mockinterview/interview/adaptive.py#L24), [history](../src/mockinterview/report/history.py#L13) and [voice fallbacks](../src/mockinterview/interview/voice_plan.py#L69)

Five cohorts of 24 interviews used the same PostgreSQL introduction, different seeds, no CV rewriting and a requested clarification without a proposed question. The figures below measure main questions in the technical phase only.

| Requested difficulty | History used | Unique IDs | First repeat | Actual foundation / standard / stretch |
| --- | --- | ---: | ---: | --- |
| Foundation | Yes | 10 | 11 | 16 / 7 / 1 |
| Standard | Yes | 10 | 11 | 2 / 21 / 1 |
| Stretch | Yes | 10 | 11 | 2 / 14 / 8 |
| Standard with SQL goal | Yes | 10 | 11 | 2 / 21 / 1 |
| Standard | No | 1 | 2 | 0 / 24 / 0 |

With history, no adjacent main IDs repeated. An unseen ID outranked requested difficulty. There are only two foundation, seven standard and one stretch technical items. Once those ten were exhausted, SQL appeared every other session in the standard cohort. Without history all 24 selected SQL joins. The forced clarification fallback repeated “Why did you choose that approach?” in all 24 interviews per cohort. This is a fallback-path test. Live generated wording can vary.

Track competency family, scenario and follow-up intent per candidate and role. Filter by level first, rotate within a recent window, then relax the oldest exclusion. Expand the reviewed bank, especially stretch and foundation. The current local history scans completed files in the shared folder. It is not scoped to a candidate, and ongoing sessions have no reserved question IDs.

### 7. Medium • Earlier context can disappear within two scored turns

[Memory](../src/mockinterview/interview/engine.py#L467), [prompt assembly](../src/mockinterview/interview/engine.py#L636) and [topic matching](../src/mockinterview/interview/adaptive.py#L50)

A synthetic employer name survived in the transcript at every duration. It appeared in the first scored turn prompt and disappeared from the second whenever one was generated. The 15-minute case generated only one prompt because of the time cutoff. Four short memory entries, 40-word opening excerpts and six recent replies for topic selection explain the difference. Losing a detail from a prompt does not prove the model forgot every relevant fact.

Keep a small, source-linked record of current role, projects, contribution, goals and unresolved claims. Retrieve relevant facts per question, allow corrections and keep them separate from grading evidence. Test recall after ten turns, after reload and after corrections. Sending an entire transcript on every turn increases cost and unnecessary disclosure.

### 8. Product limitation • Only junior software engineering is available

[Role validation](../src/mockinterview/interview/planning.py#L28), [interface](../frontend/src/Candidate.tsx#L312) and [bank test](../tests/test_roles.py#L1)

Only junior software engineer started through the local application. Intern, mid, senior and lead software engineer, junior backend engineer, junior frontend engineer, junior data analyst, senior data scientist and mid product manager were rejected. This is intentional validation. The custom analyst test bypasses the product planner.

With the supported setting unchanged, four different job descriptions all produced the junior software engineer greeting. At seed 7, Django matched HTTP/REST. React and TypeScript and senior distributed systems design matched no bank topics. The analyst description matched SQL and data structures, then opened with data structures. The other five selected topics were identical across all four descriptions. Difficulty is not seniority.

Introduce a role and level registry with a bank, competency weights, scenario constraints and reviewed rubrics for each supported pair. Start with one additional profile and test it through the actual start route. Removing the validation alone would mislabel the assessment.

## Reproduction

Run `python evals/review_interviews.py` from the repository root in the project environment. The script prints JSON and uses temporary history folders. The [captured results](../evals/results/interview_review.json) include question sequences and per-stage time. The existing test suite passed 670 tests. These review cases are diagnostic experiments, not passing assertions that the behavior is correct. No paid provider, microphone or real applicant data was used.
