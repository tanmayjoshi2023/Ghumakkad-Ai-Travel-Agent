"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useRouter } from "next/navigation";
import { ApiError, api } from "@/lib/api/client";
import type { AuthUser } from "@/lib/api/types";
import { ErrorState, LoadingState } from "@/components/common/page-state";

type AuthContextValue = {
  user: AuthUser;
  reloadUser: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [redirecting, setRedirecting] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    api
      .currentUser(controller.signal)
      .then((currentUser) => {
        if (controller.signal.aborted) return;
        setUser(currentUser);
        setRedirecting(false);
      })
      .catch((requestError: unknown) => {
        if (controller.signal.aborted) return;
        if (requestError instanceof ApiError && requestError.status === 401) {
          setRedirecting(true);
          const currentPath =
            typeof window === "undefined"
              ? "/dashboard"
              : window.location.pathname;
          router.replace(`/login?next=${encodeURIComponent(currentPath)}`);
          return;
        }
        setError(
          requestError instanceof Error
            ? requestError.message
            : "The session could not be checked.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [router]);

  const reloadUser = useCallback(async () => {
    setLoading(true);
    setError(null);
    setRedirecting(false);
    try {
      setUser(await api.currentUser());
    } catch (requestError) {
      if (requestError instanceof ApiError && requestError.status === 401) {
        router.replace("/login");
        return;
      }
      setError(
        requestError instanceof Error
          ? requestError.message
          : "The session could not be checked.",
      );
    } finally {
      setLoading(false);
    }
  }, [router]);

  const value = useMemo(
    () => (user ? { user, reloadUser } : null),
    [reloadUser, user],
  );
  const retry = () => {
    void reloadUser();
  };

  if (loading || redirecting) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={retry} />;
  if (!value) return null;

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider.");
  return context;
}
