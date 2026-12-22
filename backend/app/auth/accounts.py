"""
Account resolution and lifecycle: who a provider identity belongs to,
linking, unlinking, MeOut, and account deletion.

Linking rule (docs/accounts.md): an identity joins an existing user only by
a *verified* email at the provider itself (oidc.provider_runs_email), or
explicitly through /auth/link/{provider} by a signed-in user. Spotify never
auto-links.
"""

from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import normalize_email, utcnow
from app.models.auth import AuthEvent, AuthIdentity, AuthSession, EmailLoginToken, OAuthState
from app.models.folder import Folder, FolderItem
from app.models.tab import UserTabRequest
from app.models.user import User
from app.schemas.user import MeOut

OAUTH_PROVIDERS = ("google", "apple", "spotify")


class AccountError(Exception):
    """`code` is the /login?error= value (or the HTTP detail)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


async def identities_for(db: AsyncSession, user_id: str) -> list[AuthIdentity]:
    result = await db.execute(select(AuthIdentity).where(AuthIdentity.user_id == user_id))
    return list(result.scalars().all())


def sign_in_methods(user: User, identities: list[AuthIdentity]) -> list[str]:
    methods: list[str] = []
    if user.email_normalized and user.email_verified_at:
        methods.append("email")
    providers = {i.provider for i in identities}
    if user.spotify_id:
        providers.add("spotify")
    methods.extend(p for p in OAUTH_PROVIDERS if p in providers)
    return methods


async def build_me(db: AsyncSession, user: User) -> MeOut:
    identities = await identities_for(db, user.id)
    return MeOut(
        id=user.id,
        display_name=user.display_name,
        email=user.email,
        email_verified=bool(user.email_normalized and user.email_verified_at),
        providers=sign_in_methods(user, identities),
        has_spotify=bool(user.spotify_id and user.refresh_token_enc),
        spotify_id=user.spotify_id,
        created_at=user.created_at,
    )


async def user_by_email(db: AsyncSession, email_normalized: str) -> User | None:
    result = await db.execute(select(User).where(User.email_normalized == email_normalized))
    return result.scalar_one_or_none()


async def get_identity(db: AsyncSession, provider: str, subject: str) -> AuthIdentity | None:
    result = await db.execute(
        select(AuthIdentity).where(AuthIdentity.provider == provider, AuthIdentity.subject == subject)
    )
    return result.scalar_one_or_none()


async def _user_identity(db: AsyncSession, user_id: str, provider: str) -> AuthIdentity | None:
    result = await db.execute(
        select(AuthIdentity).where(AuthIdentity.user_id == user_id, AuthIdentity.provider == provider)
    )
    return result.scalar_one_or_none()


def mark_email_verified(user: User, email: str) -> None:
    user.email = email.strip()
    user.email_normalized = normalize_email(email)
    user.email_verified_at = user.email_verified_at or utcnow()


async def _maybe_adopt_email(db: AsyncSession, user: User, email: str | None, verified: bool) -> None:
    """Give a user without a verified email the provider's verified one, if nobody else owns it."""
    email_n = normalize_email(email)
    if not email_n or not verified or user.email_normalized:
        return
    owner = await user_by_email(db, email_n)
    if owner is None:
        mark_email_verified(user, email)


async def resolve_oidc_user(
    db: AsyncSession,
    *,
    provider: str,
    subject: str,
    email: str | None,
    email_verified: bool,
    email_is_private: bool = False,
    display_name: str | None = None,
    link_user_id: str | None = None,
) -> User:
    """Find or create the user for a verified Google/Apple ID token. Caller commits."""
    ident = await get_identity(db, provider, subject)

    if link_user_id is not None:
        target = await db.get(User, link_user_id)
        if target is None:
            raise AccountError("state_invalid")
        if ident is not None and ident.user_id != target.id:
            raise AccountError("already_linked")
        if ident is None:
            if await _user_identity(db, target.id, provider) is not None:
                raise AccountError("already_linked")  # a different account of this provider; unlink first
            db.add(
                AuthIdentity(
                    user_id=target.id, provider=provider, subject=subject,
                    email=email, email_is_private=email_is_private,
                )
            )
        await _maybe_adopt_email(db, target, email, email_verified)
        if not target.display_name and display_name:
            target.display_name = display_name
        return target

    if ident is not None:
        user = await db.get(User, ident.user_id)
        if email and ident.email != email:
            ident.email = email
            ident.email_is_private = email_is_private
        if user is not None and not user.display_name and display_name:
            user.display_name = display_name
        return user

    email_n = normalize_email(email)
    if not email_n or not email_verified:
        raise AccountError("email_unverified")

    user = await user_by_email(db, email_n)
    if user is not None:
        if await _user_identity(db, user.id, provider) is not None:
            raise AccountError("already_linked")
    else:
        user = User(display_name=display_name)
        mark_email_verified(user, email)
        db.add(user)
        await db.flush()
    if not user.display_name and display_name:
        user.display_name = display_name
    db.add(
        AuthIdentity(
            user_id=user.id, provider=provider, subject=subject,
            email=email, email_is_private=email_is_private,
        )
    )
    return user


