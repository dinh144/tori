import { useEffect, useRef, useState } from "react";
import { Mic } from "lucide-react";
import { useLocation } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import "./voice-input.css";

// TypeScript has no types for this part of the browser.
type Recognition = {
  lang: string;
  interimResults: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
};
type Speech = { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };

const told = "tori-voice-told";

const words = {
  vi: {
    speak: "Nói để nhập câu hỏi",
    about: "Nhiều trình duyệt gửi giọng nói tới hãng làm ra trình duyệt (Google, Apple) để chép thành chữ. Tori không giữ âm thanh. Bấm micro lần nữa để nói.",
    listening: "Đang nghe… Bấm micro để dừng.", stopped: "Đã dừng nghe.",
    denied: "Trình duyệt đang chặn micro. Hãy cho phép dùng micro trong cài đặt trang, hoặc gõ câu hỏi.",
    missing: "Không thấy micro. Hãy cắm hoặc bật micro, hoặc gõ câu hỏi.",
    nothing: "Chưa nghe được gì. Bấm micro rồi nói lại, gần máy hơn.",
    offline: "Chưa chép được vì lỗi mạng. Hãy kiểm tra mạng rồi thử lại.",
    failed: "Chưa dùng được giọng nói. Bạn hãy gõ câu hỏi.",
  },
  en: {
    speak: "Speak your question",
    about: "Many browsers send your voice to their maker (Google, Apple) to turn it into text, and Tori keeps no sound; press the microphone again to speak.",
    listening: "Listening… Press the microphone to stop.", stopped: "Stopped listening.",
    denied: "The browser is blocking the microphone. Allow it in the settings of this site, or type your question.",
    missing: "No microphone found. Plug one in or switch it on, or type your question.",
    nothing: "Nothing was heard. Press the microphone and speak again, closer to the device.",
    offline: "A network error stopped the writing down. Check your connection and try again.",
    failed: "Voice input does not work here. Please type your question.",
  },
};
type Said = Exclude<keyof typeof words.vi, "speak">;
const errors: Record<string, Said> = {
  "not-allowed": "denied", "service-not-allowed": "denied", "audio-capture": "missing", "no-speech": "nothing", network: "offline",
};

/** A microphone that writes into the chat's field. It never sends. */
export function VoiceInput({ locale, draft, setDraft, limit, question, announce }: {
  locale: Locale;
  draft: string;
  setDraft: (text: string) => void;
  limit: number;
  question?: number; // The newest one: listening ends when it changes.
  announce: (text: string) => void; // The chat's own live region reads it out.
}) {
  const Speech = (window as unknown as Speech).SpeechRecognition ?? (window as unknown as Speech).webkitSpeechRecognition;
  const copy = words[locale];
  const { pathname } = useLocation();
  const [said, say] = useState<Said>();
  const active = useRef<Recognition | null>(null);
  const written = useRef(draft); // The field as this component knows it.

  function cancel() {
    const mic = active.current;
    active.current = null;
    if (mic) {
      // A late result must not fill a field that was sent or cleared.
      mic.onresult = mic.onerror = mic.onend = null;
      mic.abort();
    }
    say(undefined); // Without a word: the chat may just have said that it reads.
  }

  useEffect(() => cancel, [locale, pathname, question]);
  // Somebody else changed the field: typing, sending or a new chat.
  useEffect(() => {
    if (draft === written.current) return;
    written.current = draft;
    cancel();
  }, [draft]);

  const problem = said && !["about", "listening", "stopped"].includes(said);
  useEffect(() => {
    if (said && !problem) announce(copy[said]);
    // It lies over the talk: long enough to read, then out of the way.
    if (!problem) return;
    const timer = setTimeout(() => say(undefined), 8000);
    return () => clearTimeout(timer);
  }, [said]);

  function press() {
    const listening = active.current;
    if (listening) {
      listening.onend = () => { active.current = null; say("stopped"); };
      listening.stop();
      return;
    }
    if (!localStorage.getItem(told) && said !== "about") return say("about");
    localStorage.setItem(told, "1");
    const before = draft && !/\s$/.test(draft) ? draft + " " : draft;
    let heard = false;
    let failed = false;
    try {
      const mic = new Speech!();
      mic.lang = locale === "vi" ? "vi-VN" : "en-US";
      mic.interimResults = true;
      mic.onresult = ({ results }) => {
        const spoken = Array.from(results, (result) => result[0].transcript).join("").trim();
        if (!spoken) return;
        heard = true;
        written.current = (before + spoken).slice(0, limit);
        setDraft(written.current);
      };
      mic.onerror = ({ error }) => {
        if (error === "aborted") return;
        failed = true;
        say(errors[error] ?? "failed");
      };
      mic.onend = () => {
        active.current = null;
        if (!failed) say(heard ? "stopped" : "nothing");
      };
      mic.start();
      active.current = mic;
      say("listening");
    } catch {
      say("failed");
    }
  }

  if (!Speech) return null;
  return <>
    <Button type="button" variant="ghost" className="chat-mic" aria-label={copy.speak} title={copy.speak} aria-pressed={said === "listening"} onClick={press}>
      <Mic aria-hidden="true" />
    </Button>
    {(said === "about" || said === "listening") && <p className="chat-voice" aria-hidden="true">{copy[said]}</p>}
    {problem && <p className="chat-voice" role="alert">{copy[said]}</p>}
  </>;
}
