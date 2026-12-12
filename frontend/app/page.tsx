"use client";

import Link from "next/link";
import { BookOpenCheck, MessageSquareHeart, ShieldAlert, Stethoscope } from "lucide-react";
import { Logo } from "@/components/AppHeader";
import { useAuth } from "@/lib/auth";

const FEATURES = [
  {
    icon: BookOpenCheck,
    title: "Answers with sources",
    text: "Responses are grounded in about 5,500 NIH and CDC health articles (MedQuAD). Every cited statement links to its source, and MediBot says so when the sources don't cover your question.",
  },
  {
    icon: ShieldAlert,
    title: "Safety first",
    text: "Messages describing possible emergencies are recognised by rules that run before any AI, and you are directed to emergency services straight away.",
  },
  {
    icon: Stethoscope,
    title: "Ask for a clinician",
    text: "You can request that a clinician on this service reviews a conversation and track the status of your request. Response times depend on the service operator.",
  },
  {
    icon: MessageSquareHeart,
    title: "Remembers the conversation",
    text: "Follow-up questions use the context of the current conversation only. You can rename, revisit or permanently delete conversations at any time.",
  },
];

export default function Landing() {
  const { user } = useAuth();
  return (
    <div className="min-h-screen bg-white">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5">
        <Logo />
        <nav className="flex items-center gap-2 text-sm">
          {user ? (
            <Link href="/chat" className="rounded-lg bg-brand-600 px-4 py-2 font-medium text-white hover:bg-brand-700">
              Open MediBot
            </Link>
          ) : (
            <>
              <Link href="/login" className="rounded-lg px-3 py-2 text-muted hover:text-ink">
                Sign in
              </Link>
              <Link href="/register" className="rounded-lg bg-brand-600 px-4 py-2 font-medium text-white hover:bg-brand-700">
                Create account
              </Link>
            </>
          )}
        </nav>
      </header>

      <main>
        <section className="mx-auto max-w-6xl px-5 pb-16 pt-10 sm:pt-16">
          <div className="max-w-3xl">
            <p className="mb-4 inline-flex items-center rounded-full bg-brand-50 px-3 py-1 text-xs font-medium text-brand-700">
              Health information assistant · not a doctor
            </p>
            <h1 className="text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
              Clear health information, with the sources to back it up.
            </h1>
            <p className="mt-5 max-w-2xl text-lg leading-relaxed text-muted">
              Ask about symptoms, conditions, tests and treatments. MediBot explains what trusted public-health sources
              say, helps you think about when to seek care, and can hand your conversation to a clinician for review.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link
                href={user ? "/chat" : "/register"}
                className="rounded-lg bg-brand-600 px-5 py-3 text-sm font-medium text-white hover:bg-brand-700"
              >
                {user ? "Continue to chat" : "Get started — it's free"}
              </Link>
              <Link href="/privacy" className="rounded-lg border border-line px-5 py-3 text-sm font-medium hover:bg-canvas">
                How your data is handled
              </Link>
            </div>
          </div>
        </section>

        <section className="border-y border-line bg-canvas">
          <div className="mx-auto grid max-w-6xl gap-5 px-5 py-14 sm:grid-cols-2">
            {FEATURES.map(({ icon: Icon, title, text }) => (
              <div key={title} className="rounded-2xl border border-line bg-white p-6">
                <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-brand-50 text-brand-600">
                  <Icon className="h-5 w-5" aria-hidden />
                </div>
                <h2 className="font-semibold">{title}</h2>
                <p className="mt-1.5 text-sm leading-relaxed text-muted">{text}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-5 py-12">
          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm leading-relaxed text-amber-950">
            <h2 className="mb-1 font-semibold">Important</h2>
            MediBot provides general information for education. It does not diagnose, prescribe or replace a
            healthcare professional, and it is not monitored in real time. <strong>If you think you are having a
            medical emergency, call your local emergency number immediately.</strong>
          </div>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-6 text-xs text-muted">
          <span>Knowledge base: MedQuAD (Ben Abacha &amp; Demner-Fushman, 2019, CC BY 4.0) from NIH &amp; CDC websites.</span>
          <Link href="/privacy" className="hover:text-ink">
            Privacy &amp; terms
          </Link>
        </div>
      </footer>
    </div>
  );
}
