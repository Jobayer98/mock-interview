# Mock Interview AI delivery plan

Candidate preparation and self-assessment, English first. Start with junior software engineering. Recruiter tooling, organization accounts and hiring decisions are outside this release.

[ ] Not started · [~] In progress · [x] Completed after verification · [!] Blocked
P0 protects correctness or gates release. P1 delivers core functionality. P2 follows the core path. Dependencies refer to the IDs below. Existing gate thresholds and experiment records live in [the implementation plan](IMPLEMENTATION_PLAN.md).

## M0 · Repository audit and blueprint

- [x] 0.1 P0 · Inventory code, docs, tests, fixtures and saved reports. No dependencies. Check baseline and reproduce audit findings with fakes.
- [x] 0.2 P0 · After 0.1, publish [architecture, gap analysis and migration order](docs/07-candidate-platform.md). Verify links, dependencies, acceptance criteria and explicit release boundaries.

## M1 · Correctness and reliability

- [x] 1.1 P0 · After 0.2, finalize interrupted answers before grading. Verify a delayed advance, follow-up, last question and disconnect. Grader sees the saved text exactly once.
- [x] 1.2 P0 · With 1.1, scope transcript deduplication to a single utterance. Test repeated commands, identical answers, shared prefixes, cumulative input and safety controls.
- [x] 1.3 P0 · After 0.2, normalize provider failures and clean temporary directories. Fake missing executable, timeouts, nonzero exits and malformed envelopes. Confirm fallback, recorded failure and no raw output in errors.
- [x] 1.4 P0 · After 1.1–1.3, assign stable IDs and save completion atomically, before report generation. Test parallel saves, interrupted writes, failed rendering and idempotent report retry from disk.
- [x] 1.5 P0 · After 1.4, minimize data at intake, in logs, persisted errors and exports. Run synthetic PII and injection fixtures across all paths including voice. Check deletion and retention boundaries.
- [x] 1.6 P1 · After 0.2, ship bank resources, separate writable application data, lock dependencies and verify clean wheel installs outside the checkout with and without live extras.

## M2 · Candidate and interview intelligence

- [x] 2.1 P1 · After 1.5, extend the grounded profile with role, level, optional JD, goals, difficulty, duration and phase selection. Reject unsupported combinations and fall back safely on unverified claims.
- [!] 2.2 P1 · After 2.1, version the bank and phase plan. Validate objectives, competencies, weights, time limits and unique questions for each supported configuration. Expand and review bank content (P0-17/19/20).
- [x] 2.3 P1 · After 2.2, extend engine snapshots and adaptive decisions. Simulate strong, incomplete, contradictory and struggling answers. Replay must preserve limits and transitions (P0-18/21).

## M3 · Voice and recovery

- [!] 3.1 P0 · After 1.3 and 1.5, add production LLM and speech adapters, deadlines, cancellation and usage accounting (P1a-09). Run common contract tests and remeasure P0-14 within an approved budget.
- [!] 3.2 P0 · After 1.4, 2.3 and 3.1, build candidate setup, AI disclosure, consent and browser voice flow. Test microphone refusal, silence, corrections, barge-in, lost network, replay and reconnect without double processing.
- [!] 3.3 P1 · After 3.2, benchmark English technical vocabulary, substantive response latency, acknowledgement latency and session cost separately. Compare to V1 gates.

## M4 · Assessment

- [x] 4.1 P0 · After 2.2 and 1.4, enforce typed evidence, anchored competency scoring and deterministic aggregation. Reject malformed IDs, unsupported credit and stale revisions. Test sparse coverage and fairness with paired fixtures.
- [x] 4.2 P1 · After 4.1, add review and correction history. Rebuild affected scores reproducibly and retain the original assessment.
- [!] 4.3 P0 · After 3.2 and 4.2, run blind human validation (P0-11/12/30). Needs consenting candidates, two labelers and reviewed resume gold. Publish metrics with sample sizes against the existing gates.

## M5 · Reporting and analytics

