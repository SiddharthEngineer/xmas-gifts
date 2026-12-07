import { Link } from "react-router-dom";

/** §11: the one way back, top left on every page but the dashboard. */
export default function BackToDashboard() {
  return (
    <Link className="back-link" to="/">
      ← Return to Dashboard
    </Link>
  );
}
