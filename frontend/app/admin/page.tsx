"use client";

import { useCallback, useEffect, useState } from "react";
import clsx from "clsx";
import { ExternalLink, Trash2, Upload } from "lucide-react";
import { api, type AdminUser, type AuditEvent, type DocumentSource, type Role } from "@/lib/api";
import { RequireAuth, useAuth } from "@/lib/auth";
import { PageShell } from "@/components/AppHeader";
import { Alert, Badge, Button, Field, Modal, Spinner, formatDate, inputClass } from "@/components/ui/primitives";
import { sourceLinkLabel } from "@/lib/sourceLinks";

function Knowledge() {
  const [stats, setStats] = useState<{ sources: number; chunks: number; by_kind: Record<string, number> } | null>(null);
  const [docs, setDocs] = useState<{ total: number; items: DocumentSource[] } | null>(null);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [offset, setOffset] = useState(0);
  const [msg, setMsg] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [toDelete, setToDelete] = useState<DocumentSource | null>(null);

  const load = useCallback(() => {
    api.knowledgeStats().then(setStats).catch(() => undefined);
    api.documents({ q, kind, offset, limit: 20 }).then(setDocs).catch((e) => setMsg({ tone: "error", text: e.message }));
  }, [q, kind, offset]);

  useEffect(() => {
    load();
  }, [load]);

  async function upload(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    setUploading(true);
    setMsg(null);
    try {
      const src = await api.uploadDocument(new FormData(form));
      setMsg({ tone: "success", text: `Indexed "${src.title}" (${src.chunk_count} chunks).` });
      form.reset();
      load();
    } catch (err) {
      setMsg({ tone: "error", text: (err as Error).message });
    } finally {
      setUploading(false);
    }
  }

  async function remove() {
    if (!toDelete) return;
    try {
      await api.deleteDocument(toDelete.id);
      setToDelete(null);
      load();
    } catch (err) {
      setMsg({ tone: "error", text: (err as Error).message });
    }
  }

  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-3">
        {[
          ["Documents", stats?.sources],
          ["Indexed chunks", stats?.chunks],
          ["Uploaded documents", stats?.by_kind.upload ?? 0],
        ].map(([label, v]) => (
          <div key={label as string} className="rounded-2xl border border-line bg-white p-4">
            <p className="text-xs text-muted">{label}</p>
            <p className="mt-1 text-2xl font-semibold tabular-nums">{v ?? "—"}</p>
          </div>
        ))}
      </div>

      <form onSubmit={upload} className="space-y-3 rounded-2xl border border-line bg-white p-5">
        <h2 className="font-semibold">Add a document</h2>
        <p className="text-sm text-muted">PDF, TXT or Markdown up to 10 MB with selectable text. Only add material you have the right to use, from a source you can name.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Title">{(p) => <input {...p} name="title" required minLength={3} maxLength={500} className={inputClass} />}</Field>
          <Field label="Source / publisher">{(p) => <input {...p} name="source_name" required minLength={2} maxLength={200} className={inputClass} />}</Field>
          <Field label="Original URL (optional)">{(p) => <input {...p} name="url" type="url" maxLength={1000} className={inputClass} />}</Field>
          <Field label="Licence (optional)">{(p) => <input {...p} name="license" maxLength={200} className={inputClass} />}</Field>
        </div>
        <Field label="File">{(p) => <input {...p} name="file" type="file" required accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown" className="block text-sm" />}</Field>
        {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
        <Button type="submit" loading={uploading}>
          <Upload className="h-4 w-4" aria-hidden /> Upload and index
        </Button>
      </form>

      <div className="rounded-2xl border border-line bg-white">
        <div className="flex flex-wrap gap-2 border-b border-line p-3">
          <input aria-label="Search documents" placeholder="Search titles" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }} className={clsx(inputClass, "max-w-xs py-2")} />
          <select aria-label="Filter by type" value={kind} onChange={(e) => { setKind(e.target.value); setOffset(0); }} className={clsx(inputClass, "w-auto py-2")}>
            <option value="">All types</option>
            <option value="medquad">MedQuAD</option>
            <option value="upload">Uploaded</option>
          </select>
        </div>
        {!docs ? (
          <div className="p-4"><Spinner /></div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-muted">
                  <tr>
                    <th className="px-4 py-2 font-medium">Title</th>
                    <th className="px-4 py-2 font-medium">Source</th>
                    <th className="px-4 py-2 font-medium">Type</th>
                    <th className="px-4 py-2 font-medium">Chunks</th>
                    <th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {docs.items.map((d) => (
                    <tr key={d.id}>
                      <td className="px-4 py-2.5">
                        {d.url ? (
                          <a href={d.url} target="_blank" rel="noopener noreferrer" title={sourceLinkLabel(d.url)} className="inline-flex items-center gap-1 hover:underline">
                            {d.title} <ExternalLink className="h-3 w-3 text-muted" aria-hidden />
                          </a>
                        ) : (
                          d.title
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-muted">{d.source_name}</td>
                      <td className="px-4 py-2.5"><Badge tone={d.kind === "upload" ? "brand" : "neutral"}>{d.kind}</Badge></td>
                      <td className="px-4 py-2.5 tabular-nums">{d.chunk_count}</td>
                      <td className="px-4 py-2.5 text-right">
                        <button onClick={() => setToDelete(d)} className="rounded p-1.5 text-muted hover:bg-red-50 hover:text-red-700" aria-label={`Delete ${d.title}`}>
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex items-center justify-between border-t border-line p-3 text-xs text-muted">
              <span>{docs.total === 0 ? "No documents" : `${offset + 1}–${Math.min(offset + 20, docs.total)} of ${docs.total}`}</span>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>Previous</Button>
                <Button size="sm" variant="secondary" disabled={offset + 20 >= docs.total} onClick={() => setOffset(offset + 20)}>Next</Button>
              </div>
            </div>
          </>
        )}
      </div>
      <Modal open={!!toDelete} onClose={() => setToDelete(null)} title="Remove document?">
        <p className="text-sm text-muted">&ldquo;{toDelete?.title}&rdquo; and its {toDelete?.chunk_count} indexed chunks will be removed from the knowledge base.</p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setToDelete(null)}>Cancel</Button>
          <Button variant="danger" onClick={remove}>Remove</Button>
        </div>
      </Modal>
    </div>
  );
}

function Users() {
  const { user: me } = useAuth();
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => api.users(q || undefined).then(setUsers).catch((e) => setError(e.message)), 250);
    return () => clearTimeout(t);
  }, [q]);

  async function setRole(u: AdminUser, role: Role) {
    try {
      const updated = await api.setRole(u.id, role);
      setUsers((prev) => prev?.map((p) => (p.id === u.id ? updated : p)) ?? null);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="rounded-2xl border border-line bg-white">
      <div className="border-b border-line p-3">
        <input aria-label="Search users" placeholder="Search by email" value={q} onChange={(e) => setQ(e.target.value)} className={clsx(inputClass, "max-w-xs py-2")} />
      </div>
      {error && <Alert tone="error" className="m-3">{error}</Alert>}
      {!users ? (
        <div className="p-4"><Spinner /></div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-muted">
              <tr>
                <th className="px-4 py-2 font-medium">Email</th>
                <th className="px-4 py-2 font-medium">Joined</th>
                <th className="px-4 py-2 font-medium">Last sign-in</th>
                <th className="px-4 py-2 font-medium">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="px-4 py-2.5">{u.email}{u.full_name ? <span className="text-muted"> · {u.full_name}</span> : null}</td>
                  <td className="px-4 py-2.5 text-muted">{formatDate(u.created_at)}</td>
                  <td className="px-4 py-2.5 text-muted">{u.last_login_at ? formatDate(u.last_login_at) : "—"}</td>
                  <td className="px-4 py-2.5">
                    <select
                      aria-label={`Role for ${u.email}`}
                      value={u.role}
                      disabled={u.id === me?.id}
                      onChange={(e) => setRole(u, e.target.value as Role)}
                      className={clsx(inputClass, "w-auto py-1.5")}
                    >
                      <option value="user">user</option>
                      <option value="clinician">clinician</option>
                      <option value="admin">admin</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Audit() {
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.audit().then(setEvents).catch((e) => setError(e.message));
  }, []);
  if (error) return <Alert tone="error">{error}</Alert>;
  if (!events) return <Spinner />;
  return (
    <div className="overflow-x-auto rounded-2xl border border-line bg-white">
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-muted">
          <tr>
            <th className="px-4 py-2 font-medium">Time</th>
            <th className="px-4 py-2 font-medium">Action</th>
            <th className="px-4 py-2 font-medium">Actor</th>
            <th className="px-4 py-2 font-medium">Resource</th>
            <th className="px-4 py-2 font-medium">Details</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {events.map((e) => (
            <tr key={e.id}>
              <td className="whitespace-nowrap px-4 py-2 text-muted">{formatDate(e.created_at)}</td>
              <td className="px-4 py-2 font-mono text-xs">{e.action}</td>
              <td className="px-4 py-2">{e.actor_id ?? "—"}</td>
              <td className="px-4 py-2 text-muted">{e.resource_type ? `${e.resource_type} ${e.resource_id ?? ""}` : "—"}</td>
              <td className="max-w-xs truncate px-4 py-2 font-mono text-xs text-muted">{e.details ? JSON.stringify(e.details) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Admin() {
  const [tab, setTab] = useState<"knowledge" | "users" | "audit">("knowledge");
  return (
    <PageShell title="Administration" description="Manage the knowledge base, user roles and review the audit log.">
      <div role="tablist" className="mb-5 flex gap-1 border-b border-line">
        {(["knowledge", "users", "audit"] as const).map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={tab === t}
            onClick={() => setTab(t)}
            className={clsx("-mb-px border-b-2 px-3 py-2 text-sm", tab === t ? "border-brand-600 font-medium text-brand-700" : "border-transparent text-muted hover:text-ink")}
          >
            {t === "knowledge" ? "Knowledge base" : t === "audit" ? "Audit log" : "Users"}
          </button>
        ))}
      </div>
      {tab === "knowledge" ? <Knowledge /> : tab === "users" ? <Users /> : <Audit />}
    </PageShell>
  );
}

export default function AdminPage() {
  return (
    <RequireAuth roles={["admin"]}>
      <Admin />
    </RequireAuth>
  );
}
