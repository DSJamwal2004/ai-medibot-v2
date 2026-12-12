/** Mirrors the server-side password policy (app/core/security.py) for instant feedback. */
export function passwordProblem(pw: string): string | null {
  if (pw.length < 10) return "Use at least 10 characters.";
  if (new TextEncoder().encode(pw).length > 72) return "Use at most 72 bytes.";
  if (!/[A-Za-z]/.test(pw) || !/[^A-Za-z]/.test(pw)) return "Use a mix of letters and numbers or symbols.";
  return null;
}
