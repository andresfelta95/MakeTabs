/**
 * A tiny bus between the axios client (which is not a React component and
 * can't call hooks) and the SignInPrompt provider.
 */
export type PromptReason =
  /** A guest pressed a generate / regenerate control. */
  | "generate"
  /** A guest pressed a save-to-folder control. */
  | "folders"
  /** Some call came back 401 `auth_required`. */
  | "auth_required"
  /** Some call came back 403 `spotify_not_linked`. */
  | "spotify";

type Listener = (reason: PromptReason) => void;

const listeners = new Set<Listener>();

export function onAuthPrompt(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function emitAuthPrompt(reason: PromptReason): void {
  listeners.forEach((l) => l(reason));
}
