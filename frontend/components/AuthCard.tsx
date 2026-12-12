import Link from "next/link";
import { Logo } from "@/components/AppHeader";

export function AuthCard({ title, subtitle, children, footer }: { title: string; subtitle: string; children: React.ReactNode; footer: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-canvas px-4 py-10">
      <Link href="/" className="mb-8" aria-label="MediBot home">
        <Logo />
      </Link>
      <main className="w-full max-w-sm">
        <div className="rounded-2xl border border-line bg-white p-6 shadow-sm sm:p-8">
          <h1 className="text-xl font-semibold">{title}</h1>
          <p className="mb-6 mt-1 text-sm text-muted">{subtitle}</p>
          {children}
        </div>
        <p className="mt-6 text-center text-sm text-muted">{footer}</p>
        <p className="mt-6 text-center text-xs leading-relaxed text-muted">
          MediBot provides general health information only. In an emergency, call your local emergency number.
        </p>
      </main>
    </div>
  );
}
