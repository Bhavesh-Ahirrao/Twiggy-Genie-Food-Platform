"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  History,
  Plus,
  Send,
  ShoppingBag,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api, streamGenieChat, streamOrderTracking } from "@/lib/api";
import {
  formatAllergenLabel,
  formatDietLabel,
  formatINR,
  formatStatusLabel,
  getStatusBadgeClasses,
} from "@/lib/format";
import type {
  ConversationSummary,
  Order,
  PreferenceMemory,
  ToolTraceEntry,
} from "@/lib/types";
import { CartPanel } from "@/components/CartPanel";
import { StatusAlert } from "@/components/StatusAlert";
import {
  MessageSpeakButton,
  MicButton,
  SpeakerMuteButton,
  VoiceLocaleToggle,
  VoiceStatusBanner,
} from "@/components/VoiceControls";
import { useVoiceIO } from "@/hooks/useVoiceIO";

interface ChatMessageUI {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolTrace?: ToolTraceEntry[];
  streaming?: boolean;
}

const SUGGESTED_PROMPTS = [
  "Find a good open restaurant near me within 40 mins",
  "Mujhe 300 ke andar spicy veg food chahiye.",
  "मुझे 400 के अंदर जैन खाना चाहिए",
  "2 masala dosa add karo",
  "Show me my cart and preview the order",
  "Mera order kahan hai?",
];

