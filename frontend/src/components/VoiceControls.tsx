"use client";

import React from "react";
import { Loader2, Mic, MicOff, Square, Volume2, VolumeX } from "lucide-react";
import type { VoiceLocale, VoiceState } from "@/hooks/useVoiceIO";

export function VoiceLocaleToggle({
  locale,
  onChange,
  disabled = false,
}: {
  locale: VoiceLocale;
  onChange: (next: VoiceLocale) => void;
  disabled?: boolean;
}) {
  return (
    <div
      role="group"
      aria-label="Voice language selection"
      className="inline-flex items-center rounded-lg border border-slate-200 bg-white p-0.5 text-[11px] font-semibold"
    >
      <button
        type="button"
        disabled={disabled}
        aria-pressed={locale === "en-IN"}
        onClick={() => onChange("en-IN")}
        className={`rounded-md px-2 py-1 transition disabled:opacity-50 ${
          locale === "en-IN"
            ? "bg-navy-900 text-white"
            : "text-slate-600 hover:bg-slate-100"
        }`}
      >
        EN
      </button>
      <button
        type="button"
        disabled={disabled}
        aria-pressed={locale === "hi-IN"}
        onClick={() => onChange("hi-IN")}
        className={`rounded-md px-2 py-1 transition disabled:opacity-50 ${
          locale === "hi-IN"
            ? "bg-navy-900 text-white"
            : "text-slate-600 hover:bg-slate-100"
        }`}
      >
        हिन्दी
      </button>
    </div>
  );
}

export function SpeakerMuteButton({
  ttsSupported,
  autoSpeak,
  isSpeaking,
  onToggleMute,
  onStopSpeaking,
}: {
  ttsSupported: boolean;
  autoSpeak: boolean;
  isSpeaking: boolean;
  onToggleMute: () => void;
  onStopSpeaking: () => void;
}) {
  if (!ttsSupported) return null;

  return (
    <div className="inline-flex items-center gap-1">
      {isSpeaking && (
        <button
          type="button"
          onClick={onStopSpeaking}
          className="inline-flex items-center gap-1 rounded-lg border border-brand-200 bg-brand-50 px-2 py-1.5 text-[11px] font-semibold text-brand-700 hover:bg-brand-100"
          aria-label="Stop speaking"
        >
          <Square className="h-3 w-3 fill-current" aria-hidden="true" />
          <span className="hidden sm:inline">Stop</span>
        </button>
      )}
      <button
        type="button"
        onClick={onToggleMute}
        aria-pressed={autoSpeak}
        aria-label={autoSpeak ? "Mute Genie voice replies" : "Unmute Genie voice replies"}
        title={autoSpeak ? "Voice replies on (click to mute)" : "Voice replies muted"}
        className={`btn-secondary px-2.5 py-1.5 text-xs ${
          autoSpeak ? "border-brand-200 bg-brand-50 text-brand-700" : "text-slate-500"
        }`}
      >
        {autoSpeak ? (
          <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <VolumeX className="h-3.5 w-3.5" aria-hidden="true" />
        )}
        <span className="hidden sm:inline">{autoSpeak ? "Voice On" : "Muted"}</span>
      </button>
    </div>
  );
}

export function MicButton({
  sttSupported,
  voiceState,
  disabled = false,
  onClick,
}: {
  sttSupported: boolean;
  voiceState: VoiceState;
  disabled?: boolean;
  onClick: () => void;
}) {
  const isListening = voiceState === "listening";
  const isProcessing = voiceState === "processing";
  const isDisabled = disabled || !sttSupported || isProcessing;

  const label = !sttSupported
    ? "Voice input not supported in this browser"
    : isListening
    ? "Stop recording"
    : isProcessing
    ? "Processing speech"
    : "Start voice input";

  return (
    <button
      type="button"
      onClick={onClick}
      disabled={isDisabled}
      aria-label={label}
      aria-pressed={isListening}
      title={label}
      className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border transition focus:outline-none focus:ring-2 focus:ring-brand-500 disabled:cursor-not-allowed disabled:opacity-50 ${
        isListening
          ? "animate-pulse border-rose-500 bg-rose-600 text-white shadow-sm hover:bg-rose-700"
          : isProcessing
          ? "border-amber-300 bg-amber-50 text-amber-700"
          : "border-slate-200 bg-white text-slate-700 hover:border-brand-300 hover:bg-brand-50 hover:text-brand-700"
      }`}
    >
      {!sttSupported ? (
        <MicOff className="h-4 w-4" aria-hidden="true" />
      ) : isProcessing ? (
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      ) : isListening ? (
        <Square className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
      ) : (
        <Mic className="h-4 w-4" aria-hidden="true" />
      )}
    </button>
  );
}

export function VoiceStatusBanner({
  sttSupported,
  voiceState,
  locale,
  hasPendingConfirmation,
}: {
  sttSupported: boolean;
  voiceState: VoiceState;
  locale: VoiceLocale;
  hasPendingConfirmation: boolean;
}) {
  if (voiceState === "listening") {
    return (
      <div
        role="status"
        aria-live="polite"
        className="mb-2 flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-medium text-rose-800"
      >
        <span className="h-2 w-2 animate-ping rounded-full bg-rose-500" aria-hidden="true" />
        Listening in {locale === "hi-IN" ? "Hindi / Hinglish" : "English (India)"}... Speak your
        request, then tap Stop when done.
      </div>
    );
  }

  if (voiceState === "processing") {
    return (
      <div
        role="status"
        aria-live="polite"
        className="mb-2 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-800"
      >
        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        Processing speech transcript...
      </div>
    );
  }

  if (!sttSupported) {
    return (
      <p className="mb-2 text-[11px] text-slate-500">
        Voice recognition isn&apos;t supported in this browser (try Chrome or Edge). Text chat works
        normally in English, Hindi, and Hinglish.
      </p>
    );
  }

  if (hasPendingConfirmation) {
    return (
      <p className="mb-2 text-[11px] font-medium text-amber-800">
        Order preview active: review the transcript and explicitly confirm before placing your
        order. Voice input never auto-places orders.
      </p>
    );
  }

  return null;
}

export function MessageSpeakButton({
  ttsSupported,
  isSpeakingThis,
  onSpeak,
  onStop,
}: {
  ttsSupported: boolean;
  isSpeakingThis: boolean;
  onSpeak: () => void;
  onStop: () => void;
}) {
  if (!ttsSupported) return null;

  return (
    <button
      type="button"
      onClick={isSpeakingThis ? onStop : onSpeak}
      aria-label={isSpeakingThis ? "Stop reading response" : "Read response aloud"}
      className="mt-2 inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium text-slate-500 transition hover:bg-slate-100 hover:text-navy-900"
    >
      {isSpeakingThis ? (
        <>
          <Square className="h-3 w-3 fill-current text-brand-600" aria-hidden="true" />
          <span className="text-brand-600">Stop</span>
        </>
      ) : (
        <>
          <Volume2 className="h-3 w-3" aria-hidden="true" />
          Listen
        </>
      )}
    </button>
  );
}
