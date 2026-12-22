from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": older env files still carry SESSION_SECRET_KEY etc.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Spotify
    spotify_client_id: str
    spotify_client_secret: str
    spotify_redirect_uri: str = "http://localhost:8000/auth/callback"
    # False on a preview deployment: Spotify only redirects to the registered (live)
    # address. Searching uses the app's own token and keeps working.
    spotify_login: bool = True

    # Legacy Starlette cookie-session settings. Unused since sessions moved
    # server-side; kept optional so existing env files keep loading.
    session_secret_key: str | None = None
    session_cookie_name: str = "maketabs_session"
    session_max_age: int = 60 * 60 * 24 * 7

    # Secrets at rest.
    # ENCRYPTION_KEY: legacy Fernet key, only used to *read* values written
    # before the AES-256-GCM switch. New writes never use it.
    encryption_key: str | None = None
    # ENCRYPTION_KEY_V2: 32 random bytes, base64 (AES-256-GCM). Required outside development.
    encryption_key_v2: str | None = None

    # AUTH_PEPPER: 32 random bytes, base64. HMAC key for email codes / link tokens.
    # Required outside development.
    auth_pepper: str | None = None

    # Email (Resend HTTP API)
    resend_api_key: str | None = None
    email_from: str = "MakeTabs <login@paisbru.com>"

    # Google (OpenID Connect)
    google_client_id: str | None = None
    google_client_secret: str | None = None

    # Apple (Sign in with Apple)
    apple_client_id: str | None = None  # the Services ID
    apple_team_id: str | None = None
    apple_key_id: str | None = None
    apple_private_key: str | None = None  # contents of the .p8 (PEM)

    # Database
    database_url: str = "sqlite+aiosqlite:///./maketabs.db"

    # App
    frontend_url: str = "http://localhost:5173"
    # Production unless told otherwise: development mode (http cookies, sign-in
    # codes in the log) has to be asked for with ENVIRONMENT=development.
    environment: str = "production"
    # Preview deployments: comma-separated emails. When set, any other account is
    # treated as a guest (it can browse, not generate). Empty = everyone.
    allowed_emails: str = ""

    # Lyrics
    genius_access_token: str | None = None

    @property
    def is_dev(self) -> bool:
        return self.environment == "development"

    def email_allowed(self, email: str | None) -> bool:
        allowed = {e.strip().lower() for e in self.allowed_emails.split(",") if e.strip()}
        return not allowed or (email or "") in allowed

    # --- derived auth settings ---

    @property
    def frontend_base(self) -> str:
        return self.frontend_url.rstrip("/")

    @property
    def session_cookie(self) -> str:
        # __Host- requires Secure, which requires https; plain name for http dev.
        return "mt_session" if self.is_dev else "__Host-mt_session"

    @property
    def oauth_binding_cookie(self) -> str:
        return "mt_oauth" if self.is_dev else "__Host-mt_oauth"

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def apple_enabled(self) -> bool:
        return bool(
            self.apple_client_id and self.apple_team_id and self.apple_key_id and self.apple_private_key
        )

    @property
    def spotify_enabled(self) -> bool:
        return self.spotify_login and bool(self.spotify_client_id and self.spotify_client_secret)

    @property
    def email_enabled(self) -> bool:
        # Without a Resend key, development logs the code; production has no email door.
        return bool(self.resend_api_key) or self.is_dev

    @property
    def apple_private_key_pem(self) -> str | None:
        if not self.apple_private_key:
            return None
        # Env files often carry the PEM on one line with literal "\n".
        return self.apple_private_key.replace("\\n", "\n").strip() + "\n"


settings = Settings()