export default function GenieChatPage() {
  const router = useRouter();
  const { user, profile, cart, loadingAuth, refreshCart, handleAuthError } = useApp();

  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [prefs, setPrefs] = useState<PreferenceMemory | null>(null);
  const [messages, setMessages] = useState<ChatMessageUI[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [mobileCartOpen, setMobileCartOpen] = useState(false);
  const [expandedTraces, setExpandedTraces] = useState<Record<string, boolean>>({});
  const [hasPendingConfirmation, setHasPendingConfirmation] = useState(false);
  const [voiceDraftNote, setVoiceDraftNote] = useState(false);
  const [trackedOrderId, setTrackedOrderId] = useState<string | null>(null);
  const [liveOrder, setLiveOrder] = useState<Order | null>(null);
  const lastPushedStatusRef = useRef<string | null>(null);

  const voice = useVoiceIO({
    initialLocale: "en-IN",
    onInterimTranscript: (transcript) => {
      setInput(transcript);
    },
    onFinalTranscript: (transcript) => {
      setInput(transcript);
      // Security: always place recognized speech in the composer for explicit user review
      // before sending so a misheard phrase can never trigger an unintended order or confirmation.
      setVoiceDraftNote(true);
    },
  });

  const bottomRef = useRef<HTMLDivElement | null>(null);
  const cartCount = cart?.items.reduce((sum, i) => sum + i.quantity, 0) ?? 0;

  const loadSidebarData = useCallback(async () => {
    try {
      const [convs, memory] = await Promise.all([
        api.listConversations(),
        api.getPreferences(),
      ]);
      setConversations(convs);
      setPrefs(memory);
    } catch (err) {
      handleAuthError(err);
    }
  }, [handleAuthError]);

  useEffect(() => {
    if (!user) return;
    void loadSidebarData();
    void refreshCart();
  }, [user, loadSidebarData, refreshCart]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  // G3: Push live order status updates directly into the Genie chat via SSE
  useEffect(() => {
    if (!user || !trackedOrderId) return;
    const controller = new AbortController();
    lastPushedStatusRef.current = null;

    void streamOrderTracking(
      trackedOrderId,
      {
        onStatus: (order) => {
          setLiveOrder(order);
          const statusKey = `${order.id}:${order.status}`;
          if (lastPushedStatusRef.current === statusKey) return;
          lastPushedStatusRef.current = statusKey;
          setMessages((prev) => [
            ...prev,
            {
              id: `order_evt_${order.id}_${order.status}_${Date.now()}`,
              role: "assistant",
              content: `📦 Live Order Update (${order.restaurant_name}): Status is now ${formatStatusLabel(
                order.status
              )} · ETA ~${order.eta_minutes} mins · Order ID ${order.id.slice(0, 8)}…`,
            },
          ]);
        },
        onDone: () => {
          // Stream reached terminal DELIVERED or CANCELLED state
        },
      },
      controller.signal
    );

    return () => {
      controller.abort();
    };
  }, [user, trackedOrderId]);

  const startNewChat = () => {
    voice.stopSpeaking();
    setConversationId(null);
    setMessages([]);
    setError(null);
    setHasPendingConfirmation(false);
    setVoiceDraftNote(false);
    setShowHistory(false);
  };

  const openConversation = async (id: string) => {
    voice.stopSpeaking();
    setError(null);
    setHasPendingConfirmation(false);
    setVoiceDraftNote(false);
    setShowHistory(false);
    try {
      const detail = await api.getConversation(id);
      setConversationId(detail.id);
      setMessages(
        detail.messages.map((m) => ({
          id: m.id,
          role: m.role,
          content: m.content,
        }))
      );
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not load conversation.");
      }
    }
  };

  const sendMessage = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim();
    if (!text || sending) return;

    setError(null);
    setVoiceDraftNote(false);
    voice.stopSpeaking();
    setInput("");
    setSending(true);

    const userMsgId = `u_${Date.now()}`;
    const assistantMsgId = `a_${Date.now() + 1}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        toolTrace: [],
        streaming: true,
      },
    ]);

    try {
      await streamGenieChat(
        { message: text, conversation_id: conversationId },
        {
          onTrace: (trace) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? { ...m, toolTrace: [...(m.toolTrace ?? []), trace] }
                  : m
              )
            );
            // Automatically keep the right-hand cart synchronized when MCP modifies/checks cart
            if (
              trace.tool === "add_to_cart" ||
              trace.tool === "view_cart" ||
              trace.tool === "place_order"
            ) {
              void refreshCart();
            }
          },
          onDelta: (chunk) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, content: m.content + chunk } : m
              )
            );
          },
          onDone: (resp) => {
            setConversationId(resp.conversation_id);
            setHasPendingConfirmation(Boolean(resp.pending_confirmation));
            if (resp.active_order_id) {
              setTrackedOrderId(resp.active_order_id);
            }
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      content: resp.reply,
                      toolTrace: resp.tool_trace,
                      streaming: false,
                    }
                  : m
              )
            );
            if (voice.autoSpeak && voice.ttsSupported) {
              voice.speak(resp.reply, assistantMsgId);
            }
            void refreshCart();
            void loadSidebarData();
          },
          onError: (msg, status) => {
            if (status === 401) {
              handleAuthError(new ApiError(msg, 401));
            } else {
              setError(msg);
            }
            setMessages((prev) => prev.filter((m) => m.id !== assistantMsgId));
          },
        }
      );
    } finally {
      setSending(false);
    }
  };

  if (loadingAuth) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-10">
        <div className="card h-[70vh] animate-pulse bg-slate-100" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <div className="card p-8">
          <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-navy-900 text-white">
            <Sparkles className="h-6 w-6" aria-hidden="true" />
          </span>
          <h1 className="mt-4 text-2xl font-bold text-navy-900">Sign in to chat with Genie</h1>
          <p className="mt-2 text-sm text-slate-600">
            Genie uses your authenticated profile, live cart, and real MCP tools to find safe
            dishes and prepare verified order previews.
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <Link href="/login" className="btn-primary">
              Log in
            </Link>
            <Link href="/signup" className="btn-secondary">
              Create account
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto flex h-[calc(100vh-4rem)] max-w-7xl flex-col gap-4 px-4 py-4 sm:px-6 lg:grid lg:grid-cols-12 lg:px-8">
      {/* LEFT PANEL: Genie Chat */}
      <section
        aria-label="Genie AI chat panel"
        className="card flex min-h-0 flex-1 flex-col overflow-hidden lg:col-span-8"
      >
        {/* Chat Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-navy-900 text-white">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <h1 className="text-sm font-bold text-navy-900">Genie AI Assistant</h1>
              <p className="text-[11px] text-slate-500">
                {profile ? (
                  <>
                    {profile.city} · {formatDietLabel(profile.diet)} · Budget{" "}
                    {formatINR(profile.default_budget)}
                    {profile.allergens.length > 0 &&
                      ` · Blocks: ${profile.allergens.map(formatAllergenLabel).join(", ")}`}
                  </>
                ) : (
                  "Connected to live /mcp server"
                )}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <VoiceLocaleToggle
              locale={voice.locale}
              onChange={voice.setLocale}
              disabled={voice.isListening || voice.isProcessing}
            />
            <SpeakerMuteButton
              ttsSupported={voice.ttsSupported}
              autoSpeak={voice.autoSpeak}
              isSpeaking={voice.isSpeaking}
              onToggleMute={voice.toggleAutoSpeak}
              onStopSpeaking={voice.stopSpeaking}
            />
            <button
              type="button"
              onClick={() => setShowHistory((s) => !s)}
              className="btn-secondary px-2.5 py-1.5 text-xs"
              aria-expanded={showHistory}
            >
              <History className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">History</span>
            </button>
            <button
              type="button"
              onClick={startNewChat}
              className="btn-secondary px-2.5 py-1.5 text-xs"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">New Chat</span>
            </button>
            <button
              type="button"
              onClick={() => setMobileCartOpen(true)}
              className="btn-primary px-2.5 py-1.5 text-xs lg:hidden"
            >
              <ShoppingBag className="h-3.5 w-3.5" aria-hidden="true" />
              Cart ({cartCount})
            </button>
          </div>
        </div>

        {/* Conversation history dropdown */}
        {showHistory && (
          <div className="max-h-48 overflow-y-auto border-b border-slate-200 bg-slate-50 p-3">
            <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Recent Conversations
            </p>
            {conversations.length === 0 ? (
              <p className="text-xs text-slate-500">No previous chats yet.</p>
            ) : (
              <div className="space-y-1">
                {conversations.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => void openConversation(c.id)}
                    className={`flex w-full items-center justify-between rounded-lg px-3 py-1.5 text-left text-xs transition ${
                      c.id === conversationId
                        ? "bg-brand-50 font-semibold text-brand-600"
                        : "hover:bg-white text-slate-700"
                    }`}
                  >
                    <span className="truncate">{c.title}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Messages area */}
        <div className="flex-1 overflow-y-auto px-4 py-4">
          {liveOrder && (
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-brand-200 bg-brand-50/70 px-3.5 py-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="h-2 w-2 animate-pulse rounded-full bg-brand-600" aria-hidden="true" />
                <span className="font-semibold text-navy-900">
                  Live Order: {liveOrder.restaurant_name}
                </span>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${getStatusBadgeClasses(
                    liveOrder.status
                  )}`}
                >
                  {formatStatusLabel(liveOrder.status)}
                </span>
              </div>
              <Link
                href={`/orders/${liveOrder.id}`}
                className="font-semibold text-brand-700 hover:underline"
              >
                Open Tracker →
              </Link>
            </div>
          )}
          {error && (
            <StatusAlert
              variant="error"
              message={error}
              onDismiss={() => setError(null)}
              className="mb-4"
            />
          )}

          {messages.length === 0 ? (
            <div className="mx-auto flex h-full max-w-xl flex-col items-center justify-center text-center">
              <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-50 text-brand-600">
                <Sparkles className="h-7 w-7" aria-hidden="true" />
              </div>
              <h2 className="mt-4 text-xl font-bold text-navy-900">
                What are you craving today?
              </h2>
              <p className="mt-1.5 text-sm text-slate-500">
                Type or speak in English, Hindi, or Hinglish. Genie discovers real menus via MCP,
                enforces your diet and allergens, and always previews before ordering.
              </p>

              {prefs?.favorite_restaurant && (
                <button
                  type="button"
                  onClick={() =>
                    void sendMessage(
                      `Show me the menu from ${prefs.favorite_restaurant!.name}`
                    )
                  }
                  className="mt-4 inline-flex items-center gap-2 rounded-full border border-brand-100 bg-brand-50 px-4 py-1.5 text-xs font-semibold text-brand-600 hover:bg-brand-100/70"
                >
                  Your usual from {prefs.favorite_restaurant.name}?
                </button>
              )}

              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {SUGGESTED_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => void sendMessage(prompt)}
                    className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-left text-xs font-medium text-slate-700 shadow-sm transition hover:border-brand-200 hover:bg-brand-50/40 hover:text-navy-900"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              {messages.map((msg) => {
                const isUser = msg.role === "user";
                const traceOpen = expandedTraces[msg.id] ?? true;
                return (
                  <div
                    key={msg.id}
                    className={`flex ${isUser ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm sm:max-w-[80%] ${
                        isUser
                          ? "bg-navy-900 text-white"
                          : "border border-slate-200/80 bg-white text-slate-800 shadow-sm"
                      }`}
                    >
                      {/* Tool-call activity trace */}
                      {!isUser && msg.toolTrace && msg.toolTrace.length > 0 && (
                        <div className="mb-2.5 rounded-xl border border-slate-200/80 bg-slate-50 p-2.5">
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedTraces((prev) => ({
                                ...prev,
                                [msg.id]: !traceOpen,
                              }))
                            }
                            className="flex w-full items-center justify-between text-[11px] font-semibold text-slate-600"
                          >
                            <span className="inline-flex items-center gap-1.5">
                              <Wrench className="h-3 w-3 text-brand-600" aria-hidden="true" />
                              MCP Tool Activity ({msg.toolTrace.length})
                            </span>
                            {traceOpen ? (
                              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                            ) : (
                              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                            )}
                          </button>

                          {traceOpen && (
                            <ul className="mt-2 space-y-1.5">
                              {msg.toolTrace.map((t, idx) => (
                                <li
                                  key={`${msg.id}-t-${idx}`}
                                  className={`flex items-start gap-1.5 text-[11px] ${
                                    t.is_error ? "text-rose-700" : "text-slate-600"
                                  }`}
                                >
                                  {t.is_error ? (
                                    <AlertCircle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
                                  ) : (
                                    <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" aria-hidden="true" />
                                  )}
                                  <span className="flex-1">
                                    <strong className="font-semibold">{t.label}</strong>:{" "}
                                    {t.summary}
                                  </span>
                                  <span className="shrink-0 font-mono text-[10px] text-slate-400">
                                    {t.latency_ms}ms
                                  </span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}

                      {msg.streaming && !msg.content ? (
                        <div className="flex items-center gap-1 py-1" aria-label="Genie is thinking">
                          <span className="typing-dot-1 h-2 w-2 rounded-full bg-brand-500" />
                          <span className="typing-dot-2 h-2 w-2 rounded-full bg-brand-500" />
                          <span className="typing-dot-3 h-2 w-2 rounded-full bg-brand-500" />
                        </div>
                      ) : (
                        <>
                          <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>
                          {!isUser && !msg.streaming && msg.content && (
                            <MessageSpeakButton
                              ttsSupported={voice.ttsSupported}
                              isSpeakingThis={
                                voice.isSpeaking && voice.speakingMessageId === msg.id
                              }
                              onSpeak={() => voice.speak(msg.content, msg.id)}
                              onStop={voice.stopSpeaking}
                            />
                          )}
                        </>
                      )}
                    </div>
                  </div>
                );
              })}
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendMessage();
          }}
          className="border-t border-slate-200/80 bg-slate-50/70 p-3"
        >
          {voice.voiceError && (
            <StatusAlert
              variant="warning"
              message={voice.voiceError}
              onDismiss={voice.clearVoiceError}
              className="mb-2"
            />
          )}
          <VoiceStatusBanner
            sttSupported={voice.sttSupported}
            voiceState={voice.voiceState}
            locale={voice.locale}
            hasPendingConfirmation={hasPendingConfirmation}
          />
          {voiceDraftNote && voice.voiceState === "idle" && (
            <p className="mb-2 text-[11px] font-medium text-brand-700">
              Voice transcript captured — review it, then press Send.
            </p>
          )}
          <div className="flex items-center gap-2">
            <MicButton
              sttSupported={voice.sttSupported}
              voiceState={voice.voiceState}
              disabled={sending}
              onClick={voice.toggleListening}
            />
            <label htmlFor="genie-input" className="sr-only">
              Message Genie
            </label>
            <input
              id="genie-input"
              type="text"
              value={input}
              onChange={(e) => {
                setInput(e.target.value);
                if (voiceDraftNote) setVoiceDraftNote(false);
              }}
              disabled={sending}
              placeholder={
                voice.locale === "hi-IN"
                  ? "बोलें या लिखें... जैसे 'मुझे 300 के अंदर वेज खाना चाहिए'"
                  : "Type or tap mic... e.g., '300 ke andar spicy veg food chahiye'"
              }
              className="input-field bg-white"
            />
            <button
              type="submit"
              disabled={sending || voice.isListening || !input.trim()}
              className="btn-brand h-10 shrink-0 px-4"
              aria-label="Send message to Genie"
            >
              <Send className="h-4 w-4" aria-hidden="true" />
              <span className="hidden sm:inline">Send</span>
            </button>
          </div>
        </form>
      </section>

      {/* RIGHT PANEL: Live Cart (Desktop) */}
      <aside aria-label="Live cart and order confirmation" className="hidden min-h-0 lg:col-span-4 lg:block">
        <CartPanel
          onOrderPlaced={(orderId) => {
            setTrackedOrderId(orderId);
            setHasPendingConfirmation(false);
          }}
        />
      </aside>

      {/* Mobile Cart Drawer */}
      {mobileCartOpen && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-navy-950/40 backdrop-blur-sm lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Cart drawer"
        >
          <div className="flex h-full w-full max-w-sm flex-col bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
              <span className="text-sm font-bold text-navy-900">Live Cart</span>
              <button
                type="button"
                onClick={() => setMobileCartOpen(false)}
                aria-label="Close cart drawer"
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>
            <div className="min-h-0 flex-1">
              <CartPanel
                compact
                onOrderPlaced={(orderId) => {
                  setMobileCartOpen(false);
                  router.push(`/orders/${orderId}`);
                }}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
