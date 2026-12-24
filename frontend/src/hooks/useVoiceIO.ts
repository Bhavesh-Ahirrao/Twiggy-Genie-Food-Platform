"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type VoiceLocale = "en-IN" | "hi-IN";
export type VoiceState = "idle" | "listening" | "processing";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
  confidence: number;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionResultListLike {
  length: number;
  [index: number]: SpeechRecognitionResultLike;
}

interface SpeechRecognitionEventLike extends Event {
  resultIndex: number;
  results: SpeechRecognitionResultListLike;
}

interface SpeechRecognitionErrorEventLike extends Event {
  error: string;
  message?: string;
}

interface SpeechRecognitionInstanceLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onstart: ((event: Event) => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: ((event: Event) => void) | null;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionInstanceLike;

interface WindowWithSpeech extends Window {
  SpeechRecognition?: SpeechRecognitionConstructor;
  webkitSpeechRecognition?: SpeechRecognitionConstructor;
}

function getSpeechRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const w = window as WindowWithSpeech;
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/**
 * Strip markdown formatting and collapse whitespace so spoken responses sound natural.
 */
export function prepareTextForSpeech(raw: string): string {
  return (raw || "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\*([^*]+)\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/#+\s*/g, "")
    .replace(/₹\s*(\d[\d,]*)/g, "$1 rupees")
    .replace(/\s+/g, " ")
    .trim();
}

function mapRecognitionError(code: string): string {
  switch (code) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone permission was denied. Allow mic access in your browser or continue typing.";
    case "no-speech":
      return "No speech detected. Tap the microphone and try speaking clearly.";
    case "audio-capture":
      return "No microphone was found. You can continue using text chat.";
    case "network":
      return "Speech recognition network error. Please try again or type your message.";
    case "aborted":
      return "";
    default:
      return "Voice input couldn't be captured. You can type your message instead.";
  }
}

export interface UseVoiceIOOptions {
  initialLocale?: VoiceLocale;
  onFinalTranscript?: (transcript: string) => void;
  onInterimTranscript?: (transcript: string) => void;
}

export interface UseVoiceIOReturn {
  sttSupported: boolean;
  ttsSupported: boolean;
  locale: VoiceLocale;
  setLocale: (next: VoiceLocale) => void;
  voiceState: VoiceState;
  isListening: boolean;
  isProcessing: boolean;
  isSpeaking: boolean;
  speakingMessageId: string | null;
  autoSpeak: boolean;
  setAutoSpeak: (enabled: boolean) => void;
  toggleAutoSpeak: () => void;
  voiceError: string | null;
  clearVoiceError: () => void;
  startListening: () => void;
  stopListening: () => void;
  toggleListening: () => void;
  speak: (text: string, messageId?: string) => void;
  stopSpeaking: () => void;
}

export function useVoiceIO({
  initialLocale = "en-IN",
  onFinalTranscript,
  onInterimTranscript,
}: UseVoiceIOOptions = {}): UseVoiceIOReturn {
  const [sttSupported, setSttSupported] = useState(false);
  const [ttsSupported, setTtsSupported] = useState(false);
  const [locale, setLocale] = useState<VoiceLocale>(initialLocale);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionInstanceLike | null>(null);
  const finalCallbackRef = useRef(onFinalTranscript);
  const interimCallbackRef = useRef(onInterimTranscript);
  const finalBufferRef = useRef("");
  const emittedFinalRef = useRef(false);

  useEffect(() => {
    finalCallbackRef.current = onFinalTranscript;
  }, [onFinalTranscript]);

  useEffect(() => {
    interimCallbackRef.current = onInterimTranscript;
  }, [onInterimTranscript]);

  useEffect(() => {
    setSttSupported(getSpeechRecognitionConstructor() !== null);
    setTtsSupported(typeof window !== "undefined" && "speechSynthesis" in window);
  }, []);

  const stopSpeaking = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore synthesis cancel errors
      }
    }
    setIsSpeaking(false);
    setSpeakingMessageId(null);
  }, []);

  const stopListening = useCallback(() => {
    const rec = recognitionRef.current;
    if (rec) {
      setVoiceState("processing");
      try {
        rec.stop();
      } catch {
        setVoiceState("idle");
      }
    } else {
      setVoiceState("idle");
    }
  }, []);

  const startListening = useCallback(() => {
    const Ctor = getSpeechRecognitionConstructor();
    if (!Ctor) {
      setVoiceError(
        "Voice recognition is not supported in this browser. Use Chrome/Edge or continue typing."
      );
      return;
    }

    // Stop any ongoing TTS so microphone doesn't capture Genie's own voice
    stopSpeaking();
    setVoiceError(null);
    finalBufferRef.current = "";
    emittedFinalRef.current = false;

    if (recognitionRef.current) {
      try {
        recognitionRef.current.abort();
      } catch {
        // ignore
      }
      recognitionRef.current = null;
    }

    const recognition = new Ctor();
    recognition.lang = locale;
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      setVoiceState("listening");
    };

    recognition.onresult = (event) => {
      let interim = "";
      let finalChunk = "";

      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        const text = result[0]?.transcript ?? "";
        if (result.isFinal) {
          finalChunk += text;
        } else {
          interim += text;
        }
      }

      if (finalChunk.trim()) {
        finalBufferRef.current = `${finalBufferRef.current} ${finalChunk}`.trim();
        setVoiceState("processing");
      }

      const combinedInterim = `${finalBufferRef.current} ${interim}`.trim();
      if (combinedInterim) {
        interimCallbackRef.current?.(combinedInterim);
      }
    };

    recognition.onerror = (event) => {
      const msg = mapRecognitionError(event.error);
      if (msg) setVoiceError(msg);
      setVoiceState("idle");
    };

    recognition.onend = () => {
      recognitionRef.current = null;
      const finalText = finalBufferRef.current.trim();
      if (finalText && !emittedFinalRef.current) {
        emittedFinalRef.current = true;
        finalCallbackRef.current?.(finalText);
      }
      setVoiceState("idle");
    };

    recognitionRef.current = recognition;
    try {
      recognition.start();
    } catch {
      recognitionRef.current = null;
      setVoiceState("idle");
      setVoiceError("Could not start voice recognition. Please try again.");
    }
  }, [locale, stopSpeaking]);

  const toggleListening = useCallback(() => {
    if (voiceState === "listening") {
      stopListening();
    } else if (voiceState === "idle") {
      startListening();
    }
  }, [voiceState, startListening, stopListening]);

  const speak = useCallback(
    (text: string, messageId?: string) => {
      if (typeof window === "undefined" || !("speechSynthesis" in window)) {
        return;
      }
      const cleaned = prepareTextForSpeech(text);
      if (!cleaned) return;

      stopSpeaking();

      const utterance = new SpeechSynthesisUtterance(cleaned);
      // Match locale to script when user receives Devanagari Hindi even if mic locale is en-IN
      const hasDevanagari = /[\u0900-\u097F]/.test(cleaned);
      const targetLang: VoiceLocale = hasDevanagari ? "hi-IN" : locale;
      utterance.lang = targetLang;
      utterance.rate = 1.0;

      const voices = window.speechSynthesis.getVoices();
      const exactVoice = voices.find((v) => v.lang.toLowerCase() === targetLang.toLowerCase());
      const prefixVoice = voices.find((v) =>
        v.lang.toLowerCase().startsWith(targetLang.slice(0, 2).toLowerCase())
      );
      if (exactVoice || prefixVoice) {
        utterance.voice = exactVoice ?? prefixVoice ?? null;
      }

      utterance.onstart = () => {
        setIsSpeaking(true);
        setSpeakingMessageId(messageId ?? null);
      };
      utterance.onend = () => {
        setIsSpeaking(false);
        setSpeakingMessageId(null);
      };
      utterance.onerror = () => {
        setIsSpeaking(false);
        setSpeakingMessageId(null);
      };

      try {
        window.speechSynthesis.speak(utterance);
      } catch {
        setIsSpeaking(false);
        setSpeakingMessageId(null);
      }
    },
    [locale, stopSpeaking]
  );

  const toggleAutoSpeak = useCallback(() => {
    setAutoSpeak((prev) => {
      if (prev) stopSpeaking();
      return !prev;
    });
  }, [stopSpeaking]);

  useEffect(() => {
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // ignore cleanup error
        }
        recognitionRef.current = null;
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        try {
          window.speechSynthesis.cancel();
        } catch {
          // ignore cleanup error
        }
      }
    };
  }, []);

  return {
    sttSupported,
    ttsSupported,
    locale,
    setLocale,
    voiceState,
    isListening: voiceState === "listening",
    isProcessing: voiceState === "processing",
    isSpeaking,
    speakingMessageId,
    autoSpeak,
    setAutoSpeak,
    toggleAutoSpeak,
    voiceError,
    clearVoiceError: () => setVoiceError(null),
    startListening,
    stopListening,
    toggleListening,
    speak,
    stopSpeaking,
  };
}
