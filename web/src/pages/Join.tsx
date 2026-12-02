import { useCallback, useEffect, useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, type JoinInfo, type JoinResult } from "../api";
import { Card, ErrorState, Loading, signInHref } from "../components/States";
import { useMe } from "../me";

type Load = { state: "loading" } | { state: "dead" } | { state: "error"; message: string } | { state: "ok"; info: JoinInfo };

function DeadLink() {
  return (
    <Card>
      <h1>Invite link not active</h1>
      <p>This invite link isn't active. Ask Siddharth for a new one.</p>
    </Card>
  );
}

/** §11 item 5: /join/:token. */
export default function Join() {
  const { token = "" } = useParams();
  const { me, reload } = useMe();
  const navigate = useNavigate();
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [joining, setJoining] = useState(false);
  const [joinError, setJoinError] = useState<string | null>(null);
  const path = `/join/${encodeURIComponent(token)}`;

  const fetchInfo = useCallback(async () => {
    try {
      setLoad({ state: "ok", info: await api.get<JoinInfo>(path) });
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setLoad({ state: "dead" });
      else setLoad({ state: "error", message: e instanceof ApiError ? e.message : "Something went wrong." });
    }
  }, [path]);

  useEffect(() => {
    void fetchInfo();
  }, [fetchInfo]);

  async function join() {
    setJoining(true);
    setJoinError(null);
    try {
      await api.post<JoinResult>(path);
      // Joined; if /me can't be refreshed, a full page load fetches it again rather than showing stale "no family".
      if (await reload()) navigate("/", { replace: true });
      else window.location.assign("/wishlists/");
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setLoad({ state: "dead" });
      // Signed out since the page loaded: refreshing /me switches this page to its sign-in link.
      else if (e instanceof ApiError && e.status === 401) await reload();
      else setJoinError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
      setJoining(false);
    }
  }

  if (me === null || load.state === "loading") return <Loading />;
  if (load.state === "dead") return <DeadLink />;
  if (load.state === "error") return <ErrorState message={load.message} onRetry={fetchInfo} />;

  const { family, member } = load.info;
  if (!me.signed_in) {
    return (
      <Card>
        <h1>Join {family.name}</h1>
        <a className="button button-primary" href={signInHref(me.login_url, `/wishlists${path}`)}>
          Sign in with Google to join {family.name}
        </a>
      </Card>
    );
  }
  if (member) return <Navigate to="/" replace />;

  const count = family.members.length;
  return (
    <Card>
      <h1>Join {family.name}?</h1>
      <p className="muted">
        {count === 1 ? "1 member" : `${count} members`} so far.
      </p>
      {joinError && (
        <p className="error" role="alert">
          {joinError}
        </p>
      )}
      <button type="button" className="button button-primary" onClick={join} disabled={joining}>
        {joining ? "Joining…" : "Join"}
      </button>
    </Card>
  );
}
