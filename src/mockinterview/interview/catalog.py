"""Draft role profiles. Each case has an observable problem and two domain-specific checks."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    scope: str
    expectation: str
    cases: tuple
    weights: tuple = (25, 20, 10, 20, 15, 10)


SOFTWARE = (
    ("sql", "a report drops customers without orders", "Identifies missing matches", "Checks the result with a customer without orders"),
    ("sql:aggregation", "a sales total doubles after joining two tables", "Checks the grain of the join", "Reconciles totals on a small dataset"),
    ("sql:nulls", "a filter for unpaid orders misses rows with an unknown status", "Explains NULL comparisons", "Tests missing and explicit status values"),
    ("http_rest", "a checkout request creates duplicate payments", "Distinguishes retries from new purchases", "Checks the stored payment state"),
    ("testing", "a test passes alone but fails in the suite", "Investigates shared state", "Checks order independence"),
    ("git", "a merge restores an old bug", "Locates the conflicting changes", "Verifies the fix with a regression test"),
    ("concurrency", "two buyers reserve the last seat", "Identifies the race", "Makes reservation atomic"),
    ("authorization", "one user can edit another user's file", "Checks resource ownership", "Tests access with a different account"),
    ("database_indexes", "a product search slows as the catalog grows", "Inspects query cost", "Checks performance against realistic data"),
)
# Additional PostgreSQL cases rotate within the SQL competency.
SQL_CASES = (
    ("sql:top", "a list of the highest purchases changes order between page loads", "Identifies ties in the sort", "Checks a stable secondary key"),
    ("sql:dates", "a monthly query omits orders from the last evening", "Examines timestamp boundaries", "Tests the first instant of the next month"),
    ("sql:counts", "a customer count grows every time someone makes another purchase", "Distinguishes customers from purchases", "Verifies a repeated customer"),
    ("sql:groups", "a query meant to find stores with high total sales only finds large individual purchases", "Distinguishes group and row filters", "Tests a group of small purchases"),
    ("sql:latest", "a query returns several latest statuses for a single order", "Defines ordering within each order", "Handles simultaneous updates"),
    ("sql:transfer", "a failed transfer leaves the outgoing payment recorded on its own", "Groups dependent writes", "Verifies rollback on failure"),
    ("sql:edits", "two librarians editing the same row lose one of their changes", "Identifies a stale write", "Tests a conflict between editors"),
    ("sql:missing", "deleting an account leaves invoices that reference a missing customer", "Explains referential integrity", "Considers invoice retention"),
)
SYSTEMS = (
    ("distributed_systems", "a regional failure interrupts order processing", "Defines consistency requirements", "Plans recovery and reconciliation"),
    ("migration", "two teams need incompatible schema changes", "Sequences compatible releases", "Defines rollback criteria"),
    ("reliability", "a dependency outage triggers a retry storm", "Bounds retries", "Protects downstream capacity"),
    ("capacity", "a traffic spike overwhelms one partition", "Identifies the source of skew", "Validates redistribution under load"),
)
# Keep enough independent situations for a long session across three domain phases.
MORE_SYSTEMS = (
    ("messaging", "a consumer processes events out of order", "Defines event ordering guarantees", "Validates late event handling"),
    ("observability", "latency climbs while service dashboards stay green", "Connects the end-to-end path", "Checks percentiles against user reports"),
    ("isolation", "a single tenant consumes all shared workers", "Explains resource contention", "Evaluates fairness under peak load"),
    ("backfill", "a backfill interferes with customer writes", "Limits background load", "Makes progress resumable"),
    ("compatibility", "old clients fail after a shared service upgrade", "Identifies the changed contract", "Plans coexistence of client versions"),
    ("recovery", "a restore rehearsal loses the latest orders", "Defines a recovery point objective", "Tests reconciliation"),
    ("storage", "retention costs grow faster than revenue", "Separates hot and cold data", "Evaluates retrieval latency"),
    ("clock_skew", "events from different regions have conflicting timestamps", "Distinguishes causal and wall-clock order", "Tests delayed messages"),
)
SYSTEMS += MORE_SYSTEMS
SOFTWARE += (
    ("validation", "an upload accepts an empty file and crashes later", "Validates inputs early", "Tests boundary cases"),
    ("pagination", "a page of recent posts skips entries when new posts arrive", "Explains shifting page offsets", "Tests navigation during inserts"),
    ("memory", "memory use climbs after each import", "Checks retained references", "Measures memory after repeated imports"),
    ("timeouts", "a slow email service stalls registration", "Separates critical work from notifications", "Checks retry behavior"),
    ("configuration", "an app works locally but fails after deployment", "Compares runtime settings", "Reproduces the failing configuration"),
    ("encoding", "names with accents change after a file import", "Checks the character encoding", "Tests a round trip"),
)

EXTRA_CASES = {
    "backend engineer": (
        ("pagination", "a feed skips items while users scroll", "Explains unstable ordering", "Checks concurrent inserts"),
        ("validation", "an import silently accepts malformed rows", "Validates the request schema", "Reports invalid rows clearly"),
        ("queue", "two workers send the same confirmation", "Explains redelivery", "Checks duplicate processing"),
        ("limits", "one client consumes the whole request budget", "Identifies the limiting resource", "Defines a per-client policy"),
        ("timeouts", "a slow partner service blocks checkout", "Bounds waiting time", "Plans a safe failure response"),
        ("compatibility", "an older app cannot read a changed response", "Identifies the contract change", "Tests both versions"),
        ("transactions", "a payment succeeds but the order is missing", "Identifies the failure boundary", "Reconciles partial writes"),
        ("logging", "users report failed requests that cannot be traced", "Connects logs by request", "Avoids logging sensitive contents"),
    ),
    "frontend engineer": (
        ("forms", "a submitted form clears after a network error", "Preserves input state", "Checks recovery after failure"),
        ("layout", "translated labels overlap on small screens", "Identifies fixed layout assumptions", "Tests different viewport sizes"),
        ("images", "the page jumps while images load", "Reserves image space", "Checks layout stability"),
        ("navigation", "using Back loses the selected filters", "Separates URL and local state", "Verifies browser history"),
        ("offline", "a page shows no feedback after losing connectivity", "Shows a recoverable error", "Tests reconnection"),
        ("bundling", "a simple landing page downloads the entire editor", "Inspects bundle contents", "Measures deferred loading"),
        ("events", "reopening a dialog duplicates each action", "Tracks listener lifecycle", "Tests cleanup after closing"),
        ("state", "a cart count disagrees across components", "Locates conflicting state", "Checks dependent views after updates"),
    ),
    "data analyst": (
        ("cohorts", "retention rises as the mix of new customers changes", "Segments by signup period", "Compares equal observation windows"),
        ("currency", "regional revenue totals mix currencies", "Specifies conversion rates and dates", "Reconciles regional subtotals"),
        ("time_zones", "daily counts disagree around midnight", "Aligns reporting zones", "Checks events near the boundary"),
        ("outliers", "one unusual day drives most of a growth estimate", "Quantifies influence", "Checks sensitivity to exclusion"),
        ("sampling", "survey results come mostly from repeat buyers", "Identifies sampling bias", "Compares with the target population"),
        ("funnel", "more users finish checkout than begin it", "Checks event definitions", "Traces user sequences"),
        ("freshness", "a report shows a sudden drop before the daily load finishes", "Checks source freshness", "Flags incomplete periods"),
        ("segmentation", "overall conversion rises but falls in each region", "Checks segment weights", "Recomputes with a fixed mix"),
    ),
    "data scientist": (
        ("imbalance", "a classifier misses most rare events", "Evaluates class-specific metrics", "Quantifies threshold costs"),
        ("selection", "labels are available only for approved applications", "Identifies selection bias", "States limits on inference"),
        ("latency", "a better model exceeds the serving budget", "Measures tail latency", "Compares accuracy and cost"),
        ("forecasting", "a forecast fails during holidays", "Uses chronological validation", "Compares seasonal baselines"),
        ("feedback_loop", "recommendations reinforce yesterday's popular items", "Explains exposure bias", "Designs controlled exploration"),
        ("annotation", "reviewers often disagree on training labels", "Quantifies disagreement", "Tests adjudication quality"),
        ("causality", "a campaign appears effective only for existing buyers", "Identifies confounding", "Defines a credible comparison"),
        ("monitoring", "true outcomes arrive weeks after predictions", "Chooses early safeguards", "Reconciles with mature outcomes"),
    ),
    "product manager": (
        ("pricing", "a price change increases revenue but reduces upgrades", "Segments willingness to pay", "Checks long-term retention"),
        ("activation", "invited users sign up but never complete a first task", "Defines activation", "Tests a friction hypothesis"),
        ("support", "support volume grows after a redesign", "Classifies user problems", "Prioritizes recoverable friction"),
        ("partners", "a partner delay threatens an announced feature", "Identifies critical dependencies", "Defines a smaller viable release"),
        ("mobile", "mobile adoption trails desktop adoption", "Compares user contexts", "Validates unmet needs"),
        ("metrics", "a usage metric rises while satisfaction falls", "Challenges the proxy metric", "Defines a guardrail"),
        ("research", "interview feedback contradicts usage data", "Checks sample bias", "Plans triangulation"),
        ("sunset", "a costly legacy feature has a small loyal audience", "Quantifies migration costs", "Plans a transition"),
    ),
}
PROFILES = {
    ("software engineer", "intern"): Profile("With a mentor", "Explains a small test and when to seek help", SOFTWARE),
    ("software engineer", "junior"): Profile("On your team", "Checks a concrete example independently", SOFTWARE),
    ("software engineer", "mid"): Profile("As the service owner", "Owns rollout and monitoring", SOFTWARE + SYSTEMS),
    ("software engineer", "senior"): Profile("Across two production services", "Weighs failure modes and operational cost", SYSTEMS),
    ("software engineer", "lead"): Profile("Leading three engineering teams", "Defines decision ownership and cross-team rollout", SYSTEMS,
                                          (20, 15, 15, 15, 25, 10)),
    ("backend engineer", "junior"): Profile("On the API team", "Traces a request through storage and response", (
        ("http_rest", "clients retry a timed-out order", "Distinguishes a retry from new intent", "Prevents duplicate writes"),
        ("sql", "a list endpoint issues one query per result", "Identifies repeated database calls", "Verifies the new query count"),
        ("cache", "customers see outdated product prices", "Checks cache lifetime", "Verifies invalidation after a write"),
        ("authorization", "a private endpoint returns another user's account", "Checks the authenticated identity", "Tests access boundaries"))),
    ("frontend engineer", "junior"): Profile("In a web application", "Verifies behavior in a browser", (
        ("react", "a React search box shows results for an older query", "Identifies out-of-order responses", "Ignores stale results"),
        ("typescript", "an optional API field crashes a TypeScript view", "Handles missing data explicitly", "Tests absent and present values"),
        ("accessibility", "keyboard users cannot exit a dialog", "Explains focus handling", "Tests keyboard dismissal and focus return"),
        ("rendering", "a large list freezes during scrolling", "Measures rendering work", "Limits rendered rows"))),
    ("data analyst", "junior"): Profile("For a business report", "Checks totals against a trusted source", (
        ("sql", "joining orders and products doubles revenue", "Checks table grain", "Validates totals before and after the join"),
        ("dashboard", "a Power BI dashboard disagrees with finance", "Aligns filters and definitions", "Reconciles a sample period"),
        ("statistics", "a few large purchases distort average spend", "Examines the distribution", "Compares median and mean"),
        ("data_quality", "a weekly report has missing dates", "Distinguishes missing observations from zero", "Checks source completeness"))),
    ("data scientist", "senior"): Profile("Owning a production model", "Quantifies uncertainty and production impact", (
        ("drift", "prediction quality drops after a market shift", "Compares input and label distributions", "Defines monitoring and recovery"),
        ("leakage", "offline accuracy exceeds online accuracy", "Checks feature availability at inference", "Uses a time-aware validation split"),
        ("experiment", "a new ranker improves clicks but reduces retention", "Defines guardrail metrics", "Evaluates uncertainty and segment effects"),
        ("calibration", "high-confidence predictions fail for a new segment", "Tests subgroup calibration", "Validates recalibration independently"))),
    ("product manager", "mid"): Profile("As product owner", "Connects a prioritization decision to user outcomes", (
        ("retention", "trial signups rise but renewals fall", "Segments acquisition cohorts", "Defines a retention metric"),
        ("roadmap", "two large clients demand conflicting features", "Compares affected users and opportunity costs", "Defines decision criteria"),
        ("discovery", "customers abandon onboarding at the final step", "Combines usage data and interviews", "Proposes a falsifiable experiment"),
        ("launch", "a launch grows adoption but increases support costs", "Estimates incremental value", "Sets a rollout guardrail")),
        (15, 20, 15, 20, 20, 10)),
}

# Difficulty changes the task inside the job's responsibility boundary.
TASKS = {
    "technical": (("What could cause this?", "How would you fix it?", "How would you prevent a recurrence under tighter constraints?"),
                  "Explains a relevant mechanism", "What would confirm your explanation?"),
    "problem_solving": (("What would you check first?", "How would you isolate the cause?", "How would you distinguish competing explanations with limited data?"),
                        "Uses evidence to narrow down causes", "What would change your mind?"),
    "practical": (("What would you try first?", "How would you test your proposed change?", "How would you roll out a change with minimal disruption?"),
                  "Gives an actionable sequence", "What would make you stop?"),
    "communication": (("How would you explain this to a colleague?", "How would you brief a customer?", "How would you communicate uncertainty to leadership?"),
                      "Adjusts language to the audience", "What would you say first?"),
    "behavioral": (("Describe a time you needed help.", "Describe a disagreement about priorities.", "Describe a time you took responsibility for a setback."),
                   "Explains personal actions and their impact", "What would you do differently?"),
    "adaptability": (("Where would you look for guidance?", "How would you adapt if your first idea failed?", "What would you change if the deadline moved to today?"),
                     "Revises the approach in response to constraints", "What would you preserve?"),
}
KEYWORDS = {"http_rest": ["django", "api", "apis", "rest", "http"], "sql": ["postgresql", "mysql", "sql", "joins"],
            "distributed_systems": ["distributed", "systems"], "dashboard": ["power bi", "dashboards"],
            "react": ["react", "jsx"], "cache": ["redis", "caching"]}


SOCIAL_CASES = {
    "communication": (
        ("incident_update", "an incident disrupts work and the cause is still unknown", "Separates facts from hypotheses", "Sets a time for an update"),
        ("scope_change", "the team needs to drop a promised feature", "Explains the constraint clearly", "Offers a realistic alternative"),
        ("uncertain_results", "early results look promising but the sample is small", "Explains uncertainty plainly", "Proposes a next step"),
    ),
    "adaptability": (
        ("deadline", "a key dependency will arrive late", "Identifies the blocked work", "Reorders tasks with explicit priorities"),
        ("new_tool", "the team switches to an unfamiliar tool", "Finds a reliable learning resource", "Tests understanding with a small task"),
        ("new_requirements", "a requirement changes halfway through delivery", "Rechecks the original goal", "Updates the plan with stakeholders"),
    ),
    "behavioral": (
        ("ownership", "", "Describes a concrete situation", "Describes the result"),
        ("collaboration", "Describe a time you helped someone who was stuck.", "Identifies the other person's need", "Describes how they supported them"),
        ("feedback", "Tell me about feedback that changed your approach.", "Names the feedback", "Describes a specific change"),
    ),
}
PHASE_EXPECTATIONS = {
    "behavioral": "Reflects on the consequences for others",
    "communication": "Checks understanding with the audience",
    "adaptability": "Explains how to judge whether the revised plan works",
}
LEVEL_TASKS = {
    "intern": ("What would you check with your mentor?", "What small test would you try before asking for help?",
               "How would you narrow it down before pairing with a teammate?"),
    "mid": ("What would you inspect in the service?", "How would you fix this and monitor the change?",
            "How would you ship a fix while keeping the service available?"),
    "senior": ("Which failure mode would you investigate first?", "How would you weigh a quick mitigation against a durable fix?",
               "How would you compare two solutions under a fixed operating budget?"),
    "lead": ("Who should own the initial response?", "How would you align the teams on a fix and a rollout plan?",
             "How would you resolve conflicting reliability targets across teams?"),
}
PROBES = {
    "sql": "Which records would you use to check the result?",
    "http_rest": "What should happen on a second request?",
    "testing": "What would you run in isolation?",
    "git": "How would you check which change introduced it?",
    "concurrency": "What if both requests arrive at exactly the same time?",
    "authorization": "How would you know the issue is resolved for other users?",
    "database_indexes": "What would you measure as the catalog grows?",
}


def cases(role, level, phases, difficulties):
    profile = PROFILES[role, level]
    for phase in phases:
        tasks, skill, probe = TASKS[phase]
        pool = SOCIAL_CASES.get(phase, profile.cases + EXTRA_CASES.get(role, ()))
        if phase == "technical" and role == "software engineer" and level in ("intern", "junior", "mid"):
            pool += SQL_CASES
        for rank, difficulty in enumerate(difficulties):
            for case_id, situation, diagnosis, check in pool:
                topic = case_id.split(":")[0]
                if phase == "behavioral":
                    # Behavioral prompts ask about an actual experience, never an assumed project.
                    text = f"{situation or tasks[rank]} What was your role?"
                elif phase == "technical":
                    task = LEVEL_TASKS.get(level, tasks)[rank]
                    if role == "product manager":
                        task = ("What would you want to learn?", "How would you decide what to prioritize?",
                                "How would you balance customer impact and longer term costs?")[rank]
                    text = f"{profile.scope}, suppose {situation}. {task}"
                    if level in {"lead", "senior"} and role == "software engineer":
                        text = f"Suppose {situation}. {task}"
                elif phase == "practical":
                    text = f"Imagine {situation}. {tasks[rank]}"
                elif phase == "problem_solving":
                    text = f"Let's say {situation}. {tasks[rank]}"
                else:
                    text = f"{situation[0].upper()}{situation[1:]}. {tasks[rank]}"
                evidence = [diagnosis, check]
                label = f"{level} {role}"
                expectation = PHASE_EXPECTATIONS.get(phase, profile.expectation)
                signals = [skill, *evidence, expectation]
                yield dict(id=f"{label.replace(' ', '_')}_{phase}_{case_id.replace(':', '_')}_{difficulty}", topic=topic,
                           type="technical" if phase in ("technical", "practical", "problem_solving") else "behavioral",
                           phase=phase, competency=phase, difficulty=difficulty, role_label=label, question=text,
                           topic_keywords=[topic.replace("_", " "), *KEYWORDS.get(topic, [])],
                           expected_signals=signals, red_flags=["Claims a result without evidence"],
                           follow_up_hints=[PROBES.get(topic, probe) if phase == "technical" else probe], rubric_version=f"{label.replace(' ', '_')}/draft-1",
                           rubric={1: "No relevant explanation", 2: f"Partial evidence for {skill.lower()}",
                                   3: f"{skill}. {evidence[0]}. {evidence[1]}.",
                                   4: f"Meets level three and {expectation.lower()}."})
