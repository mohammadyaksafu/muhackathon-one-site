/** Voice for the chat panel: recording a question, reading a reply from the API's
 * audio, and the browser's own speech recognition and voices, which stand in
 * when the API has no engine for a language or its engine fails. */
import { api } from "./api";

/** The language picked in the chat panel ("auto" or a code), kept between visits. */
export const LANGUAGE_KEY = "cha_chat_language";

/** Recording formats the API decodes: webm/opus in Chrome and Firefox, mp4 in Safari. */
const FORMATS: [string, string][] = [["audio/webm;codecs=opus", "webm"], ["audio/webm", "webm"], ["audio/mp4", "m4a"], ["audio/ogg;codecs=opus", "ogg"]];

export function canRecord(): boolean {
  return typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

export type Recording = { done: Promise<Blob>; ext: string; stop: () => void };

/** Record a microphone stream until `stop()` is called or `limitMs` has passed. */
export function record(stream: MediaStream, limitMs: number): Recording {
  const format = FORMATS.find(([mime]) => MediaRecorder.isTypeSupported(mime));
  const recorder = new MediaRecorder(stream, format ? { mimeType: format[0] } : undefined);
  const parts: Blob[] = [];
  recorder.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
  const done = new Promise<Blob>((resolve) => {
    recorder.onstop = () => resolve(new Blob(parts, { type: format?.[0] ?? "audio/webm" }));
  });
  const stop = () => { if (recorder.state !== "inactive") recorder.stop(); };
  const timer = window.setTimeout(stop, limitMs);   // a voice message is at most limitMs long
  recorder.start(250);
  return { done, ext: format?.[1] ?? "webm", stop: () => { window.clearTimeout(timer); stop(); } };
}

type Recognizer = {
  lang: string; interimResults: boolean; maxAlternatives: number;
  start(): void;
  onresult: ((e: any) => void) | null; onerror: ((e: any) => void) | null; onend: (() => void) | null;
};

/** The browser's own speech recognition: Chrome, Edge and Safari have it, Firefox does not. */
export function browserSpeechRecognition(): boolean {
  const w = window as any;
  return typeof w.SpeechRecognition === "function" || typeof w.webkitSpeechRecognition === "function";
}

/** One spoken question as text, through the browser's speech recognition. */
export function recognizeInBrowser(tag: string | null): Promise<string> {
  const w = window as any;
  const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
  return new Promise((resolve, reject) => {
    const recognizer: Recognizer = new Ctor();
    recognizer.lang = tag || navigator.language || "en-US";
    recognizer.interimResults = false;
    recognizer.maxAlternatives = 1;
    let text = "";
    recognizer.onresult = (e: any) => {
      text = Array.from(e.results ?? []).map((r: any) => r[0]?.transcript ?? "").join(" ").trim();
    };
    recognizer.onerror = (e: any) => reject(new Error(
      e?.error === "not-allowed" ? "Microphone access was denied" : `Speech recognition failed (${e?.error ?? "error"})`));
    recognizer.onend = () => (text ? resolve(text) : reject(new Error("No speech was recognised")));
    try { recognizer.start(); } catch (e) { reject(e); }
  });
}

/** The chat's markdown (headings, **bold**, `code`, bullets) as plain text. */
export function plainText(markdown: string): string {
  return markdown.replace(/^\s{0,3}#{1,6}\s+/gm, "").replace(/\*\*(.+?)\*\*/g, "$1").replace(/`([^`]+)`/g, "$1")
    .replace(/^(\s*)[-*•]\s+/gm, "$1").trim();
}

/** Reads paragraphs one after another from the API's audio: the first one plays
 * while the next is still being synthesised, so reading starts quickly. */
export class ApiReader {
  private audio = new Audio();
  private urls: string[] = [];
  private stopped = false;
  played = false;

  constructor(private paragraphs: string[], private language: string | null) {}

  async run(onPlay: () => void): Promise<void> {
    const clip = async (i: number): Promise<string | null> => {
      if (i >= this.paragraphs.length) return null;
      const blob = await api.chatSpeak(this.paragraphs[i], this.language);
      return URL.createObjectURL(blob);
    };
    let pending: Promise<string | null> = Promise.resolve(null);
    try {
      pending = clip(0);
      for (let i = 0; i < this.paragraphs.length && !this.stopped; i++) {
        const url = await pending;
        if (!url || this.stopped) break;
        this.urls.push(url);
        pending = clip(i + 1);
        this.audio.src = url;
        await this.audio.play();   // rejects when the browser refuses to play
        this.played = true;
        onPlay();
        await new Promise<void>((resolve) => {
          this.audio.onended = () => resolve();
          this.audio.onerror = () => resolve();
        });
      }
    } finally {
      this.audio.pause();
      this.audio.removeAttribute("src");
      pending.then((url) => { if (url) URL.revokeObjectURL(url); }, () => {});   // fetched but never played
      this.urls.forEach((url) => URL.revokeObjectURL(url));
    }
  }

  stop(): void {
    this.stopped = true;
    this.audio.pause();
  }
}

/** Read text with the browser's voices. `done` settles when reading ends or `stop()` is called. */
export function readInBrowser(text: string, tag: string | null): { done: Promise<void>; stop: () => void } {
  const synth = window.speechSynthesis;
  let finish = () => {};
  const done = new Promise<void>((resolve) => { finish = resolve; });
  if (!synth || !text) return { done, stop: () => {} };
  synth.cancel();
  // one utterance per sentence: browsers cut very long ones off
  const sentences = text.split(/(?<=[.!?\u0964\u06d4])\s+/).map((s) => s.trim()).filter(Boolean);
  const wanted = tag?.slice(0, 2).toLowerCase();
  const voice = wanted ? synth.getVoices().find((v) => v.lang.replace("_", "-").toLowerCase().startsWith(wanted)) : undefined;
  const speak = (i: number) => {
    if (sentences[i] === undefined) return finish();
    const utterance = new SpeechSynthesisUtterance(sentences[i]);
    utterance.lang = tag || navigator.language;
    if (voice) utterance.voice = voice;
    utterance.onend = () => speak(i + 1);
    utterance.onerror = () => finish();
    synth.speak(utterance);
  };
  speak(0);
  return { done, stop: () => { synth.cancel(); finish(); } };
}
