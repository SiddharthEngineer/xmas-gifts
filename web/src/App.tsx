import type { ReactNode } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import { Card, ErrorState, Loading, NoFamily, SignedOut } from "./components/States";
import { MeProvider, useMe } from "./me";
import Dashboard from "./pages/Dashboard";
import Join from "./pages/Join";

function ComingSoon({ title }: { title: string }) {
  return (
    <Card>
      <h1>{title}</h1>
      <p className="muted">Coming soon.</p>
    </Card>
  );
}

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

/** Signed out → SignedOut; signed in with no family and no kids → NoFamily, except where those screens don't apply. */
function Gate({ children }: { children: ReactNode }) {
  const { me, error, reload } = useMe();
  const { pathname } = useLocation();
  // The join page explains itself to signed-out visitors and to people with no family yet (§11 item 5).
  const onJoin = pathname.startsWith("/join/");

  if (me === null) return error ? <ErrorState message={error.message} onRetry={reload} /> : <Loading />;
  if (onJoin) return <>{children}</>;
  if (!me.signed_in) return <SignedOut loginUrl={me.login_url} />;
  const onAdmin = pathname === "/admin" || pathname.startsWith("/admin/");
  if (me.families.length === 0 && me.kids.length === 0 && !(me.admin && onAdmin)) return <NoFamily />;
  return <>{children}</>;
}

export default function App() {
  return (
    <BrowserRouter basename="/wishlists">
      <MeProvider>
        <Gate>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/p/:id" element={<ComingSoon title="Wishlist" />} />
            <Route path="/p/:id/edit" element={<ComingSoon title="Edit wishlist" />} />
            <Route path="/me" element={<ComingSoon title="My wishlist" />} />
            <Route path="/admin/*" element={<ComingSoon title="Admin" />} />
            <Route path="/join/:token" element={<Join />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Gate>
      </MeProvider>
    </BrowserRouter>
  );
}
