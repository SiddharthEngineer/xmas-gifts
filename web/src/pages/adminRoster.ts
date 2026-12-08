import type { AdminFamily, AdminKid } from "../api";

/** A person as the admin pickers show them: name with email, or the email with a pending label. */
export function personLabel(p: { email: string; name: string | null; signed_in: boolean }): string {
  return p.name ? `${p.name} (${p.email})` : `${p.email} · not signed in yet`;
}

/** The family's kids: those it sees through a signed-in parent (the family detail's `kids`), plus kids whose parent is
 * on its roster but hasn't signed in yet, so a kid created for a pending parent shows up at once. */
export function familyKids(all: AdminKid[], family: AdminFamily): AdminKid[] {
  const seen = new Set(family.kids.map((k) => k.id));
  const roster = new Set(family.members.map((m) => m.email));
  return all.filter((k) => seen.has(k.id) || k.parents.some((p) => roster.has(p.email)));
}

/** The props every embedded dashboard section takes. `version` changes after any write on the page, so each section
 * reloads; `onChanged` reports a write. */
export interface SectionProps {
  family: AdminFamily;
  version: number;
  onChanged: () => void;
}
