export function createSpeech({ setRecording, sound, message, setAnswer }) {
  const speech = {
    active: null,
    stop() {
      this.sentence = null;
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
        if (this.sentence === sentence) sound("AI speaking · Microphone off");
      };
      sentence.onend = () => {
        if (this.sentence === sentence) sound();
      };
      sentence.lang = "en-US";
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
