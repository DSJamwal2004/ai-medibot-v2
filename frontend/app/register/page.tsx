"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AuthCard } from "@/components/AuthCard";
import { Alert, Button, Field, inputClass } from "@/components/ui/primitives";
import { passwordProblem } from "@/lib/validation";

export default function RegisterPage() {
  const router = useRouter();
  const { user, setUser } = useAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [accept, setAccept] = useState(false);
  const [touched, setTouched] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (user) router.replace("/chat");
  }, [user, router]);

  const pwError = touched ? passwordProblem(password) : null;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    setError(null);
    if (passwordProblem(password)) return;
    if (!accept) {
      setError("Please confirm you have read the privacy notice and terms.");
      return;
    }
    setLoading(true);
    try {
      const { user } = await api.register({ email, password, full_name: name || undefined, accept_terms: true });
      setUser(user);
      router.replace("/chat");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthCard
      title="Create your account"
      subtitle="Your conversations are private to your account."
      footer={
        <>
          Already have an account?{" "}
          <Link href="/login" className="font-medium text-brand-700 hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name (optional)">
          {(p) => <input {...p} autoComplete="name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />}
        </Field>
        <Field label="Email">
          {(p) => <input {...p} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} className={inputClass} />}
        </Field>
        <Field label="Password" hint="At least 10 characters, with letters and numbers or symbols." error={pwError}>
          {(p) => (
            <input
              {...p}
              type="password"
              autoComplete="new-password"
              required
              value={password}
              onBlur={() => setTouched(true)}
              onChange={(e) => setPassword(e.target.value)}
              className={inputClass}
            />
          )}
        </Field>
        <label className="flex items-start gap-2.5 rounded-lg border border-line bg-canvas p-3 text-xs leading-relaxed text-muted">
          <input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} className="mt-0.5 h-4 w-4 accent-brand-600" />
          <span>
            I have read the{" "}
            <Link href="/privacy" target="_blank" className="font-medium text-brand-700 underline">
              privacy notice and terms
            </Link>
            . I understand MediBot gives general information, not medical advice, and that my messages are stored
            and may be processed by the AI provider configured for this service.
          </span>
        </label>
        {error && <Alert tone="error">{error}</Alert>}
        <Button type="submit" loading={loading} className="w-full">
          Create account
        </Button>
      </form>
    </AuthCard>
  );
}