- [x] 5.1 P1 · After 4.2, validate summary, phase and question evidence, confidence, drills, resources and timeline. Test HTML/JSON/PDF exports, partial results and safe recovery without re-interviewing.
- [x] 5.2 P2 · After 5.1, build separate candidate history and trends. Test comparison by difficulty, role, rubric and coverage, completion rates and removal of deleted data.

## M6 · Release

- [!] 6.1 P0 · After 3.2 and 5.1, verify isolation, authorization, retention, deletion, export, restore, rate limits, monitoring and incident handling. Exercise cross-account denial and recovery under load.
- [!] 6.2 P1 · After 1.6 and 3.1, publish local setup, README, sample config, environment, API, provider, test, contribution, conduct and security guides. MIT selected and included. Verify clean setup in CI.
- [!] 6.3 P0 · After 3.3, 4.3, 5.2, 6.1 and 6.2, run complete candidate journeys and document gate evidence, cost, known limitations and rollback. Public release requires owner approval.

## Session log

- [x] Browser developer mode · Verified --provider cli with no API key in tests. 29 focused tests passed and the local CLI page returned HTTP 200.

2026-12-15 · M0 complete. Inspected the tracked tree, saved results and test coverage. Baseline was 423 tests passing with one pytest cache permission warning. Reproduced consecutive skip loss and missing grading evidence locally. Checked blueprint paths and mapped the five decisions to the release plan. Architecture commit `4750d22`.

2026-12-15 · M1.1 and M1.2 complete. Before the fix the targeted suite had eight failures including the new message identity contract. Afterward 432 tests passed with ` .\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q -rs --tb=short` (cache disabled due to baseline permissions). Covered interrupted advance, final question, cancellation, concurrent disconnect, repeated words and LiveKit message identity with fake providers. No real microphone, network or paid model run. A follow-up already in generation can still reflect only the initial words. Revisit late transcript revisions and stale proposals in 3.2.

2026-12-15 · M1.3 complete. Added 23 fake subprocess tests covering isolation, cleanup, safe errors, invalid responses, metering, retry and interview fallback. Verified 455 tests passed using `.venv/Scripts/python -m pytest -p no:cacheprovider -q -rs --tb=short`. No paid model or real Claude process was used. Strict validation of individual grading signals remains in 4.1.

2026-12-15 · MIT chosen by owner. Paid benchmark limit US$50 total. No Anthropic API key available in the environment. M1.4–1.6 verified. 463 tests passed. Fresh wheel installs outside the repository passed with and without live extras. Completed sessions use local UUID files before retryable report generation. Retention runs on explicit request. Redaction is best effort and raw speech still reaches STT. Next is 2.1.

2026-12-15 · M2.1/2.3 implemented. 148 focused tests passed across planning, checkpoints and turn handling. M2.2 has 30 questions and six configurable scored phases. Its independent content review, new answer labels and P0-17 evaluation are pending. API benchmark needs credentials. At that checkpoint no paid calls had run.

2026-12-15 · M2–M6 local verification. See [release check](docs/release-check.md) for results, costs and rollback. Added 60 draft answers, bounded claim selection, a separate fit check, adversarial routing tests, typed scoring, phased feedback, reviewer revisions, offline replay, exports and compatible history. Local setup, consent, browser speech, error recovery, cookie isolation and cleanup implemented. Hosted CI configuration added but not run remotely. MIT included. No publication.

**Verified** · 505 tests passed in an isolated locked environment. Core and live wheel installs and two Chrome journeys passed. The developer CLI processed 94 synthetic answers and three runs over the original 34, with retries recorded separately. Aggregate request caps total US$4.98. No further paid calls against this approval.

