# Local release check · 2026-12-15

**Decision — keep this build in local development.** The new workflow runs end to end with controlled providers. There is no evidence yet for a public production release.

## Verified here

- 505 tests passed in an isolated Python 3.12 environment using uv.lock with dev and live extras. Both core and live wheels installed outside the checkout. The packaged browser assets and both bank files loaded.
- Headless Chrome completed one full six-phase interview at each of 375 and 1280 pixels with fake models. It exercised a reload, unavailable and denied dictation, silence, transcript editing, failed submission with retry, report display, PDF generation, JSON download and deletion. Microphone events were simulated.
- The local HTTP tests exercised different browser cookies, same-origin requirements, rate limits, invalid session IDs, checkpoint deletion and 24 concurrent duplicate submissions without a second committed turn. The data owner is the local OS account. This does not validate remote account isolation.
- The safety suite exercised 33 fixed messages over three seeds with no credited answers or model calls. Its assertions check expected routing and direct signal leakage. This does not establish the safety of arbitrary model output.

## Model runs

Development CLI with claude-sonnet-5-5. All reference answers and labels are synthetic drafts. All figures below describe a grading component. The final phased report separately checks evidence, coverage and rubric references.

| Run | Observations |
|---|---|
| [Expanded bank](../evals/results/phases_evaluator04_draft_20261215.json) | 94 valid responses, 83 exact matches to drafts and 11 one-level disagreements. Mean call duration 5.21 seconds. 43 responses had no verified positive signal. A phase report withholds those grades and still displays practice criteria. |
| [Original 34 items, three runs](../evals/results/baseline_evaluator04_draft_20261215.json) | 99 valid responses out of 102. Two invalid JSON responses for a26 and one empty result for x04. All 32 items with three initial results were internally consistent. Median scores over available responses matched 31 of 34 drafts. Do not treat partial repeats as completed trials. |
| [First retry](../evals/results/retry_evaluator04_draft_20261215.json) and [final retry](../evals/results/final_retry_evaluator04_draft_20261215.json) | Two missing grades recovered on the first retry, the last on the next. After recovery all 34 had three identical scores. Original failures remain in the initial artifact. |

An initial sandboxed smoke call timed out. A [networked smoke](../evals/results/m2_smoke_evaluator04_20261215.json) succeeded. Requested CLI caps in USD were 0.12, 0.12, 2.35, 2.04, 0.27 and 0.08, totaling 4.98 against the approved 5.00. Completed results recorded 1.93250625 in list-equivalent cost. Failures and timeout charges are unknown. This is not an invoice. Do not start more paid runs against this allocation.

## Remaining gates

1. Review draft content and labels independently. Check personalized question fit against at least 20 human-labeled pairs. Review the synthetic resume references and try real exports with consent.
2. Configure the production model via the process environment and authorize a fresh benchmark budget. Verify model availability, cost and timeouts, then measure complete sessions including setup and speech. CLI grading timings cannot establish the API or voice gates.
3. Exercise real audio and interruptions. Measure acknowledgement and substantive speech separately. Browser speech requires manual confirmation. The continuous LiveKit worker still has a separate setup path. Late transcript corrections and interrupted generated follow-ups need real audio checks.
4. Collect at least 30 consented answers with two reviewers, review at least 20 transcripts and run live sessions with at least five consenting juniors. Apply the [existing release thresholds](../IMPLEMENTATION_PLAN.md#4-phases-and-gates). A passing synthetic run does not substitute for this work.
5. Run the committed CI configuration on the hosting platform. Before hosting, isolate document parsing, add authenticated tenant boundaries, establish operational monitoring, exercise backups and incident response and get explicit publication approval.

## Rollback

Stop the local process. Preserve only authorized private data and keep it separate from source. Install the last trusted wheel in a separate environment and point MOCKINTERVIEW_HOME to a different private directory. Check a synthetic interview before reopening access. Keep newer JSON and checkpoints with their matching application version until migration is verified. Never replay submitted answers against paid providers as part of rollback.
