import type { ReactNode } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import { Card, ErrorState, Loading, NoAccess, NoFamily, SignedOut } from "./components/States";
import { MeProvider, useMe } from "./me";
import AdminFamilies from "./pages/AdminFamilies";
import AdminFamily from "./pages/AdminFamily";
import AdminKids from "./pages/AdminKids";
import AdminNuclear from "./pages/AdminNuclear";
import AdminOverview from "./pages/AdminOverview";
import Dashboard from "./pages/Dashboard";
import Editor from "./pages/Editor";
import Join from "./pages/Join";
import Wishlist from "./pages/Wishlist";

/** The site's sign-in page (the API's default `login_url`), for when /me itself answers 401. */
const DEFAULT_LOGIN_URL = "/auth/login";

function NotFound() {
  return (
    <Card>
      <h1>Page not found</h1>
      <Link className="button" to="/">
        Back to the dashboard
      </Link>
    </Card>
  );
}

/** Admin pages are a "Page not found" for everyone else (the API answers 403 anyway). */
function AdminOnly({ children }: { children: ReactNode }) {
  const { me } = useMe();
  return me?.admin ? <>{children}</> : <NotFound />;
}

/** /me refused → NoAccess (403) or SignedOut (401); signed out → SignedOut; signed in with no family and no kids → NoFamily, except where those screens don't apply. */
function Gate({ children }: { children: ReactNode }) {
  const { me, error, reload } = useMe();
  const { pathname } = useLocation();
  // The join page explains itself to signed-out visitors and to people with no family yet (§11 item 5).
  const onJoin = pathname.startsWith("/join/");

  if (me === null) {
    if (!error) return <Loading />;
    // The site's own check refused /me: 403 for a signed-in visitor it gives no access, 401 when signed out.
    if (error.status === 403) return <NoAccess />;
    if (error.status === 401) return <SignedOut loginUrl={DEFAULT_LOGIN_URL} />;
    return <ErrorState message={error.message} onRetry={reload} />;
  }
  if (onJoin) return <>{children}</>;
  if (!me.signed_in) return <SignedOut loginUrl={me.login_url} />;
  const onAdmin = pathname === "/admin" || pathname.startsWith("/admin/");
  if (me.families.length === 0 && me.kids.length === 0 && !(me.admin && onAdmin)) return <NoFamily admin={me.admin} />;
  return <>{children}</>;
}

export default function App() {
  return (
    <BrowserRouter basename="/wishlists">
      <MeProvider>
        <Gate>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/p/:id" element={<Wishlist />} />
            <Route path="/p/:id/edit" element={<Editor />} />
            <Route path="/me" element={<Editor />} />
            <Route path="/admin" element={<AdminOnly><AdminFamilies /></AdminOnly>} />
            <Route path="/admin/families/:id" element={<AdminOnly><AdminFamily /></AdminOnly>} />
            <Route path="/admin/overview" element={<AdminOnly><AdminOverview /></AdminOnly>} />
            <Route path="/admin/kids" element={<AdminOnly><AdminKids /></AdminOnly>} />
            <Route path="/admin/nuclear" element={<AdminOnly><AdminNuclear /></AdminOnly>} />
            <Route path="/join/:token" element={<Join />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Gate>
      </MeProvider>
    </BrowserRouter>
  );
}
