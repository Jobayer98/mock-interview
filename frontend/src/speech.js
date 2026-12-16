import * as spoken from "./spoken";

// The browser names its voices but does not say which are female or male, so go by the names the systems ship.
const NAMES = {
  female: /\b(female|zira|aria|jenny|michelle|ana|emma|ava|samantha|karen|moira|tessa|victoria|susan|hazel|sonia|libby)\b/i,
  male: /\b(male|david|mark|guy|ryan|daniel|alex|fred|george|james|christopher|eric|roger|steffan|thomas|brian|andrew)\b/i,
};
export function pickVoice(voices, who) {
  const english = voices.filter((v) => /^en\b/i.test(v.lang));
  const fits = english.filter((v) => NAMES[who].test(v.name));
  return fits.find((v) => /^en[-_]US/i.test(v.lang)) || fits[0] || null;
}
window.speechSynthesis?.getVoices(); // Chrome loads the list on the first request

export function createSpeech({ setRecording, sound, message, setAnswer, who }) {
  const speech = {
    active: null,
    stop() {
      this.sentence = null;
      spoken.finish();
      sound();
      window.speechSynthesis?.cancel();
      if (this.active) {
        this.active.abort();
        this.active = null;
      }
      setRecording(false);
    },
    speak(text) {
      this.stop();
      if (!window.speechSynthesis) return message("Speech playback is unavailable. Read the question above.");
      const sentence = new SpeechSynthesisUtterance(text);
      this.sentence = sentence;
      sentence.onstart = () => {
        if (this.sentence !== sentence) return;
        sound("AI speaking · Microphone off");
        spoken.follow(text);
        setTimeout(() => this.sentence === sentence && spoken.unreported(), 900);
      };
      sentence.onboundary = (e) => {
        if (this.sentence === sentence) spoken.reach(e.charIndex);
      };
      sentence.onend = () => {
        if (this.sentence !== sentence) return;
        spoken.finish();
        sound();
      };
      sentence.lang = "en-US";
      const voice = pickVoice(window.speechSynthesis.getVoices?.() || [], who);
      if (voice) sentence.voice = voice;
      sentence.onerror = (e) => {
        sentence.onend();
        if (!["canceled", "interrupted"].includes(e.error))
          message("Playback failed. You can still read the question.");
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
      mic.onresult = (event) => {
        if (this.active !== mic) return;
        for (let i = event.resultIndex; i < event.results.length; i++) {
          if (event.results[i].isFinal) {
            const text = event.results[i][0].transcript;
            setAnswer((prev) => (prev + " " + text).trim());
          }
        }
      };
      mic.onerror = () => {
        if (this.active === mic) message("Dictation stopped. Check microphone access or type your answer.");
      };
      mic.onstart = () => {
        if (this.active === mic) sound("Listening · Microphone on");
      };
      mic.onend = () => {
        if (this.active === mic) {
          this.active = null;
          sound();
          message((prev) => (prev.startsWith("Finish dictation") ? "" : prev));
          setRecording(false);
        }
      };
      try {
        mic.start();
        sound("Starting microphone…");
        setRecording(true);
        message("Finish dictation and check your words before sending.");
      } catch {
        this.stop();
        message("Microphone unavailable. You can type instead.");
      }
    },
  };

  return speech;
}
