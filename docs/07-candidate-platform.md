# Candidate interview platform

Milestone 0 · 2026-12-15 · Audit baseline `9ed457d` · [Work and verification log](../todo.md)

The first release helps an individual practise, inspect the basis for feedback and decide what to work on next. Keep the English junior software engineering bank as the first supported configuration. Show other roles or levels only once their content passes review. Defer recruiter dashboards, organization accounts, hiring workflows and cross-candidate ranking.

## Audit and gap analysis

The baseline is a Python package with a working text harness and a developer voice path. The repository also contains older business plans and product proposals. The [gate definitions](../IMPLEMENTATION_PLAN.md#4-phases-and-gates) still apply. The delivery sequence in the [tracker](../todo.md) takes precedence over the prior API-first queue. Business experiments stay separate from software readiness.

| Area | Retain | Change and reason | Task |
|---|---|---|---|
| Intake | [Loaders](../src/mockinterview/resume/loaders.py) for TXT, DOCX and PDF with size limits, hidden text filters and instruction stripping. [Profile](../src/mockinterview/resume/profile.py) checks skills and bullets. | Dates, stacks, education and seniority reasons lack equivalent grounding. Verify every claim before use, collect optional JD and goals, and isolate document parsing. | 1.5, 2.1 |
| Planning | [Bank](../src/mockinterview/bank/junior_swe.yaml), loader, seeded shuffle and guarded resume personalization with fallback. | Ten questions, two types, default three technical and two behavioral. Counts can silently shrink with insufficient inventory. Validate available content, category coverage, level, time and difficulty before starting. | 2.2 |
| Conversation | [Engine](../src/mockinterview/interview/engine.py) owns state, policy, clock, neutral acknowledgements and limits. [Interviewer](../src/mockinterview/interview/interviewer.py) proposes a move, wording and a short verified memory. | Current warm-up, question loop and closing need a versioned phase plan, replay and explicit answer boundaries. Enforce allowed targets and types for every proposal. | 1.1, 2.3 |
| Live voice | [LiveKit adapter](../src/mockinterview/live/agent.py), VAD, early flush and isolated worker. | At baseline the bridge strips previous text across turns. A delayed advance can schedule a grade before the answer is extended. Add utterance identity, then reconnect support and speech contracts. | 1.1–1.2, 3 |
| Providers | [LLM protocol and meter](../src/mockinterview/llm/base.py), per-purpose timings and costs. | Claude CLI is developer-only. Launch errors escape retries, temporary directories accumulate and raw provider errors can reach records. Handle unknown envelopes, cancellation, usage and deadlines. | 1.3, 3.1 |
| Assessment | [Evaluator](../src/mockinterview/evaluate/evaluator.py) verifies candidate quotes, limits scores by verified signal count and retries. | Unknown signal IDs fall back to list position. A nonempty string such as `"false"` is truthy. Zero verified hits still permit level 2. Require typed, anchored judgments and review history. | 4 |
| Completion | JSON-safe state, pending grade indices and [deterministic scorecard](../src/mockinterview/report/scorecard.py). | CLI and voice build the report before writing. A rendering exception can lose the session. Timestamp names collide, snapshots are in memory and restored jobs can run again. | 1.4, 3.2, 5 |
| Privacy | [Redaction](../src/mockinterview/privacy.py), untrusted input delimiters, crisis handling, ignored candidate files. | First-line name patterns are incomplete. Speech recognition sees audio before text redaction. Add consent, retention, controlled access and deletion across derived data. | 1.5, 6.1 |
| Distribution | [Package metadata](../pyproject.toml), optional live extras, fake-backed tests. | Bank lookup walks up to the checkout. Package resources and writable session paths must be independent. Missing lock, public setup, license and maintainer guides. | 1.6, 6.2 |

## Evidence and limits

- The baseline suite passed 423 tests with one cache warning. It covers engine restoration, parsing, grading, guardrails, labels and LiveKit in text mode. In a separate fake-provider reproduction the second consecutive `skip` emitted nothing. A delayed advance saved a sentence about chaining that the grader never received.
- [Evaluator 0.3](../evals/results/baseline_sonnet55_evaluator03_draftlabels.json) recorded 34 items over three runs, zero recorded errors and 88.2% exact agreement with **draft** labels, down from 91.2% in [0.2](../evals/results/baseline_sonnet55_evaluator02_draftlabels.json). Both [resume runs](../evals/results/resume_eval_baseline_draftgold_run2.json) covered 13 synthetic resumes including three injection fixtures and recorded zero fabricated output bullets. These are regression observations. Human agreement and real-world robustness remain unknown.
- Saved simulations [without](../evals/results/sim_final_noresume.json) and [with](../evals/results/sim_final_resume.json) a resume report median turn waits of 6.14 and 8.12 seconds and list-equivalent model costs of $0.218 and $0.301. Both exceed the text targets. Scripted answers cannot measure conversational relevance. The earlier developer voice smoke measured first audio including acknowledgements. Measure time to a meaningful question separately.
- Keep historical results immutable. Version changes to prompts, models or rubrics and save a new comparison. Use blind human scoring via [label tools](../evals/label_tools.py) before making quality claims. The previous audit's packaging and persistence findings are from code inspection pending dedicated fault tests.

## Target architecture and ownership

Extend the Python package as one modular application. Keep the CLI and LiveKit as adapters. A local store and a retryable worker in the same deployment can support the first users. A separate queue or service is unnecessary until throughput or isolation requires it.

```text
Candidate setup -> consent -> sanitized profile -> validated plan
                                                       |
CLI / browser / audio -> ordered candidate turns -> engine -> Say / Wait
                                                      |  ↔ guarded turn proposals
                                                      |  -> sealed answers -> grader
                                                      v
                                          durable completed interview
                                                      |
                                     validated grades + review revisions
                                                      |
                                          report job -> exports
                                                      |
                                            candidate history
```

1. **Engine and interviewer.** The engine owns transitions, time, budgets, safety exits and question identity. The AI proposes conversational moves and questions. Accept a probe only within the plan, with one clear ask, no leaked solution, adequate time and a valid target. Give corrections and stop requests explicit handling. Use a safe fallback when validation or provider calls fail.
2. **Evidence.** Keep the bank's anchored 1–4 scale for comparability. A judgment references question, answer revision, rubric version, signal, verified candidate span, rationale and confidence. Separate observed errors from missing evidence. Negative judgments need the attempted answer and the unmet criterion. A missing or unverifiable answer stays unscored. Never credit interviewer words or resume claims.
3. **Completion and reporting.** Persist a completed interview even when grades are pending or rendering fails. Generate and validate reports from the saved revision. Retry without asking for answers again.
4. **Provider independence.** Resolve adapters at the application boundary. Extend LLM contracts with typed results, usage, deadline, cancellation and sanitized errors. STT emits identified partial/final transcripts, TTS accepts interruptible text and yields audio. Keep LiveKit transport and vendor settings outside the engine. Run the same contract fixtures against each adapter.
5. **Fairness and transparency.** Disclose AI practice and data use before connection. Assess demonstrated reasoning, never accent, speed, identity or inferred emotion. Confirm suspect technical transcripts and let candidates request correction. Show evidence, coverage, uncertainty and revision history. No hiring probability or employer recommendation.

## Plan and adaptation

Use one ordered plan containing the selected phases. Each phase declares its objective, competencies, category, rubric IDs, initial difficulty, minimum and maximum questions, weight and time allowance. The following is an illustrative junior SWE configuration for review. The current five-question default cannot adequately sample all six scored phases.

| Phase | Question and objective | Evidence for assessment | Example weight | Exit |
|---|---|---|---:|---|
| Introduction | Background, journey and goals | Context only | 0% | Reply or pass |
| Technical | Explain a project mechanism | Correct concepts and limits | 25% | Two items |
| Problem solving | Decompose an unfamiliar task | Assumptions, steps and tests | 20% | One item |
| Communication | Explain a trade-off to a teammate | Structure, relevance and audience fit | 10% | One item |
| Practical | Diagnose a failing service | Observations, decisions and verification | 20% | One item |
| Behavioral | Discuss disagreement or failure | Specific action, ownership and learning | 15% | One item |
| Critical thinking | Revisit a changed constraint | Revised assumptions and alternatives | 10% | One item |
| Closing | Candidate questions and next steps | Ungraded | 0% | Reply or exit |

Choose enabled phases and weights before the interview from reviewed role and level presets. For shorter durations offer fewer phases and disclose omissions. Reserve closing time. End probing at the phase limit or overall deadline. Offer depth on well-supported answers, clarification for missing detail and a foundational variant when the candidate struggles. Ask about contradictions only with the relevant earlier quote. Save the reason and difficulty of each move. Never change scoring weights based on performance.

Compute competency means from verified items, then phase means from their configured competency weights. Compute the overall practice level from weighted phase means in code. Display observed versus planned coverage, suppress the overall level when a required competency lacks evidence and leave optional missing values unscored. Show a worked breakdown and keep human corrections as attributed revisions. Compare trends only within compatible role, difficulty and rubric cohorts.

## Durable lifecycle and data boundaries

- Give each session a random ID. Serialize input per session. Apply a turn ID once, accept only newer revisions while open and seal the answer before grading. Record the plan, clock budget, versioned state and last accepted sequence at each checkpoint. Reconnect from the last acknowledged event. Reject stale writers.
- For local files, write a private temporary file in the destination directory, flush and atomically replace. Keep completion separate from derived reports. For hosted use, commit completion and pending work in one transaction. A restart scans unfinished work. Deduplicate grades by session, question, answer revision and rubric/evaluator versions. A provider retry can incur cost even if only one result is accepted.
- Track job states independently as pending, running, ready or failed, with bounded retries. A correction supersedes affected grades and reports. Validate evidence references and recompute totals before publishing any export. Preserve the crisis flow's suppression of automatic feedback. Test crashes before and after each write.
- Keep uploaded documents transient by default. Send only required redacted snippets to models. Explain separately which speech providers receive audio and text. Keep raw errors, secrets, prompts and candidate text out of operational logs. Authorize every read and export against the session owner. Apply retention and deletion to snapshots, reports, indexes and outstanding jobs.

## Release sequence

First close the two voice correctness gaps, then protect provider failures, completion and privacy. Verify a wheel outside the checkout. Extend planning and voice behind the existing engine, then introduce reviewed competency scoring and recoverable coaching reports. Gate public use on consent, isolation, recovery drills, installation tests and the existing human, latency and cost thresholds. The [task list](../todo.md) records dependencies and verification for each step. No license, vendor budget or production deployment is assumed.
