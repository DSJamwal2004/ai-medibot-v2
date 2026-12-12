"use client";

import { useCallback, useEffect, useState } from "react";
import clsx from "clsx";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Inbox } from "lucide-react";
import { api, type EscalationReview, type EscalationStatus } from "@/lib/api";
import { RequireAuth } from "@/lib/auth";
import { PageShell } from "@/components/AppHeader";
import { Alert, Button, EmptyState, Field, Spinner, formatDate, inputClass } from "@/components/ui/primitives";
import { STATUS_LABEL, StatusBadge, UrgencyBadge, eventLabel } from "@/components/EscalationStatus";

const FILTERS: (EscalationStatus | "")[] = ["", "requested", "in_review", "responded", "closed", "cancelled"];
const NEXT: Record<EscalationStatus, EscalationStatus[]> = {
  requested: ["in_review", "closed"],
  in_review: ["closed"],
  responded: ["in_review", "closed"],
  closed: [],
  cancelled: [],
};

function Detail({ id, onUpdated }: { id: number; onUpdated: (e: EscalationReview) => void }) {
  const [item, setItem] = useState<EscalationReview | null>(null);
  const [response, setResponse] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setItem(null);
    setError(null);
    api.reviewDetail(id).then((e) => {
      setItem(e);
      setResponse(e.clinician_response ?? "");
    }).catch((e) => setError(e.message));
  }, [id]);

  async function update(d: Parameters<typeof api.reviewUpdate>[1]) {
    setBusy(true);
    setError(null);
    try {
      const e = await api.reviewUpdate(id, d);
      setItem(e);
      setNote("");
      onUpdated(e);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (error && !item) return <Alert tone="error">{error}</Alert>;
  if (!item) return <Spinner />;
  const open = item.status !== "closed" && item.status !== "cancelled";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">Request #{item.id}</h2>
        <StatusBadge status={item.status} />
        <UrgencyBadge urgency={item.urgency} />
      </div>
      <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[9rem_1fr]">
        <dt className="text-muted">Patient</dt>
        <dd>{item.user_name ? `${item.user_name} · ` : ""}{item.user_email}</dd>
        <dt className="text-muted">Submitted</dt>
        <dd>{formatDate(item.created_at)}</dd>
        <dt className="text-muted">Contact preference</dt>
        <dd>{item.contact_preference || "In-app reply"}</dd>
        <dt className="text-muted">Assigned to</dt>
        <dd>{item.assigned_to_email ?? "Unassigned"}</dd>
      </dl>
      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Reason</p>
        <p className="mt-1 whitespace-pre-wrap text-sm">{item.reason}</p>
      </div>

      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Shared conversation</p>
        <div className="mt-2 max-h-80 space-y-2 overflow-y-auto rounded-lg border border-line bg-canvas p-3">
          {(item.context_snapshot ?? []).map((m, i) => (
            <div key={i} className={clsx("rounded-lg p-2.5 text-sm", m.role === "user" ? "bg-white" : "bg-brand-50/60")}>
              <p className="mb-0.5 text-[11px] font-semibold uppercase text-muted">
                {m.role === "user" ? "Patient" : "MediBot"}
                {m.risk_level && m.role === "assistant" ? ` · risk ${m.risk_level}` : ""}
              </p>
              {m.role === "user" ? (
                <p className="whitespace-pre-wrap">{m.content}</p>
              ) : (
                <div className="prose-answer">
                  <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ img: () => null, a: ({ children }) => <>{children}</> }}>
                    {m.content}
                  </ReactMarkdown>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {error && <Alert tone="error">{error}</Alert>}

      {open && (
        <div className="space-y-4 rounded-xl border border-line p-4">
          {!item.assigned_to_email && (
            <Button variant="secondary" size="sm" loading={busy} onClick={() => update({ assign_to_me: true, status: item.status === "requested" ? "in_review" : undefined })}>
              Assign to me and start review
            </Button>
          )}
          <Field label="Response to the patient" hint="Visible to the patient in their Clinician requests page.">
            {(p) => <textarea {...p} rows={4} maxLength={8000} value={response} onChange={(e) => setResponse(e.target.value)} className={inputClass} />}
          </Field>
          <Button size="sm" loading={busy} disabled={!response.trim()} onClick={() => update({ clinician_response: response })}>
            Send response
          </Button>
          <Field label="Internal note" hint="Only visible to clinicians and admins.">
            {(p) => <input {...p} maxLength={4000} value={note} onChange={(e) => setNote(e.target.value)} className={inputClass} />}
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" disabled={!note.trim() || busy} onClick={() => update({ note })}>
              Add note
            </Button>
            {NEXT[item.status].map((s) => (
              <Button key={s} size="sm" variant="secondary" loading={busy} onClick={() => update({ status: s, note: note || undefined })}>
                Mark {STATUS_LABEL[s].toLowerCase()}
              </Button>
            ))}
          </div>
        </div>
      )}

      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">History</p>
        <ol className="mt-2 space-y-1.5 border-l border-line pl-4 text-xs">
          {item.events.map((ev) => (
            <li key={ev.id}>
              <span>{eventLabel(ev)}</span>
              {ev.actor_role && <span className="text-muted"> · {ev.actor_role}</span>}
              <span className="text-muted"> · {formatDate(ev.created_at)}</span>
              {ev.note && <p className="mt-0.5 whitespace-pre-wrap text-muted">“{ev.note}”</p>}
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

function Queue() {
  const [filter, setFilter] = useState<EscalationStatus | "">("");
  const [items, setItems] = useState<EscalationReview[] | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    api.reviewQueue(filter || undefined).then(setItems).catch((e) => setError(e.message));
  }, [filter]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <PageShell title="Review queue" description="Clinician-review requests from users. Open requests are listed first, most urgent at the top.">
      <div className="mb-4 flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">
        {FILTERS.map((f) => (
          <button
            key={f || "all"}
            onClick={() => setFilter(f)}
            aria-pressed={filter === f}
            className={clsx("rounded-full border px-3 py-1 text-xs", filter === f ? "border-brand-600 bg-brand-600 text-white" : "border-line bg-white hover:bg-canvas")}
          >
            {f ? STATUS_LABEL[f] : "All"}
          </button>
        ))}
      </div>
      {error && <Alert tone="error" className="mb-4">{error}</Alert>}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,20rem)_1fr]">
        <div className="rounded-2xl border border-line bg-white">
          {items === null ? (
            <div className="p-4"><Spinner /></div>
          ) : items.length === 0 ? (
            <EmptyState icon={Inbox} title="Nothing here" />
          ) : (
            <ul className="divide-y divide-line">
              {items.map((e) => (
                <li key={e.id}>
                  <button onClick={() => setSelected(e.id)} className={clsx("w-full p-3.5 text-left hover:bg-canvas", selected === e.id && "bg-brand-50")}>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium">#{e.id}</span>
                      <StatusBadge status={e.status} />
                      <UrgencyBadge urgency={e.urgency} />
                    </div>
                    <p className="mt-1 line-clamp-2 text-xs text-muted">{e.reason}</p>
                    <p className="mt-1 text-[11px] text-muted">{formatDate(e.created_at)}</p>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="rounded-2xl border border-line bg-white p-5">
          {selected ? (
            <Detail id={selected} onUpdated={(u) => setItems((prev) => prev?.map((p) => (p.id === u.id ? u : p)) ?? null)} />
          ) : (
            <EmptyState icon={Inbox} title="Select a request to review" />
          )}
        </div>
      </div>
    </PageShell>
  );
}

export default function ClinicianPage() {
  return (
    <RequireAuth roles={["clinician", "admin"]}>
      <Queue />
    </RequireAuth>
  );
}
