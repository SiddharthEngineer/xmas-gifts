import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type Me } from "./api";

interface MeState {
  me: Me | null;
  error: ApiError | null;
  /** Fetch /me again (after joining a family, or on Retry); resolves to whether it succeeded. */
  reload: () => Promise<boolean>;
}

const MeContext = createContext<MeState | null>(null);

/** Loads /me once for the whole app. */
export function MeProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  // Only the newest request may update state, so a slow earlier /me can't overwrite a later one.
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const seq = ++latest.current;
    try {
      const fresh = await api.get<Me>("/me");
      if (seq === latest.current) {
        setMe(fresh);
        setError(null);
      }
      return true;
    } catch (e) {
      if (seq === latest.current) {
        setError(e instanceof ApiError ? e : new ApiError(0, "unknown", "Something went wrong. Please try again."));
      }
      return false;
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  return <MeContext.Provider value={{ me, error, reload }}>{children}</MeContext.Provider>;
}

export function useMe(): MeState {
  const state = useContext(MeContext);
  if (state === null) throw new Error("useMe outside MeProvider");
  return state;
}
