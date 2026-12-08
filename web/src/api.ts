// Typed client for /wishlists/api (design §10). Errors arrive as {"error": code, "message": text}.

export const API_BASE = "/wishlists/api";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

/** The text to show for a failed request. */
export function errorMessage(e: unknown): string {
  return e instanceof ApiError ? e.message : "Something went wrong. Please try again.";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: "same-origin", headers: { Accept: "application/json" } };
  if (body !== undefined) {
    init.headers = { ...init.headers, "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch(API_BASE + path, init);
  } catch {
    throw new ApiError(0, "network", "Couldn't reach Xmas Wishlists. Check your connection and try again.");
  }
  const text = await res.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      if (res.ok) throw new ApiError(res.status, "bad_response", "The server sent something unexpected.");
    }
  }
  if (!res.ok) {
    const err = (data ?? {}) as { error?: unknown; message?: unknown };
    throw new ApiError(
      res.status,
      typeof err.error === "string" ? err.error : `http_${res.status}`,
      typeof err.message === "string" ? err.message : "Something went wrong. Please try again.",
    );
  }
  return data as T;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body ?? {}),
  del: <T>(path: string) => request<T>("DELETE", path),
};

// --- Response types -------------------------------------------------------------------------------------------------

export type ProfileKind = "person" | "kid";

export interface Profile {
  id: number;
  name: string;
  kind: ProfileKind;
  note: string | null;
  avatar_url: string | null;
  /** In `/me` only: active ideas this season on this list. */
  ideas?: number;
}

export interface Family {
  id: number;
  name: string;
}

export interface Me {
  signed_in: boolean;
  email: string | null;
  name: string | null;
  admin: boolean;
  profile: Profile | null;
  kids: Profile[];
  families: Family[];
  login_url: string;
}

export type Status = "not_started" | "claimed" | "purchased" | "delivered";

export interface DashboardPerson {
  profile_id: number;
  name: string;
  avatar_url: string | null;
  kind: ProfileKind;
  families: string[];
  ideas: number;
  status: Status;
  ignored: boolean;
}

export interface Dashboard {
  season: number;
  people: DashboardPerson[];
  done: number;
  total: number;
}

/** Owner view: no claim information of any kind (§6). */
export interface OwnerItem {
  id: number;
  title: string;
  description: string | null;
  url: string | null;
  price_cents: number | null;
  currency: string;
  image_url: string | null;
  quantity: number;
  most_wanted: boolean;
  position: number;
  edited_at: string | null;
}

export interface GiverItem extends OwnerItem {
  claimed: boolean;
  /** Shared with me: my own claim, or my nuclear family's for someone outside it (§6). */
  claimed_by_me: boolean;
  /** Who claimed it, when it's shared with me and not my own claim; null otherwise. */
  claimed_by: string | null;
}

export interface ProfileView<I extends OwnerItem = GiverItem> {
  profile: Profile;
  can_edit: boolean;
  items: I[];
}

export interface ShoppingClaim {
  id: number;
  giver_name: string;
  /** False for a claim someone in my nuclear family made (§7). */
  mine: boolean;
  title: string;
  url: string | null;
  image_url: string | null;
  price_cents: number | null;
  custom: boolean;
  purchased: boolean;
  shipped: boolean;
  delivered: boolean;
  purchased_at: string | null;
  shipped_at: string | null;
  delivered_at: string | null;
  item_removed: boolean;
  item_edited: boolean;
}

export interface ShoppingList {
  season: number;
  recipients: { recipient: { profile_id: number; name: string }; claims: ShoppingClaim[] }[];
  total_cents: number;
}

export interface JoinInfo {
  family: { name: string; members: string[] };
  member: boolean;
}

export interface JoinResult {
  family: Family;
  member: true;
  joined: boolean;
}

// --- Admin (§10 /admin/*; no claims) --------------------------------------------------------------------------------

export interface AdminFamilySummary {
  id: number;
  name: string;
  slug: string;
  created_at: string;
  archived_at: string | null;
  member_count: number;
  invite_url: string;
  invite_enabled: boolean;
}

export interface AdminMember {
  email: string;
  name: string | null;
  source: "admin" | "link";
  joined_at: string;
  signed_in: boolean;
}

export interface AdminFamily extends AdminFamilySummary {
  members: AdminMember[];
  kids: { id: number; name: string; parents: string[] }[];
}

export interface AddMembersResult {
  added: string[];
  skipped: string[];
  invalid: string[];
}

export interface AdminOverviewProfile {
  id: number;
  name: string;
  kind: ProfileKind;
  families: string[];
  item_count: number;
}

export interface AdminOverview {
  season: number;
  profiles: AdminOverviewProfile[];
}

export interface AdminKidParent {
  email: string;
  name: string | null;
  signed_in: boolean;
}

export interface AdminKid {
  id: number;
  name: string;
  avatar_url: string | null;
  parents: AdminKidParent[];
  families: string[];
}

export interface NuclearFamily {
  id: number;
  name: string;
  members: AdminKidParent[];
  /** `ideas`: the kid's items that aren't deleted (removing the kid deletes them). */
  kids: { id: number; name: string; ideas: number }[];
}

export interface AddNuclearMembersResult extends AddMembersResult {
  elsewhere: string[];
}

/** `GET /admin/nuclear-families?family_id=`: a family dashboard's households (plan wishlists-15). */
export interface FamilyNuclearView {
  family_id: number;
  archived: boolean;
  nuclear_families: (NuclearFamily & { anchored: boolean })[];
  /** Legacy households anchored nowhere and linked to no active family, offered for recovery. */
  unlinked: NuclearFamily[];
}