async def resolve_spotify_user(
    db: AsyncSession,
    *,
    profile: dict,
    access_token_enc: str,
    refresh_token_enc: str | None,
    token_expires_at,
    link_user_id: str | None = None,
) -> User:
    """Find, create, or (explicitly) link the user for a Spotify profile. Never links by email."""
    spotify_id = profile["id"]
    ident = await get_identity(db, "spotify", spotify_id)
    result = await db.execute(select(User).where(User.spotify_id == spotify_id))
    by_column = result.scalar_one_or_none()
    owner_id = ident.user_id if ident is not None else (by_column.id if by_column else None)

    if link_user_id is not None:
        user = await db.get(User, link_user_id)
        if user is None:
            raise AccountError("state_invalid")
        if owner_id is not None and owner_id != user.id:
            raise AccountError("already_linked")
        if user.spotify_id and user.spotify_id != spotify_id:
            raise AccountError("already_linked")
    elif owner_id is not None:
        user = await db.get(User, owner_id)
    else:
        user = User(display_name=profile.get("display_name"))
        db.add(user)
        await db.flush()

    user.spotify_id = spotify_id
    if not user.display_name:
        user.display_name = profile.get("display_name")
    if not user.email and profile.get("email"):
        user.email = profile["email"]  # contact only — Spotify emails are not verified
    user.access_token_enc = access_token_enc
    if refresh_token_enc:
        user.refresh_token_enc = refresh_token_enc
    user.token_expires_at = token_expires_at

    if ident is None:
        db.add(AuthIdentity(user_id=user.id, provider="spotify", subject=spotify_id, email=profile.get("email")))
    return user


async def unlink(db: AsyncSession, user: User, method: str) -> None:
    """Remove a sign-in method. Raises AccountError("not_linked" | "last_sign_in_method")."""
    # One removal at a time: the next one must see what this one left.
    await db.refresh(user, with_for_update=True)
    identities = await identities_for(db, user.id)
    methods = sign_in_methods(user, identities)
    if method not in methods:
        raise AccountError("not_linked")
    if len(methods) <= 1:
        raise AccountError("last_sign_in_method")
    if method == "email":
        user.email_normalized = None
        user.email_verified_at = None
        return
    await db.execute(delete(AuthIdentity).where(AuthIdentity.user_id == user.id, AuthIdentity.provider == method))
    if method == "spotify":
        user.spotify_id = None
        user.access_token_enc = None
        user.refresh_token_enc = None
        user.token_expires_at = None


async def delete_account(db: AsyncSession, user: User) -> None:
    """Delete the user and everything personal. Shared generations/tracks stay. Caller commits."""
    uid = user.id
    folder_ids = select(Folder.id).where(Folder.user_id == uid)
    await db.execute(delete(FolderItem).where(FolderItem.folder_id.in_(folder_ids)))
    await db.execute(delete(Folder).where(Folder.user_id == uid))
    await db.execute(delete(UserTabRequest).where(UserTabRequest.user_id == uid))
    await db.execute(delete(AuthIdentity).where(AuthIdentity.user_id == uid))
    await db.execute(delete(AuthSession).where(AuthSession.user_id == uid))
    await db.execute(delete(OAuthState).where(OAuthState.link_user_id == uid))
    if user.email_normalized:
        await db.execute(delete(EmailLoginToken).where(EmailLoginToken.email_normalized == user.email_normalized))
    await db.execute(update(AuthEvent).where(AuthEvent.user_id == uid).values(user_id=None))
    # Request rows of removed features have no model here; the database deletes
    # them with the user (ON DELETE CASCADE, migration a9d4c7e1b305).
    await db.execute(delete(User).where(User.id == uid))
