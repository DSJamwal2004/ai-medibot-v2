"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowUp, BookOpenCheck, Loader2, Menu, Pill, Stethoscope, Thermometer, Activity } from "lucide-react";
import { api, ApiError, type Conversation, type Message, type ServerStatus } from "@/lib/api";
import { RequireAuth } from "@/lib/auth";
import { AppHeader } from "@/components/AppHeader";
import { ConversationSidebar } from "@/components/chat/ConversationSidebar";
import { AssistantMessage } from "@/components/chat/AssistantMessage";
import { EscalationDialog } from "@/components/chat/EscalationDialog";
import { Alert } from "@/components/ui/primitives";

const STARTERS = [
  { icon: Thermometer, text: "I've had a fever and sore throat for two days. When should I see a doctor?" },
  { icon: Pill, text: "What are the common side effects of metformin?" },
  { icon: Activity, text: "What are the early symptoms of type 2 diabetes?" },
  { icon: BookOpenCheck, text: "How is high blood pressure usually treated?" },
];

interface PendingMessage {
  id: string;
  content: string;
  failed?: string;
}

function ChatScreen() {
  const router = useRouter();
  const params = useSearchParams();
  const activeId = params.get("c") ? Number(params.get("c")) : undefined;

  const [status, setStatus] = useState<ServerStatus | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [messages, setMessages] = useState<Message[]>([]);
  const [threadLoading, setThreadLoading] = useState(false);
  const [threadError, setThreadError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingMessage | null>(null);
  const [input, setInput] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [escalateOpen, setEscalateOpen] = useState(false);
  const [slow, setSlow] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const skipReload = useRef<number | null>(null);

  const emergencyNumber = status?.emergency_number ?? "your local emergency number";

  const loadList = useCallback(async () => {
    try {
      setConversations(await api.conversations());
    } catch {
      /* the thread area reports connectivity problems */
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    api.status().then(setStatus).catch(() => undefined);
    loadList();
  }, [loadList]);

  useEffect(() => {
    setThreadError(null);
    if (!activeId) {
      setMessages([]);
      return;
    }
    if (skipReload.current === activeId) {
      skipReload.current = null;
      return;
    }
    let cancelled = false;
    setThreadLoading(true);
    api
      .conversation(activeId)
      .then((c) => !cancelled && setMessages(c.messages))
      .catch((e: ApiError) => {
        if (cancelled) return;
        setMessages([]);
        setThreadError(e.status === 404 ? "This conversation no longer exists." : e.message);
      })
      .finally(() => !cancelled && setThreadLoading(false));
    return () => {
      cancelled = true;
    };
  }, [activeId]);

  useEffect(() => {
    if (!pending || pending.failed) return;
    const t = setTimeout(() => setSlow(true), 12000);
    return () => {
      clearTimeout(t);
      setSlow(false);
    };
  }, [pending]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, pending]);

  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 180)}px`;
  }, [input]);

  function select(id?: number) {
    setSidebarOpen(false);
    router.push(id ? `/chat?c=${id}` : "/chat");
  }

  async function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || (pending && !pending.failed)) return;
    setInput("");
    setPending({ id: crypto.randomUUID(), content: trimmed });
    try {
      const res = await api.chat(trimmed, activeId);
      setPending(null);
      if (res.conversation_id !== activeId) {
        skipReload.current = res.conversation_id;
        setMessages([res.user_message, res.message]);
        router.replace(`/chat?c=${res.conversation_id}`);
      } else {
        setMessages((prev) => [...prev, res.user_message, res.message]);
      }
      loadList();
    } catch (e) {
      const err = e as ApiError;
      const msg =
        err.status === 429
          ? `You're sending messages quickly. Please wait ${err.retryAfter ?? 30} seconds and try again.`
          : err.message;
      setPending({ id: crypto.randomUUID(), content: trimmed, failed: msg });
    } finally {
      textareaRef.current?.focus();
    }
  }

  const sending = !!pending && !pending.failed;
  const empty = !activeId && messages.length === 0 && !pending;
  const title = activeId ? conversations.find((c) => c.id === activeId)?.title ?? "Conversation" : "New conversation";

  return (
    <div className="flex h-dvh flex-col">
      <AppHeader
        leading={
          <button onClick={() => setSidebarOpen(true)} className="rounded-md p-1.5 text-muted hover:bg-canvas lg:hidden" aria-label="Open conversations">
            <Menu className="h-5 w-5" />
          </button>
        }
      />
      <div className="flex min-h-0 flex-1">
        <ConversationSidebar
          conversations={conversations}
          activeId={activeId}
          loading={listLoading}
          onSelect={select}
          onNew={() => select(undefined)}
          onChanged={(c) => setConversations((prev) => prev.map((p) => (p.id === c.id ? c : p)))}
          onDeleted={(id) => {
            setConversations((prev) => prev.filter((c) => c.id !== id));
            if (id === activeId) select(undefined);
          }}
          open={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
        />

        <main className="flex min-w-0 flex-1 flex-col bg-canvas">
          <div className="flex items-center justify-between gap-3 border-b border-line bg-white px-4 py-2.5">
            <h1 className="truncate text-sm font-medium">{title}</h1>
            <button
              onClick={() => setEscalateOpen(true)}
              disabled={!activeId}
              className="inline-flex flex-shrink-0 items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-xs font-medium text-ink hover:bg-canvas disabled:opacity-50"
              title={activeId ? "Ask a clinician to review this conversation" : "Start a conversation first"}
            >
              <Stethoscope className="h-3.5 w-3.5" aria-hidden />
              <span className="hidden sm:inline">Request clinician review</span>
              <span className="sm:hidden">Clinician</span>
            </button>
          </div>

          <div className="flex-1 overflow-y-auto" aria-live="polite">
            <div className="mx-auto max-w-3xl px-4 py-6">
              {status && !status.ai_generation && (
                <Alert tone="warning" title="AI answers are not enabled on this server" className="mb-5">
                  MediBot will show the most relevant passages from its knowledge base, quoted directly, instead of a
                  written answer.
                </Alert>
              )}
              {threadError && <Alert tone="error" className="mb-5">{threadError}</Alert>}

              {empty ? (
                <div className="pt-6 text-center sm:pt-12">
                  <h2 className="text-2xl font-semibold tracking-tight">How can I help?</h2>
                  <p className="mx-auto mt-2 max-w-md text-sm text-muted">
                    Ask a health question or describe what&apos;s going on. Answers cite NIH and CDC sources where they can.
                  </p>
                  <div className="mx-auto mt-8 grid max-w-2xl gap-2.5 sm:grid-cols-2">
                    {STARTERS.map(({ icon: Icon, text }) => (
                      <button
                        key={text}
                        onClick={() => send(text)}
                        className="flex items-start gap-3 rounded-xl border border-line bg-white p-3.5 text-left text-sm hover:border-brand-200 hover:bg-brand-50/40"
                      >
                        <Icon className="mt-0.5 h-4 w-4 flex-shrink-0 text-brand-600" aria-hidden />
                        {text}
                      </button>
                    ))}
                  </div>
                </div>
              ) : threadLoading ? (
                <p className="flex items-center justify-center gap-2 py-10 text-sm text-muted">
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Loading conversation…
                </p>
              ) : (
                <div className="space-y-5">
                  {messages.map((m) =>
                    m.role === "user" ? (
                      <div key={m.id} className="flex justify-end">
                        <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-brand-600 px-4 py-2.5 text-[15px] text-white">{m.content}</p>
                      </div>
                    ) : (
                      <AssistantMessage key={m.id} message={m} emergencyNumber={emergencyNumber} onEscalate={() => setEscalateOpen(true)} />
                    ),
                  )}
                  {pending && (
                    <>
                      <div className="flex justify-end">
                        <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-brand-600/80 px-4 py-2.5 text-[15px] text-white">{pending.content}</p>
                      </div>
                      {pending.failed ? (
                        <Alert tone="error" title="Your message wasn't answered">
                          {pending.failed}{" "}
                          <button onClick={() => send(pending.content)} className="font-medium underline">
                            Try again
                          </button>
                        </Alert>
                      ) : (
                        <div className="flex items-center gap-2 rounded-2xl border border-line bg-white px-4 py-3 text-sm text-muted" role="status">
                          <Loader2 className="h-4 w-4 animate-spin text-brand-600" aria-hidden />
                          {slow
                            ? "Still working — the server may be waking up after being idle, which can take up to a minute."
                            : "Searching sources and writing an answer…"}
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          </div>

          <div className="border-t border-line bg-white px-4 py-3">
            <form
              className="mx-auto max-w-3xl"
              onSubmit={(e) => {
                e.preventDefault();
                send(input);
              }}
            >
              <div className="flex items-end gap-2 rounded-2xl border border-line bg-white p-2 focus-within:border-brand-500 focus-within:ring-2 focus-within:ring-brand-100">
                <label htmlFor="composer" className="sr-only">
                  Message MediBot
                </label>
                <textarea
                  id="composer"
                  ref={textareaRef}
                  rows={1}
                  value={input}
                  maxLength={4000}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      send(input);
                    }
                  }}
                  placeholder="Ask a health question…"
                  className="max-h-44 flex-1 resize-none bg-transparent px-2 py-1.5 text-[15px] focus:outline-none"
                  disabled={sending}
                />
                <button
                  type="submit"
                  disabled={!input.trim() || sending}
                  className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-xl bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-40"
                  aria-label="Send message"
                >
                  {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-4 w-4" />}
                </button>
              </div>
              <p className="mt-2 text-center text-[11px] text-muted">
                General information only — not a diagnosis. In an emergency call {emergencyNumber}.
              </p>
            </form>
          </div>
        </main>
      </div>
      <EscalationDialog open={escalateOpen} onClose={() => setEscalateOpen(false)} conversationId={activeId} emergencyNumber={emergencyNumber} />
    </div>
  );
}

export default function ChatPage() {
  return (
    <RequireAuth>
      <Suspense>
        <ChatScreen />
      </Suspense>
    </RequireAuth>
  );
}
