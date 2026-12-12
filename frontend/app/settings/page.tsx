"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { RequireAuth, useAuth } from "@/lib/auth";
import { passwordProblem } from "@/lib/validation";
import { PageShell } from "@/components/AppHeader";
import { Alert, Button, Field, Modal, inputClass } from "@/components/ui/primitives";

function Section({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-white p-5 sm:p-6">
      <h2 className="font-semibold">{title}</h2>
      {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Settings() {
  const { user, setUser } = useAuth();
  const router = useRouter();
  const [name, setName] = useState(user?.full_name ?? "");
  const [profileMsg, setProfileMsg] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [pwMsg, setPwMsg] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePw, setDeletePw] = useState("");
  const [deleteErr, setDeleteErr] = useState<string | null>(null);

  async function run(key: string, fn: () => Promise<void>) {
    setBusy(key);
    try {
      await fn();
    } finally {
      setBusy(null);
    }
  }

  return (
    <PageShell title="Settings">
      <div className="space-y-5">
        <Section title="Profile" description={`Signed in as ${user?.email} · role: ${user?.role}`}>
          <form
            className="flex max-w-md flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              run("profile", async () => {
                try {
                  setUser(await api.updateProfile(name));
                  setProfileMsg({ tone: "success", text: "Profile saved." });
                } catch (err) {
                  setProfileMsg({ tone: "error", text: (err as Error).message });
                }
              });
            }}
          >
            <Field label="Name">{(p) => <input {...p} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />}</Field>
            {profileMsg && <Alert tone={profileMsg.tone}>{profileMsg.text}</Alert>}
            <Button type="submit" loading={busy === "profile"} className="self-start">
              Save
            </Button>
          </form>
        </Section>

        <Section title="Change password" description="Changing your password signs you out on every other device.">
          <form
            className="flex max-w-md flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              const problem = passwordProblem(next);
              if (problem) return setPwMsg({ tone: "error", text: problem });
              run("pw", async () => {
                try {
                  await api.changePassword(cur, next);
                  setCur("");
                  setNext("");
                  setPwMsg({ tone: "success", text: "Password changed. Other sessions have been signed out." });
                } catch (err) {
                  setPwMsg({ tone: "error", text: (err as Error).message });
                }
              });
            }}
          >
            <Field label="Current password">
              {(p) => <input {...p} type="password" autoComplete="current-password" required value={cur} onChange={(e) => setCur(e.target.value)} className={inputClass} />}
            </Field>
            <Field label="New password" hint="At least 10 characters, with letters and numbers or symbols.">
              {(p) => <input {...p} type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} className={inputClass} />}
            </Field>
            {pwMsg && <Alert tone={pwMsg.tone}>{pwMsg.text}</Alert>}
            <Button type="submit" loading={busy === "pw"} className="self-start">
              Change password
            </Button>
          </form>
        </Section>

        <Section title="Sessions" description="Sign out of MediBot on all devices, including this one.">
          <Button
            variant="secondary"
            loading={busy === "all"}
            onClick={() =>
              run("all", async () => {
                await api.logoutAll().catch(() => undefined);
                setUser(null);
                router.replace("/login");
              })
            }
          >
            Sign out everywhere
          </Button>
        </Section>

        <Section title="Delete account" description="Permanently deletes your account, all conversations and all clinician requests. This cannot be undone.">
          <Button variant="danger" onClick={() => setDeleteOpen(true)}>
            Delete my account
          </Button>
        </Section>
      </div>

      <Modal open={deleteOpen} onClose={() => setDeleteOpen(false)} title="Delete your account?">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            run("delete", async () => {
              try {
                await api.deleteAccount(deletePw);
                setUser(null);
                router.replace("/");
              } catch (err) {
                setDeleteErr((err as Error).message);
              }
            });
          }}
        >
          <p className="text-sm text-muted">Everything associated with {user?.email} will be permanently removed. Enter your password to confirm.</p>
          <Field label="Password">
            {(p) => <input {...p} type="password" autoComplete="current-password" required value={deletePw} onChange={(e) => setDeletePw(e.target.value)} className={inputClass} />}
          </Field>
          {deleteErr && <Alert tone="error">{deleteErr}</Alert>}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" loading={busy === "delete"}>
              Permanently delete
            </Button>
          </div>
        </form>
      </Modal>
    </PageShell>
  );
}

export default function SettingsPage() {
  return (
    <RequireAuth>
      <Settings />
    </RequireAuth>
  );
}
