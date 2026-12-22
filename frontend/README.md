# MakeTabs frontend

React 18, TypeScript, Vite, TailwindCSS, TanStack Query, React Router, Axios.

```bash
npm ci
npm run dev        # http://localhost:5173, sends /api to a backend on :8000
npm run dev:mock   # same, with the fake API in dev/mock-api.mjs (no backend)
npm run lint
npm run build
```

The switches of the fake API (sign in without the UI, error codes, …) are listed
at the top of `dev/mock-api.mjs`.

## Pages

| Route | Page |
|-------|------|
| `/` | Search, playlists, how it works |
| `/tabs` | Library: "Everything" for all, "Mine" and folders with an account |
| `/tab/:jobId` | One tab: progress, player, tab, downloads |
| `/login`, `/auth/email`, `/callback` | Sign-in |
| `/account` | Profile, sign-in methods, devices. The only page that needs an account |
| `/16bit`, `/chiptune/*` | Redirect to 8bitify (nginx does it for full page loads) |

## Good to know

- `useAuth()` says who is here. Guests can open every page but `/account`; a
  control that needs an account opens the shared `SignInPrompt`.
- Every call goes through `api/client.ts` (base URL `/api`).
- `useTabJob` polls a job every 2 seconds until it is done or failed.
- Page logic lives in `hooks/`, markup in `pages/` and `components/`.
- Colours, type and sprites: [../docs/DESIGN.md](../docs/DESIGN.md).

## Build arguments (Dockerfile)

| Argument | Default | What |
|---|---|---|
| `VITE_TEST_VERSION` | empty | `1` shows the "Preview of the new MakeTabs" banner on every page |
| `BACKEND_HOST` | `maketabs-backend` | Container that gets `/api` |
