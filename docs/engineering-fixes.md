# Interview engine verification

These results cover the [original review](engineering-review.md). They use synthetic answers, scripted model outputs and a virtual interview clock. Only the blocking experiment measures real elapsed time. Compare the [baseline](../evals/results/interview_review.json), [first fixes](../evals/results/interview_after.json) and [latest run](../evals/results/interview_retest.json).

## Reliability and responsiveness

| Review finding | Change | What the tests demonstrated |
| --- | --- | --- |
| An irrelevant SQL answer received 4/4 | Validate ordered excerpts against candidate text. Ask a second, blinded model call to check multi-criterion grades and proposed top scores. Reject overlapping excerpts and excerpts containing only generic intent. | The SQL answer earned no credit even when a faulty verifier returned overlapping excerpts or split generic intent into disjoint excerpts. A concise answer with three independent facts still scored 4/4. |
| Follow-ups invented work history | Screen text and voice drafts for unsupported actions, names, numbers, private details and unsafe wording. Fall back to a neutral question. | Rejected invented employers, team size and metrics, plus launch and scaling claims about a portal the candidate only designed. Valid past actions and hypothetical questions still passed. |
| A slow grade delayed another browser session | Use a per-session lock, checkpoint before submitting web grades and collect remaining grades on report generation. Run optional CV tailoring in the background. | With a 500 ms artificial delay, a separate read took 32 ms in the recorded run, down from 578 ms. A separate test holds the grader behind an event until both requests return. |
| Difficulty depended on grading speed | Apply the provisional interviewer impression before scheduling the grade. A missing read holds the level. A declined question lowers it. | The same strong read and later 2/4 grade produced stretch in both modes. The read can still be wrong. |
| The introduction disappeared from prompts | Retrieve bounded excerpts from the introduction, relevant answers and corrections. Keep them separate from the grading prompt. | At each tested duration the introduction appeared in all generated turn prompts. The correction appeared after restoring a JSON checkpoint. |

The same provider can make a correlated error on both grading passes. The verifier adds latency to report completion and billable calls. It checks selected grades, so one low-scoring signal can still be irrelevant. Attribution rules are conservative and can reject an appropriate follow-up. They cannot establish the truth of a candidate's claims.

Browser grading and optional planning each have two worker threads per process. The local app still waits for initial CV extraction. A web turn has a six-second provider timeout and one attempt for generated scored follow-ups. This is not a measured end-to-end latency guarantee. An interrupted process can rerun unfinished grading jobs. Do not run multiple writers against the same checkpoint folder.

## Timing

Each exchange in the table takes 60 simulated seconds. The provider requests a probe after every answer. The opening takes 100 seconds and the candidate declines questions in 10 seconds. All six scored phases were reached in every row.

| Budget | Main questions | Follow-ups | Elapsed |
| --- | ---: | ---: | ---: |
| 10 min | 6 | 0 | 7m 50s |
| 15 min | 6 | 6 | 13m 50s |
| 20 min | 7 | 9 | 17m 50s |
| 30 min | 9 | 10 | 20m 50s |
| 45 min | 19 | 19 | 39m 50s |
| 60 min | 19 | 31 | 51m 50s |

The [additional retest](../evals/retest_interviews.py) runs ten role profiles at six durations and two answer patterns. All 120 sessions finished within budget, reached all six phases and restored a checkpoint after four scored exchanges. No main question or follow-up repeated verbatim within its category in a session. At 60 minutes, the steady pattern took 51m 50s and the mixed pattern took 53m 05s. In a separate short-answer test that always requested the next question, a 60-minute session lasted only 20m 35s.

The scheduler estimates exchange time from recent answers, preserves time for later phases and reserves up to a minute for candidate questions. A phase can add distinct cases within its budget. Those cases divide its original weight. Repeated prompts are suppressed. The interview can end early when distinct cases or useful probes run out.

At 210 seconds per exchange, 10, 15 and 20 minute runs reached two, three and four scored phases respectively. The 20-minute stress run at 300 seconds per exchange reached three phases and switched to closing with 200 seconds left. Missing evidence prevents an overall score. An answer in progress can overrun the budget.

## Roles and question rotation

The web and text CLI support ten combinations. Software engineer has intern, junior, mid, senior and lead levels. Backend engineer, frontend engineer and data analyst have junior profiles. Data scientist has a senior profile and product manager has a mid-level profile. Each scripted run started with the selected role, asked six different main questions, reached candidate questions and produced a report. The standalone LiveKit worker retains its junior software engineer default.

The dashboard and CLI use the explicit selection. A job description influences topics within the selected profile. The new case rubrics are drafts. The original benchmark bank remains separate. Have domain reviewers label positive, partial and misleading answers before relying on these scores.

Each rotation cohort used 24 junior software engineering interviews with the same PostgreSQL introduction. With saved history, first technical questions stayed at the requested difficulty in every run.

| Difficulty | Unique first technical questions | First repeat | Consecutive repeats |
| --- | ---: | ---: | ---: |
| Foundation | 24 | None observed | 0 |
| Standard | 24 | None observed | 0 |
| Stretch | 24 | None observed | 0 |

Without history the same introduction yielded 11 distinct opening questions across 24 starts, up from four. A repeat is still possible without saved history. Selection randomizes tied topics before choosing a case, to avoid disproportionately favoring topics with more variants. Six vetted clarification prompts rotated with history. The engine favors level and freshness over exact topic fit, so an SQL goal can still lead to other technical topics. Browser history follows the local owner cookie and role. Shared browser profiles share rotation. Separate tabs reserve initial plans, though adaptive selection can still converge on a question later.

## Reproduce

Run from the checkout with the project environment activated.

~~~sh
python -m pytest -q -p no:cacheprovider
python evals/review_interviews.py
python evals/retest_interviews.py
npm --prefix frontend run build
uv run --no-project --with playwright python tests/check_browser.py
~~~

The browser test uses simulated provider events and fake audio. A live pilot still needs measured speech latency, interruption rates, technical diversity and human agreement on rubric decisions. The memory simulation now includes a correction and a reload, so its prompt counts are not directly comparable with the original run.
