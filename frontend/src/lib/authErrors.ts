/** `/login?error=` codes from the OAuth callbacks (docs/accounts.md) plus the
 *  two the Spotify `/callback` page has always used. */
export const LOGIN_ERRORS: Record<string, string> = {
  oauth_failed: "That sign-in didn't go through. Give it another try, or use a different option.",
  state_invalid: "That sign-in link expired or was already used. Start again below.",
  email_unverified:
    "That account's email isn't verified with the provider, so we can't use it to sign you in. Verify it there, or sign in with your email below.",
  already_linked: "That sign-in is already connected to a different MakeTabs account.",
  provider_disabled: "That sign-in option isn't available right now. Pick another one below.",
  spotify: "Spotify didn't finish signing you in. Try again, or use another option.",
  exchange: "We couldn't complete the Spotify sign-in. Try again, or use another option.",
};

export function loginErrorMessage(code: string): string {
  return LOGIN_ERRORS[code] ?? "Sign-in didn't complete. Please try again.";
}
