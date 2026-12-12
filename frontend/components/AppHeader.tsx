"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import clsx from "clsx";
import { ChevronDown, HeartPulse, LogOut } from "lucide-react";
import { useAuth } from "@/lib/auth";

export function Logo({ compact }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2 font-semibold tracking-tight text-ink">
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-600 text-white">
        <HeartPulse className="h-4.5 w-4.5" aria-hidden />
      </span>
      {!compact && <span>MediBot</span>}
    </span>
  );
}

export function AppHeader({ leading }: { leading?: React.ReactNode }) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !menuRef.current?.contains(e.target as Node)) setMenuOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [menuOpen]);
  const links = [
    { href: "/chat", label: "Chat" },
    { href: "/requests", label: "Clinician requests" },
    ...(user && (user.role === "clinician" || user.role === "admin") ? [{ href: "/clinician", label: "Review queue" }] : []),
    ...(user?.role === "admin" ? [{ href: "/admin", label: "Admin" }] : []),
    { href: "/settings", label: "Settings" },
  ];
  const current = links.find((l) => pathname.startsWith(l.href));
  return (
    <header className="flex h-14 flex-shrink-0 items-center gap-3 border-b border-line bg-white px-3 sm:px-4">
      {leading}
      <Link href="/chat" aria-label="MediBot home" className="flex-shrink-0">
        <span className="sm:hidden"><Logo compact /></span>
        <span className="hidden sm:inline"><Logo /></span>
      </Link>
      {/* Small screens: one menu button instead of a sideways-scrolling bar. */}
      <div ref={menuRef} className="relative flex-1 md:hidden">
        <button
          onClick={() => setMenuOpen((v) => !v)}
          aria-expanded={menuOpen}
          aria-haspopup="true"
          className="inline-flex items-center gap-1 rounded-md px-2.5 py-1.5 text-sm font-medium text-ink hover:bg-canvas"
        >
          {current?.label ?? "Menu"}
          <ChevronDown className={clsx("h-4 w-4 transition-transform", menuOpen && "rotate-180")} aria-hidden />
        </button>
        {menuOpen && (
          <nav aria-label="Main" className="absolute left-0 top-full z-50 mt-1 w-52 rounded-xl border border-line bg-white p-1 shadow-lg">
            {links.map((l) => (
              <Link
                key={l.href}
                href={l.href}
                onClick={() => setMenuOpen(false)}
                aria-current={pathname.startsWith(l.href) ? "page" : undefined}
                className={clsx(
                  "block rounded-md px-3 py-2 text-sm",
                  pathname.startsWith(l.href) ? "bg-brand-50 font-medium text-brand-700" : "text-ink hover:bg-canvas",
                )}
              >
                {l.label}
              </Link>
            ))}
          </nav>
        )}
      </div>
      <nav aria-label="Main" className="ml-2 hidden min-w-0 flex-1 gap-1 md:flex">
        {links.map((l) => (
          <Link
            key={l.href}
            href={l.href}
            aria-current={pathname.startsWith(l.href) ? "page" : undefined}
            className={clsx(
              "whitespace-nowrap rounded-md px-2.5 py-1.5 text-sm",
              pathname.startsWith(l.href) ? "bg-brand-50 font-medium text-brand-700" : "text-muted hover:bg-canvas hover:text-ink",
            )}
          >
            {l.label}
          </Link>
        ))}
      </nav>
      <button
        aria-label="Sign out"
        onClick={async () => {
          await logout();
          router.replace("/login");
        }}
        className="inline-flex flex-shrink-0 items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm text-muted hover:bg-canvas hover:text-ink"
      >
        <LogOut className="h-4 w-4" aria-hidden />
        <span className="hidden sm:inline">Sign out</span>
      </button>
    </header>
  );
}

export function PageShell({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <AppHeader />
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted">{description}</p>}
        <div className="mt-6">{children}</div>
      </main>
    </div>
  );
}
