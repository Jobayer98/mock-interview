"use strict";
const el = id => document.getElementById(id);
const message = text => { el("status").textContent = text; };
function add(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
for (const phase of ["technical", "problem_solving", "practical", "communication", "behavioral", "adaptability"]) {
  const title = phase[0].toUpperCase() + phase.slice(1).replace("_", " ");
  const label = add(el("topics"), "label", title);
  const input = document.createElement("input");
  Object.assign(input, {type:"checkbox", name:"phases", value:phase, checked:true});
  label.prepend(input);
}
let sid = sessionStorage.getItem("interview");
let seq = 0, busy = false;
let voice = sessionStorage.getItem("voice") === "true";
const speech = {
  active: null,
  stop() {
    window.speechSynthesis?.cancel();
    if (this.active) {
      this.active.abort();
      this.active = null;
    }
    el("mic").textContent = "Dictate";
  },
  speak(text) {
    this.stop();
    if (!window.speechSynthesis) return message("Speech playback is unavailable. Read the question above.");
    const sentence = new SpeechSynthesisUtterance(text);
    sentence.lang = "en-US";
    sentence.onerror = e => {
      if (!["canceled","interrupted"].includes(e.error)) message("Playback failed. You can still read the question.");
    };
    window.speechSynthesis.speak(sentence);
  },
  dictate() {
    if (this.active) return this.active.stop();
    this.stop();
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) return message("Dictation is unavailable in this browser. You can type your answer.");
    const mic = new Recognition();
    this.active = mic;
    mic.lang = "en-US";
    mic.continuous = true;
    mic.onresult = event => {
      if (this.active !== mic) return;
      for (let i = event.resultIndex; i < event.results.length; i++) {
        if (event.results[i].isFinal) el("answer").value = (el("answer").value + " " + event.results[i][0].transcript).trim();
      }
    };
    mic.onerror = () => message("Dictation stopped. Check microphone access or type your answer.");
    mic.onend = () => {
      if (this.active === mic) {
        this.active = null;
        el("mic").textContent = "Dictate";
      }
    };
    try {
      mic.start();
      el("mic").textContent = "Finish dictation";
      message("Listening. Finish dictation and check your words before sending.");
    } catch {
      this.stop();
      message("Microphone unavailable. You can type instead.");
    }
  }
};
async function call(route, data = {}) {
  const response = await fetch("/" + route, {method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify({session_id:sid, ...data})});
  const body = await response.json();
  if (!response.ok) throw Error(body.error || "Request failed. Reload to resume.");
  return body;
}
async function task(fn) {
  if (busy) return;
  busy = true;
  document.querySelectorAll("button").forEach(b => b.disabled = true);
  message("Working…");
  try {
    await fn();
    if (el("status").textContent === "Working…") message("");
  } catch (error) {
    message(error instanceof TypeError ? "Connection lost. Retry or reload to resume." : error.message);
  } finally {
    busy = false;
    document.querySelectorAll("button").forEach(b => b.disabled = false);
  }
}
function show(id) {
  for (const section of document.querySelectorAll("section")) section.hidden = section.id !== id;
  window.scrollTo(0,0);
}
async function display(turn) {
  sessionStorage.setItem("interview", sid);
  seq = turn.seq;
  el("answer").value = "";
  el("question").textContent = turn.lines.join("\n\n");
  el("position").textContent = "02 / " + turn.phase;
  show("interview");
  el("reply").hidden = turn.finished;
  el("repeat").hidden = el("mic").hidden = !voice;
  if (turn.finished) {
    if (turn.reason === "crisis") {
      sessionStorage.removeItem("interview");
      return;
    }
    const card = await call("report");
    const root = el("card");
    root.replaceChildren();
    add(root,"p",turn.lines.join(" "));
    add(root,"p",card.disclaimer);
    add(root,"small","Local ID · " + turn.session_id);
    add(root,"h2",card.overall == null ? "Insufficient evidence for an overall level" : "Practice level " + card.overall + " / 4");
    add(root,"p",card.scored + " scored · " + card.unscored + " unscored");
    if (card.summary?.strongest.length) {
      add(root,"p","Strengths to build on · " + card.summary.strongest.join(", ").replaceAll("_"," "));
    }
    for (const q of card.questions) {
      const item = add(root,"article","");
      add(item,"small",q.topic.replaceAll("_"," ") + " · " + (q.score == null ? "Unscored" : q.score + "/4 · " + q.confidence + " confidence"));
      add(item,"h2",q.question);
      if (q.phase) add(item,"small",q.phase.replaceAll("_"," ") + " · " + q.difficulty + " · " + Math.round(q.weight*100) + "% weight");
      if (q.score) Object.assign(add(item,"meter",""),{min:0,max:4,value:q.score});
      if (q.answers) add(item,"p",q.answers.join(" "));
      for (const evidence of q.evidence) add(item,"blockquote", "“" + evidence.quote + "” — " + evidence.signal);
      if (q.rationale) add(item,"p",q.rationale);
      for (const missed of q.missed) add(item,"p","To demonstrate · " + missed);
      for (const strength of q.strengths) add(item,"p",strength);
      if (q.practice_next) add(item,"p",q.practice_next);
    }
    if (card.summary) {
      add(root,"h2","Practice plan");
      add(root,"p",card.summary.next);
      for (const drill of card.roadmap) {
        const block = add(root,"article","");
        add(block,"small","Days " + drill.days);
        add(block,"h2",drill.topic);
        for (const line of [drill.criterion, drill.exercise, drill.project, drill.resource]) add(block,"p",line);
      }
    }
    el("download").onclick = () => {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([JSON.stringify(card,null,2)], {type:"application/json"}));
      link.download = "practice-" + sid + ".json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    };
    show("report");
    sessionStorage.removeItem("interview");
  }
  if (voice && turn.lines.length) speech.speak(turn.lines.join(" "));
}
el("preferences").onsubmit = event => {
  event.preventDefault();
  task(async () => {
    const form = new FormData(event.target);
    const preferences = Object.fromEntries(["role","level","difficulty","job_description","goals"].map(k => [k,form.get(k)]));
    preferences.phases = form.getAll("phases");
    preferences.minutes = Number(form.get("minutes"));
    if (!preferences.phases.length || preferences.minutes < 2 + 3 * preferences.phases.length)
      throw Error("Choose at least one topic. Allow three minutes per topic plus two minutes.");
    const file = form.get("resume");
    let resume = null;
    if (file.size) {
      if (file.size > 5*1024*1024) throw Error("Choose a file up to 5 MB.");
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let i=0; i<bytes.length; i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
      resume = {suffix:file.name.slice(file.name.lastIndexOf(".")).toLowerCase(), content:btoa(binary)};
    }
    voice = form.has("voice");
    sessionStorage.setItem("voice",String(voice));
    sid ||= crypto.randomUUID().replaceAll("-","");
    await display(await call("start",{preferences, consent:form.has("consent"), resume}));
  });
};
function answer(text) {
  if (speech.active) return message("Finish dictation and review the transcript first.");
  speech.stop();
  task(async () => display(await call("answer",{seq:seq+1,text})));
}
el("reply").onsubmit = e => { e.preventDefault(); answer(el("answer").value); };
el("skip").onclick = () => answer("skip");
el("stop").onclick = () => { speech.stop(); answer("stop"); };
el("mic").onclick = () => speech.dictate();
el("repeat").onclick = () => speech.speak(el("question").textContent);
el("print").onclick = () => window.print();
el("delete").onclick = () => {
  if (confirm("Delete this local interview and its report? Exported files are separate.")) {
    task(async () => { await call("delete"); location.reload(); });
  }
};
el("reset").onclick = () => location.reload();
if (sid) task(async () => display(await call("current")));
