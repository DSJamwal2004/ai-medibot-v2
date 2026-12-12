"use client";

import { useState } from "react";
import clsx from "clsx";
import { Check, MessageSquare, Pencil, Plus, Search, Trash2, X } from "lucide-react";
import { api, type Conversation } from "@/lib/api";
import { Button, Modal, inputClass } from "@/components/ui/primitives";

export function ConversationSidebar({
  conversations,
  activeId,
  loading,
  onSelect,
  onNew,
  onChanged,
  onDeleted,
  open,
  onClose,
}: {
  conversations: Conversation[];
  activeId?: number;
  loading: boolean;
  onSelect: (id: number) => void;
  onNew: () => void;
  onChanged: (c: Conversation) => void;
  onDeleted: (id: number) => void;
  open: boolean;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [toDelete, setToDelete] = useState<Conversation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const shown = conversations.filter((c) => (c.title ?? "").toLowerCase().includes(query.toLowerCase()));

  async function saveTitle(id: number) {
    const title = draft.trim();
    if (!title) return setEditing(null);
    try {
      onChanged(await api.renameConversation(id, title));
      setEditing(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function confirmDelete() {
    if (!toDelete) return;
    setBusy(true);
    try {
      await api.deleteConversation(toDelete.id);
      onDeleted(toDelete.id);
      setToDelete(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-slate-900/30 lg:hidden" onClick={onClose} aria-hidden />}
      <aside
        aria-label="Conversations"
        className={clsx(
          "fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-line bg-white transition-transform lg:static lg:z-0 lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex items-center gap-2 p-3">
          <Button onClick={onNew} className="flex-1" size="sm">
            <Plus className="h-4 w-4" aria-hidden /> New conversation
          </Button>
          <button onClick={onClose} className="rounded-md p-1.5 text-muted hover:bg-canvas lg:hidden" aria-label="Close conversations">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="px-3 pb-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden />
            <input
              type="search"
              placeholder="Search conversations"
              aria-label="Search conversations"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className={clsx(inputClass, "py-2 pl-8")}
            />
          </div>
        </div>
        {error && (
          <p role="alert" className="mx-3 mb-2 rounded-md bg-red-50 px-2 py-1.5 text-xs text-red-800">
            {error}
          </p>
        )}
        <nav className="flex-1 overflow-y-auto px-2 pb-3">
          {loading ? (
            <p className="px-2 py-4 text-sm text-muted">Loading…</p>
          ) : shown.length === 0 ? (
            <p className="px-2 py-4 text-sm text-muted">{query ? "No matching conversations." : "No conversations yet."}</p>
          ) : (
            <ul className="space-y-0.5">
              {shown.map((c) => (
                <li key={c.id}>
                  {editing === c.id ? (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        saveTitle(c.id);
                      }}
                      className="flex items-center gap-1 px-1 py-1"
                    >
                      <input
                        autoFocus
                        value={draft}
                        maxLength={200}
                        aria-label="Conversation title"
                        onChange={(e) => setDraft(e.target.value)}
                        onKeyDown={(e) => e.key === "Escape" && setEditing(null)}
                        className={clsx(inputClass, "py-1.5")}
                      />
                      <button type="submit" className="rounded p-1.5 text-brand-700 hover:bg-brand-50" aria-label="Save title">
                        <Check className="h-4 w-4" />
                      </button>
                    </form>
                  ) : (
                    <div
                      className={clsx(
                        "group flex items-center rounded-lg",
                        c.id === activeId ? "bg-brand-50 text-brand-800" : "text-ink hover:bg-canvas",
                      )}
                    >
                      <button
                        onClick={() => onSelect(c.id)}
                        aria-current={c.id === activeId ? "true" : undefined}
                        className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-2 text-left text-sm"
                      >
                        <MessageSquare className="h-4 w-4 flex-shrink-0 opacity-60" aria-hidden />
                        <span className="truncate">{c.title || "Untitled"}</span>
                      </button>
                      <div className="flex pr-1 opacity-100 lg:opacity-0 lg:group-focus-within:opacity-100 lg:group-hover:opacity-100">
                        <button
                          onClick={() => {
                            setEditing(c.id);
                            setDraft(c.title ?? "");
                          }}
                          className="rounded p-1.5 text-muted hover:bg-white hover:text-ink"
                          aria-label={`Rename ${c.title ?? "conversation"}`}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => setToDelete(c)}
                          className="rounded p-1.5 text-muted hover:bg-white hover:text-red-700"
                          aria-label={`Delete ${c.title ?? "conversation"}`}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </nav>
      </aside>

      <Modal open={!!toDelete} onClose={() => setToDelete(null)} title="Delete conversation?">
        <p className="text-sm text-muted">
          &ldquo;{toDelete?.title}&rdquo; and all of its messages will be permanently deleted. This cannot be undone.
          Clinician requests you already sent keep their shared copy.
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setToDelete(null)}>
            Cancel
          </Button>
          <Button variant="danger" loading={busy} onClick={confirmDelete}>
            Delete
          </Button>
        </div>
      </Modal>
    </>
  );
}
