export type Options = {
  appearance: string;
  duration: number;
  displayName: string;
  goal: string;
  mode: string;
  voice?: boolean;
  captions?: boolean;
  interviewer?: "female" | "male";
  photo?: string; // a small square data URL, kept in this tab only
};
export type Preferences = {
  role: string;
  level: string;
  minutes: number | string;
  goals: string;
  job_description: string;
  difficulty: string;
  phases: string[];
  interviewer: "female" | "male";
};
export type Turn = {
  followup?: number;
  seq: number;
  phase: string;
  lines: string[];
  finished: boolean;
  topic: string;
  reason?: string;
  number?: number;
  total?: number;
  resume?: ProfileData;
  interviewer?: string;
};
export type Session = { id: string; mode: string; turn?: Turn };
export type Experience = {
  title?: string;
  company?: string;
  name?: string;
  degree?: string;
  institution?: string;
  bullets?: { text: string }[];
};
export type ProfileData = {
  seniority: { level: string };
  skills: { name: string }[];
  experience: Experience[];
  projects: Experience[];
  education: Experience[];
};
export type DrillData = {
  days: string;
  topic: string;
  exercise: string;
  project: string;
  criterion: string;
  resource: string;
};
export type Score = { phase?: string; topic: string; score: number | null };
export type QuestionData = Score & {
  question: string;
  answers?: string[];
  followup_questions?: string[];
  confidence: string;
  difficulty: string;
  weight: number;
  evidence: { quote: string; signal: string }[];
  strengths: string[];
  missed: string[];
  skipped?: boolean;
  rationale?: string;
  practice_next?: string;
};
export type Results = {
  overall: number | null;
  roadmap: DrillData[];
  summary?: { strongest: string[]; next: string };
};
export type Turn_ = { speaker: "interviewer" | "candidate"; text: string; kind?: string | null };
export type Card = Results & {
  role?: string;
  conversation?: Turn_[];
  questions: QuestionData[];
  scored: number;
  unscored: number;
  disclaimer: string;
};
export type Row = Results & {
  role?: string;
  id: string;
  mode?: string;
  voice: boolean;
  date: number;
  minutes: number;
  questions: Score[];
};
export type Entry = (Row & { sample?: false }) | (Row & Card & { sample: true });
export type ReportData = { row: Entry; card: Card; topic?: string; closing?: string };
