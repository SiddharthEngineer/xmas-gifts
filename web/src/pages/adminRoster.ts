/** A person as the admin pickers show them: name with email, or the email with a pending label. */
export function personLabel(p: { email: string; name: string | null; signed_in: boolean }): string {
  return p.name ? `${p.name} (${p.email})` : `${p.email} · not signed in yet`;
}