**Exact next task · 2.2 independent content review.** Obtain human labels for the expanded bank and at least 20 personalized question pairs. Validate level, accuracy, fairness and evidence using those labels. M3 requires an API key supplied through the environment, a fresh budget and real audio. M4.3 requires consenting participants. M6 requires hosted CI, operational and release checks. These tasks remain open. No credentials should be pasted into the tracker.
- [x] Hide planned question counts, final-question cues and CLI previews. 192 focused tests passed. Local CLI-mode server reloaded and verified.
- [x] Interview room redesign. Time-based progress, interviewer and candidate captions with an on/off control (stays on whenever the question cannot be heard), no Skip button because the engine already skips on "skip" and "I don't know" phrasings (widened and tested), confirmation before ending and a leave-page warning, resume analysis kept for the tab with a visible resume card and a tailored-to chip. 535 tests passed and the Chrome journeys passed. Not verified: real microphone audio, real provider captions, a real resume through a paid model.
- [x] Live room restyled as an immersive dark stage: avatar ring with level meters, glass caption bubbles for the interviewer and the candidate, a large microphone control and a red End control, in every theme. The orb stands in for the avatar. No camera control or human photo. 535 tests and the Chrome journeys passed at 375, 768 and 1280 px.
- [x] Human-like, adaptive interview. Opening is now a greeting and introduction, then an ungraded background conversation (resume project or role when plain and grounded, otherwise a generic project question) with one follow-up built on their own words. Each phase's question is then pitched at a running level that steps one level at a time: down after a weak or declined answer, up after a strong one, using the grader's score when ready and the interviewer's private read otherwise. 568 tests and the Chrome journeys passed with fake models. Unmeasured: how it feels with real candidates, the accuracy of the model's read, and real-model cost and latency. The bank has only one stretch question per phase.
- [x] The live room no longer echoes what the candidate says. The report has a collapsible full conversation (every interviewer and candidate turn in order, contact details already removed, crisis turns left out), and reports saved earlier get it from their saved events. 568 tests and the Chrome journeys passed. Trade-off: a mis-heard word is only noticed in the report, not live.
- [x] Fixes from a real voice session. Speech that is not English (a German transcript of accented English) is no longer taken as an answer: the interviewer asks again, without using a follow-up or the grader. The provider is told English only (the old "match the candidate's language" line broke the English-only rule), and OpenAI transcription is pinned to English. The background answer always gets one follow-up (a grounded one when proposed, otherwise a safe one). The voice client reconnects by itself up to three times and continues with the transcript if the provider forgets the turn tool, instead of dropping the call. 581 tests and the Chrome journeys passed. Not verified: the root cause of the disconnects (reason text from the next session needed), and Gemini language pinning, which has no verified setting.
- [x] Opening goes one step at a time. Intro line, then only a greeting question; a neutral warm reply, then the introduction question; then the background question and one follow-up; then graded rounds. Each turn asks one thing. A long greeting reply that already introduces them skips the introduction question. 589 tests and the Chrome journeys (both native voice adapters, 375/768/1280 px) passed. Unmeasured with real candidates or real provider audio. Bank questions that ask two things at once (P0-19) are unchanged.
- [x] Eight-stage interview lifecycle: structure explained in the welcome, career goals in the background, an explicit clarify step, time shared across stages, candidate questions answered from their job description only, real next steps at the close, and no repeats from any earlier session. Browser, CLI phase mode and LiveKit share it. 623 tests and the Chrome journeys passed with fake models. Unmeasured: the new interviewer prompt on a real model (needs a new budget), real audio and real candidates.
- [x] Voice turns no longer end on a thinking pause, leftover words no longer answer the next question, and the room no longer moves when the question changes. 633 tests and the Chrome journeys passed with stubbed providers. Not verified: timings with a real microphone and provider.
- [x] Interviewer choice that sets name and voice together, a two-person room with real audio bars, an optional local candidate photo, and video-style subtitles. 640 tests and the Chrome journeys passed with stubbed providers. Not verified: real voices by ear and subtitle pace.
- [x] Silent candidates are reassured on screen and aloud, stalled voice calls recover, questions use plain English, and stages are no longer announced. 651 tests and the Chrome journeys passed with stubbed providers.
- [ ] Re-run the grading baseline with the reworded questions. Needs an approved model budget. Include the new wording in the M2.2 content review.
