import client, { errorStatus } from "./client";
import type { AuthProvider, AuthProviders, AuthSession, User } from "../types";

/** The signed-in user, or `null` for a guest (the API answers 401). */
export const getMe = async (): Promise<User | null> => {
  try {
    const { data } = await client.get<User>("/auth/me", { skipAuthPrompt: true });
    return data;
  } catch (err) {
    if (errorStatus(err) === 401) return null;
    throw err;
  }
};

export const getProviders = async (): Promise<AuthProviders> => {
  const { data } = await client.get<AuthProviders>("/auth/providers");
  return data;
};

export const startEmailLogin = async (email: string, next: string): Promise<void> => {
  await client.post("/auth/email/start", { email, next }, { skipAuthPrompt: true });
};

export const verifyEmailCode = async (email: string, code: string): Promise<User> => {
  const { data } = await client.post<User>("/auth/email/verify", { email, code }, { skipAuthPrompt: true });
  return data;
};

export const verifyEmailToken = async (token: string): Promise<User> => {
  const { data } = await client.post<User>("/auth/email/verify", { token }, { skipAuthPrompt: true });
  return data;
};

export const exchangeSpotifyCode = async (code: string, state: string): Promise<User> => {
  const { data } = await client.post<User>("/auth/exchange", { code, state }, { skipAuthPrompt: true });
  return data;
};

export const logout = async (): Promise<void> => {
  await client.post("/auth/logout", undefined, { skipAuthPrompt: true });
};

export const getSessions = async (): Promise<AuthSession[]> => {
  const { data } = await client.get<AuthSession[]>("/auth/sessions");
  return data;
};

export const revokeSession = async (id: string): Promise<void> => {
  await client.delete(`/auth/sessions/${encodeURIComponent(id)}`);
};

export const revokeOtherSessions = async (): Promise<void> => {
  await client.post("/auth/sessions/revoke-others");
};

export const unlinkIdentity = async (provider: AuthProvider): Promise<void> => {
  await client.delete(`/auth/identities/${provider}`);
};

export const deleteAccount = async (): Promise<void> => {
  await client.delete("/auth/account");
};

// Full-page navigations (OAuth redirects), not XHR — plain hrefs.
type OAuthProvider = Exclude<AuthProvider, "email">;

const withNext = (path: string, next: string) =>
  next && next !== "/" ? `${path}?next=${encodeURIComponent(next)}` : path;

/** Start signing in with a provider. Spotify keeps its original path. */
export const providerLoginUrl = (provider: OAuthProvider, next: string): string =>
  withNext(provider === "spotify" ? "/api/auth/login" : `/api/auth/${provider}/login`, next);

/** Link a provider to the signed-in account. */
export const providerLinkUrl = (provider: OAuthProvider, next = "/account"): string =>
  withNext(`/api/auth/link/${provider}`, next);
