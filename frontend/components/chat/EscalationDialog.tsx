"use client";

import { useState } from "react";
import Link from "next/link";
import { api, type Escalation, type EscalationUrgency } from "@/lib/api";
import { Alert, Button, Field, Modal, inputClass } from "@/components/ui/primitives";

export function EscalationDialog({
  open,
  onClose,
  conversationId,
  emergencyNumber,
}: {
  open: boolean;
  onClose: () => void;
  conversationId?: number;
  emergencyNumber: string;
}) {
  const [reason, setReason] = useState("");
  const [urgency, setUrgency] = useState<EscalationUrgency>("routine");
  const [contact, setContact] = useState("");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [created, setCreated] = useState<Escalation | null>(null);

  function close() {
    onClose();
    setTimeout(() => {
      setCreated(null);
      setError(null);
      setReason("");
      setConsent(false);
      setContact("");
      setUrgency("routine");
    }, 200);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!conversationId) return;
    setError(null);
    setLoading(true);
    try {
      setCreated(
        await api.createEscalation({
          conversation_id: conversationId,
          reason,
          urgency,
          contact_preference: contact || undefined,
          consent_to_share: consent,
        }),
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <Modal open={open} onClose={close} title="Request a clinician review">
      {created ? (
        <div className="space-y-4">
          <Alert tone="success" title={`Request #${created.id} received`}>
            {created.notification_status === "sent"
              ? "The clinician team has been notified. "
              : "Your request is in the clinician review queue. "}
            Response times depend on clinician availability and are not guaranteed. You can follow its status under{" "}
            <Link href="/requests" className="font-medium underline">
              Clinician requests
            </Link>
            .
          </Alert>
          <p className="text-xs text-muted">If your symptoms get worse, don&apos;t wait — call {emergencyNumber}.</p>
          <Button onClick={close} className="w-full">
            Done
          </Button>
        </div>
      ) : !conversationId ? (
        <p className="text-sm text-muted">Start a conversation first, then you can ask for it to be reviewed.</p>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <Alert tone="warning">
            This is not an emergency service. If you need urgent help, call {emergencyNumber}.
          </Alert>
          <Field label="What would you like a clinician to look at?">
            {(p) => (
              <textarea {...p} required minLength={5} maxLength={2000} rows={4} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
            )}
          </Field>
          <Field label="How soon do you need a response?">
            {(p) => (
              <select {...p} value={urgency} onChange={(e) => setUrgency(e.target.value as EscalationUrgency)} className={inputClass}>
                <option value="routine">Routine — within a few days</option>
                <option value="soon">Soon — within a day</option>
                <option value="urgent">Urgent — as soon as possible</option>
              </select>
            )}
          </Field>
          <Field label="Preferred contact (optional)" hint="Replies appear in the app. Add a phone number or time if you'd like a call back.">
            {(p) => <input {...p} maxLength={200} value={contact} onChange={(e) => setContact(e.target.value)} className={inputClass} />}
          </Field>
          <label className="flex items-start gap-2.5 text-sm">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5 h-4 w-4 accent-brand-600" required />
            <span>I agree to share this conversation (the most recent 20 messages) with clinicians on this service.</span>
          </label>
          {error && <Alert tone="error">{error}</Alert>}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" loading={loading} disabled={!consent || reason.trim().length < 5}>
              Send request
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
