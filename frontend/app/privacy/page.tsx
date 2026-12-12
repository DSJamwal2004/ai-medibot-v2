"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type ServerStatus } from "@/lib/api";
import { Logo } from "@/components/AppHeader";

export default function PrivacyPage() {
  const [status, setStatus] = useState<ServerStatus | null>(null);
  useEffect(() => {
    api.status().then(setStatus).catch(() => undefined);
  }, []);

  return (
    <div className="min-h-screen bg-white">
      <header className="mx-auto max-w-3xl px-5 py-5">
        <Link href="/" aria-label="MediBot home">
          <Logo />
        </Link>
      </header>
      <main className="mx-auto max-w-3xl space-y-8 px-5 pb-16 text-sm leading-relaxed text-ink">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Privacy notice &amp; terms</h1>
          <p className="mt-2 text-muted">
            This notice describes how this MediBot installation handles data. The service operator is responsible for
            completing it with their identity, contact details and the legal basis that applies in their jurisdiction.
          </p>
        </div>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold">What MediBot is — and is not</h2>
          <p>
            MediBot is an AI assistant that provides general health information drawn from public NIH and CDC
            articles. It is not a doctor, does not diagnose or prescribe, may be wrong or out of date, and must not be
            used for emergencies. Always consult a qualified professional about your own health.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold">What we store</h2>
          <ul className="list-disc space-y-1 pl-5">
            <li>Account: email, optional name, a salted password hash, role, consent time and last sign-in.</li>
            <li>Conversations: your messages and MediBot&apos;s replies, with the sources used, so you can revisit them.</li>
            <li>Clinician-review requests: your reason, urgency, contact preference and a copy of the recent conversation you agreed to share.</li>
            <li>Security audit records (e.g. sign-ins, deletions). These never contain message text; IP addresses are stored only as keyed hashes.</li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold">Who can see it</h2>
          <ul className="list-disc space-y-1 pl-5">
            <li>Only you can see your conversations in the app.</li>
            <li>Clinicians on this service can see a conversation only after you request a clinician review and consent to share it.</li>
            <li>
              AI processing:{" "}
              {status === null
                ? "loading the current configuration…"
                : status.ai_generation
                  ? `your messages and the relevant conversation context are sent to the AI provider configured by the operator (${status.provider}) to generate answers. Their own data-handling terms apply.`
                  : "no external AI provider is configured on this server at the moment; messages are not sent to any AI company."}
            </li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold">Your choices</h2>
          <ul className="list-disc space-y-1 pl-5">
            <li>Delete any conversation at any time (Chat → conversation menu).</li>
            <li>Delete your account and all associated conversations and requests permanently (Settings → Delete account).</li>
            <li>Sign out of all devices (Settings).</li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold">Knowledge sources</h2>
          <p>
            MedQuAD — Ben Abacha A. &amp; Demner-Fushman D., &quot;A question-entailment approach to question
            answering&quot;, BMC Bioinformatics 2019, licensed CC BY 4.0. Content originates from websites of the U.S.
            National Institutes of Health and CDC and was collected around 2017–2019; check the linked pages for
            current information.
          </p>
        </section>
      </main>
    </div>
  );
}
