import { useQuery } from "@tanstack/react-query";
import { getMe, getProviders } from "../api/auth";

export const ME_KEY = ["me"] as const;

/**
 * Who is here. Guests are first-class: nothing but `/account` requires a
 * session, so pages branch on `isGuest` rather than redirecting.
 */
export function useAuth() {
  const { data, isLoading } = useQuery({
    queryKey: ME_KEY,
    queryFn: getMe,
    retry: false,
    staleTime: 5 * 60 * 1000, // 5 min
  });

  const user = data ?? null;
  return {
    user,
    isLoading,
    /** Settled and nobody is signed in (also true if `/auth/me` is unreachable). */
    isGuest: !isLoading && !user,
    hasSpotify: !!user?.has_spotify,
    isAuthenticated: !!user,
  };
}

/** Which sign-in doors the server has configured. */
export function useProviders() {
  return useQuery({
    queryKey: ["auth-providers"],
    queryFn: getProviders,
    staleTime: 10 * 60 * 1000,
    retry: 1,
  });
}
