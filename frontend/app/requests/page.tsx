"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Stethoscope } from "lucide-react";
import { api, type Escalation } from "@/lib/api";
import { RequireAuth } from "@/lib/auth";
import { PageShell } from "@/components/AppHeader";
import { Alert, Button, EmptyState, FullPageSpinner, formatDate } from "@/components/ui/primitives";
import { StatusBadge, UrgencyBadge, eventLabel } from "@/components/EscalationStatus";

function Requests() {
  const [items, setItems] = useState<Escalation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  useEffect(() => {
    api.myEscalations().then(setItems).catch((e) => setError(e.message));
  }, []);

  async function cancel(id: number) {
    setBusy(id);
    try {
      const updated = await api.cancelEscalation(id);
      setItems((prev) => prev?.map((e) => (e.id === id ? updated : e)) ?? null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <PageShell title="Clinician requests" description="Requests you've made for a clinician to review a conversation.">
      {error && <Alert tone="error" className="mb-4">{error}</Alert>}
      {items === null && !error ? (
        <FullPageSpinner />
      ) : items && items.length === 0 ? (
        <div className="rounded-2xl border border-line bg-white">
          <EmptyState icon={Stethoscope} title="No requests yet">
            Open a conversation and choose <strong>Request clinician review</strong>.
          </EmptyState>
        </div>
      ) : (
        <ul className="space-y-4">
          {items?.map((e) => (
            <li key={e.id} className="rounded-2xl border border-line bg-white p-5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">Request #{e.id}</span>
                <StatusBadge status={e.status} />
                <UrgencyBadge urgency={e.urgency} />
                <span className="ml-auto text-xs text-muted">{formatDate(e.created_at)}</span>
              </div>
              <p className="mt-3 whitespace-pre-wrap text-sm">{e.reason}</p>
              {e.clinician_response && (
                <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3.5 text-sm">
                  <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-emerald-800">Clinician response</p>
                  <p className="whitespace-pre-wrap text-emerald-950">{e.clinician_response}</p>
                </div>
              )}
              <details className="mt-4 text-sm">
                <summary className="cursor-pointer text-muted">Timeline</summary>
                <ol className="mt-2 space-y-1.5 border-l border-line pl-4">
                  {e.events.map((ev) => (
                    <li key={ev.id} className="text-xs">
                      <span className="text-ink">{eventLabel(ev)}</span> <span className="text-muted">· {formatDate(ev.created_at)}</span>
                    </li>
                  ))}
                </ol>
              </details>
              <div className="mt-4 flex flex-wrap gap-2">
                {e.conversation_id && (
                  <Link href={`/chat?c=${e.conversation_id}`} className="rounded-lg border border-line px-3 py-1.5 text-sm hover:bg-canvas">
                    Open conversation
                  </Link>
                )}
                {(e.status === "requested" || e.status === "in_review") && (
                  <Button variant="secondary" size="sm" loading={busy === e.id} onClick={() => cancel(e.id)}>
                    Cancel request
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </PageShell>
  );
}

export default function RequestsPage() {
  return (
    <RequireAuth>
      <Requests />
    </RequireAuth>
  );
}
