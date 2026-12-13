"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import clsx from "clsx";
import { AlertTriangle, BookOpen, ChevronDown, ExternalLink, Info, PhoneCall, Stethoscope } from "lucide-react";
import type { AssistantMeta, Message } from "@/lib/api";
import { Badge } from "@/components/ui/primitives";
import { sourceLinkLabel } from "@/lib/sourceLinks";

/** Turn [n] markers into links to the matching source entry; markers without a source are left as text. */
function linkCitations(text: string, msgId: number, valid: Set<number>) {
  return text.replace(/\[(\d{1,2})\]/g, (m, n) => (valid.has(Number(n)) ? `[${n}](#src-${msgId}-${n})` : m));
}

function Markdown({ text, msgId, valid }: { text: string; msgId: number; valid: Set<number> }) {
  return (
    <div className="prose-answer text-[15px]">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => {
            if (href?.startsWith(`#src-${msgId}-`)) {
              return (
                <a
                  href={href}
                  className="mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded bg-brand-50 px-1 align-text-top text-[11px] font-semibold text-brand-700 no-underline ring-1 ring-brand-200 hover:bg-brand-100"
                  aria-label={`Source ${children}`}
                >
                  {children}
                </a>
              );
            }
            const safe = href && /^https?:\/\//.test(href) ? href : undefined;
            return (
              <a href={safe} target="_blank" rel="noopener noreferrer nofollow">
                {children}
              </a>
            );
          },
          img: () => null, // never load remote images from model output
        }}
      >
        {linkCitations(text, msgId, valid)}
      </ReactMarkdown>
    </div>
  );
}

function RiskNote({ meta, emergencyNumber }: { meta: AssistantMeta; emergencyNumber: string }) {
  if (meta.mode === "emergency") {
    return (
      <div className="mb-3 flex items-center gap-2 rounded-lg bg-red-600 px-3 py-2 text-sm font-medium text-white">
        <PhoneCall className="h-4 w-4" aria-hidden />
        Call {emergencyNumber} or go to the nearest emergency department now.
      </div>
    );
  }
  if (meta.risk_level === "high") {
    return (
      <div className="mb-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-900">
        <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0" aria-hidden />
        What you describe may need prompt medical attention. Contact a doctor or urgent care today; call {emergencyNumber} if it gets worse.
      </div>
    );
  }
  if (meta.risk_level === "medium") {
    return (
      <div className="mb-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
        <Info className="mt-0.5 h-4 w-4 flex-shrink-0" aria-hidden />
        Consider speaking with a healthcare professional about this in the next day or two.
      </div>
    );
  }
  return null;
}

function SourceList({ meta, msgId }: { meta: AssistantMeta; msgId: number }) {
  const [open, setOpen] = useState(true);
  if (!meta.sources.length) return null;
  return (
    <div className="mt-4 border-t border-line pt-3">
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted hover:text-ink"
        aria-expanded={open}
      >
        <BookOpen className="h-3.5 w-3.5" aria-hidden />
        Sources ({meta.sources.length})
        <ChevronDown className={clsx("h-3.5 w-3.5 transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <ol className="mt-2 space-y-2">
          {meta.sources.map((s) => (
            <li key={s.number} id={`src-${msgId}-${s.number}`} className="scroll-mt-24 rounded-lg border border-line bg-canvas p-3 target:ring-2 target:ring-brand-200">
              <div className="flex items-start gap-2">
                <span className="mt-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded bg-white px-1 text-[11px] font-semibold text-brand-700 ring-1 ring-brand-200">
                  {s.number}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium leading-snug">{s.title}</p>
                  <p className="text-xs text-muted">{s.source_name}</p>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-600">{s.excerpt}</p>
                  {s.url && (
                    <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline">
                      {sourceLinkLabel(s.url)} <ExternalLink className="h-3 w-3" aria-hidden />
                      <span className="sr-only">(opens in a new tab)</span>
                    </a>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

export function AssistantMessage({
  message,
  emergencyNumber,
  onEscalate,
}: {
  message: Message;
  emergencyNumber: string;
  onEscalate?: () => void;
}) {
  const meta = message.meta;
  const valid = new Set((meta?.sources ?? []).map((s) => s.number));
  return (
    <article className="rounded-2xl border border-line bg-white p-4 shadow-sm sm:p-5" aria-label="MediBot reply">
      {meta && <RiskNote meta={meta} emergencyNumber={emergencyNumber} />}
      <Markdown text={message.content} msgId={message.id} valid={valid} />
      {meta?.notice && (
        <p className="mt-3 flex items-start gap-1.5 text-xs text-muted">
          <Info className="mt-0.5 h-3.5 w-3.5 flex-shrink-0" aria-hidden />
          {meta.notice}
        </p>
      )}
      {meta && <SourceList meta={meta} msgId={message.id} />}
      {meta && (
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3 text-xs text-muted">
          {meta.mode === "generated" && (meta.grounded ? <Badge tone="brand">Grounded in sources</Badge> : <Badge>General information</Badge>)}
          {meta.mode === "extractive" && <Badge tone="warning">Quoted from knowledge base · AI unavailable</Badge>}
          {meta.mode === "emergency" && <Badge tone="danger">Emergency guidance</Badge>}
          {meta.mode === "unavailable" && <Badge tone="warning">Service degraded</Badge>}
          {meta.suggest_escalation && onEscalate && (
            <button onClick={onEscalate} className="ml-auto inline-flex items-center gap-1 rounded-md px-2 py-1 font-medium text-brand-700 hover:bg-brand-50">
              <Stethoscope className="h-3.5 w-3.5" aria-hidden />
              Request clinician review
            </button>
          )}
        </div>
      )}
    </article>
  );
}
