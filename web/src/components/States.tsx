import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

/** `login_url` from /me with `next` set to `path` (a full /wishlists/... path). */
export function signInHref(loginUrl: string, path: string): string {
  const url = new URL(loginUrl, window.location.origin);
  url.searchParams.set("next", path);
  return url.origin === window.location.origin ? url.pathname + url.search + url.hash : url.toString();
}

/** A centred card: the frame of every whole-page state. */
export function Card({ children, role }: { children: ReactNode; role?: string }) {
  return (
    <div className="page center">
      <div className="card card-narrow stack" role={role}>
        {children}
      </div>
    </div>
  );
}

function currentPath(): string {
  return window.location.pathname + window.location.search;
}

/** §11 item 6: signed out anywhere. */
export function SignedOut({ loginUrl }: { loginUrl: string }) {
  return (
    <Card>
      <h1>Xmas Wishlists</h1>
      <p className="muted">Sign in to see your family's wishlists and keep your own.</p>
      <a className="button button-primary" href={signInHref(loginUrl, currentPath())}>
        Sign in with Google
      </a>
    </Card>
  );
}

/** The site refuses this signed-in visitor (/me answers 403): retrying can't help. */
export function NoAccess() {
  return (
    <Card>
      <h1>No access</h1>
      <p className="muted">You don't have access to Xmas Wishlists. Ask an admin.</p>
    </Card>
  );
}

/** §11 item 6: signed in, but no family and no kids. */
export function NoFamily({ admin = false }: { admin?: boolean }) {
  return (
    <Card>
      <h1>Xmas Wishlists</h1>
      <p>You're not in a wishlist family yet. Ask Siddharth to add you, or use the invite link he sends you.</p>
      {admin && (
        <Link className="button" to="/admin">
          Admin
        </Link>
      )}
    </Card>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => Promise<unknown> | void }) {
  const [retrying, setRetrying] = useState(false);

  async function retry() {
    setRetrying(true);
    try {
      await onRetry();
    } finally {
      setRetrying(false);
    }
  }

  return (
    <Card role="alert">
      <h2>Something went wrong</h2>
      <p className="muted">{message}</p>
      <button type="button" className="button button-primary" onClick={retry} disabled={retrying}>
        {retrying ? "Retrying…" : "Retry"}
      </button>
    </Card>
  );
}

export function Loading() {
  return (
    <div className="page center">
      <p className="muted">Loading…</p>
    </div>
  );
}
