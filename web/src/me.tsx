import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type Me } from "./api";

interface MeState {
  me: Me | null;
  error: ApiError | null;
  /** Fetch /me again (after joining a family, or on Retry). */
  reload: () => Promise<void>;
}

const MeContext = createContext<MeState | null>(null);

/** Loads /me once for the whole app. */
export function MeProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const reload = useCallback(async () => {
    try {
      setMe(await api.get<Me>("/me"));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "unknown", "Something went wrong. Please try again."));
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
