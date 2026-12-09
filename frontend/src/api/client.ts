import axios, { AxiosError } from "axios";
import { emitAuthPrompt } from "../lib/authEvents";

declare module "axios" {
  interface AxiosRequestConfig {
    /**
     * Don't open the SignInPrompt when this call 401s/403s — for calls where
     * that is an expected answer (`/auth/me` for a guest) or the caller shows
     * its own message.
     */
    skipAuthPrompt?: boolean;
  }
}

const client = axios.create({
  baseURL: "/api",
  withCredentials: true, // send session cookie on every request
});

/** The `detail` string FastAPI puts in error bodies, if there is one. */
export function errorDetail(err: unknown): string | null {
  if (err instanceof AxiosError) {
    const detail = (err.response?.data as { detail?: unknown } | undefined)?.detail;
    return typeof detail === "string" ? detail : null;
  }
  return null;
}

export function errorStatus(err: unknown): number | null {
  return err instanceof AxiosError ? (err.response?.status ?? null) : null;
}

// docs/accounts.md: 401 `auth_required` from any call opens the SignInPrompt;
// 403 `spotify_not_linked` opens its "Connect Spotify" variant.
client.interceptors.response.use(
  (res) => res,
  (err: unknown) => {
    if (err instanceof AxiosError && !err.config?.skipAuthPrompt) {
      const status = err.response?.status;
      const detail = errorDetail(err);
      if (status === 401 && detail === "auth_required") emitAuthPrompt("auth_required");
      else if (status === 403 && detail === "spotify_not_linked") emitAuthPrompt("spotify");
    }
    return Promise.reject(err);
  }
);

export default client;
