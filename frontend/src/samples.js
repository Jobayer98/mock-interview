"use strict";
// Development fixtures only. Never submitted to the interview service.
const examples = [
  [
    "technical",
    "How would you speed up a slow query?",
    "I compared query plans before and after indexing the customer ID.",
    "Compares query plans",
    "Explain the write cost of the index.",
  ],
  [
    "problem_solving",
    "How did you isolate a production bug?",
    "I replayed the failing request against two releases.",
    "Reproduces a failure",
    "Describe the regression test that caught it.",
  ],
  [
    "practical",
    "How do you handle a failed deployment?",
    "I rolled the service back to the previous image.",
    "Identifies a recovery step",
    "Define the error threshold that triggers rollback.",
  ],
  [
    "communication",
    "How did you explain a technical delay?",
    "I showed the team two delivery dates with the risks of each.",
    "Presents alternatives",
    "Close with the decision and owner.",
  ],
  [
    "behavioral",
    "Tell me about a disagreement on your team.",
    "We agreed to compare both designs in a small prototype.",
    "Uses evidence to resolve conflict",
    "Quantify how the prototype changed the decision.",
  ],
  [
    "adaptability",
    "How did you learn a new framework?",
    "I paired with a teammate to ship one small feature.",
    "Uses feedback while learning",
    "Describe what you changed after the review.",
  ],
];
export const samples = [
  [28, 2, 2, 1, 3, 2, 2],
  [25, 3, 2, 2, 3, 2, 2],
  [22, 2, 2, 2, 3, 2, 2],
  [19, 3, 3, 2, 3, 3, 2],
  [16, 4, 3, 2, 4, 3, 2],
  [13, 3, 3, 2, 4, 3, 2],
  [10, 4, 3, 3, 4, 3, 3],
  [7, 4, 3, 2, 4, 3, 3],
  [4, 4, 4, 3, 4, 3, 3],
  [1, 4, 4, 3, 4, 4, 3],
]
  .map(([days, ...scores], i) => {
    const date = new Date();
    date.setDate(date.getDate() - days);
    const questions = examples.map(([phase, question, quote, signal, task], j) => ({
      phase,
      topic: phase,
      question,
      answers: [quote],
      evidence: [{ quote, signal }],
      score: scores[j],
      confidence: "medium",
      difficulty: "standard",
      weight: 1 / 6,
      strengths: [],
      missed: scores[j] < 4 ? [task] : [],
      practice_next: task,
    }));
    return {
      id: "sample-" + i,
      date: +date,
      minutes: [30, 20, 45][i % 3],
      voice: i % 3 !== 1,
      sample: true,
      overall: +(scores.reduce((a, b) => a + b) / 6).toFixed(2),
      scored: 6,
      unscored: 0,
      disclaimer: "Sample data · Illustrative answers and scores for development only.",
      questions,
      summary: {
        strongest: questions.filter((q) => q.score === Math.max(...scores)).map((q) => q.phase),
        next: "Rehearse the lowest-scoring topics, then repeat this interview.",
      },
      roadmap: [...questions]
        .sort((a, b) => a.score - b.score)
        .slice(0, 3)
        .map((q, k) => ({
          topic: q.phase.replaceAll("_", " "),
          days: 2 * k + 1 + "–" + (2 * k + 2),
          criterion: q.question,
          exercise: q.practice_next,
          project: "Record a revised 90-second answer and compare it with your original response.",
          resource: "Use the evidence in your interview report.",
        })),
    };
  })
  .reverse();
