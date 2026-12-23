"""Server-owned authorization boundary. No payload identity or admin bypass."""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol, Awaitable
import inspect


async def resolved(value):
    return await value if inspect.isawaitable(value) else value

from homeassistant.exceptions import HomeAssistantError


class AccessDenied(HomeAssistantError):
    """Deliberately non-disclosing authorization error."""

    def __init__(self):
        super().__init__("HANutrition: forbidden")


OPERATIONS = {
    "foods_read":"foods:read", "foods_write":"foods:write", "foods_share":"grants:manage",
    "log_meal": "diary:write", "log_quick": "diary:write",
    "add_food": "foods:write", "diary_list": "diary:read",
    "goals_change": "goals:write", "goals_read": "goals:read", "diary_delete": "diary:delete",
}

# Scopes granted to a human identity created by HAGym-parity auto-trust.
# Deliberately identical to the human onboarding set in api.py. Human users
# may manage their own goals (goals:read/goals:write); technical identities
# still need explicit grants for goals operations.
AUTO_TRUST_HUMAN_SCOPES = frozenset({'diary:read', 'diary:write', 'diary:delete',
                                      'foods:read', 'foods:write', 'grants:manage',
                                      'goals:read', 'goals:write'})


@dataclass(frozen=True)
class Identity:
    kind: str  # human or technical; unknown is denied
    subject: str | None
    scopes: frozenset[str]
    enabled: bool = True


@dataclass(frozen=True)
class Grant:
    actor: str
    subject: str
    scope: str
    expires_at: datetime
    revoked: bool = False


class IdentityStore(Protocol):
    def get(self, actor: str) -> Identity | None | Awaitable[Identity | None]: ...
    def legacy_row(self, subject: str) -> int | None | Awaitable[int | None]: ...


class GrantStore(Protocol):
    def allows(self, actor: str, subject: str, scope: str, now: datetime) -> bool | Awaitable[bool]: ...


class MemoryIdentities:
    """Empty by default. Trusted adapters only; never populate from action payloads."""
    def __init__(self):
        self.identities: dict[str, Identity] = {}
        self.rows: dict[str, int] = {}

    def get(self, actor):
        return self.identities.get(actor)

    def legacy_row(self, subject):
        return self.rows.get(subject)


class MemoryGrants:
    def __init__(self):
        self.grants: list[Grant] = []

    def allows(self, actor, subject, scope, now):
        return any(g.actor == actor and g.subject == subject and g.scope == scope
                   and not g.revoked and g.expires_at.tzinfo is not None
                   and g.expires_at > now for g in self.grants)


class Authorizer:
    def __init__(self, identities: IdentityStore, grants: GrantStore, auto_trust=None):
        self.identities = identities
        self.grants = grants
        # HAGym-parity hook, called only while the actor has no identity yet:
        # callable(hass, actor, user) -> Identity | None. The hook owns the
        # trust decision (active, non-read-only, non-system users only) and
        # provisions a persistent identity for the caller's OWN subject. The
        # normal scope/subject/grant checks below still apply afterwards.
        self.auto_trust = auto_trust

    async def authorize(self, hass, actor, subject, operation):
        scope = OPERATIONS.get(operation)
        if not isinstance(subject, str) or not subject or not scope:
            raise AccessDenied()
        user = await hass.auth.async_get_user(actor) if actor else None
        if not actor or (user is not None and getattr(user, 'system_generated', False)):
            # System context: ha-mcp and automations call services without a
            # user context (context.user_id is None), and on LIVE ha-mcp
            # authenticates as its own system-generated machine account.
            # Either way this is not a human caller: unlike HAGym's
            # save_set, which never inspects the caller, HAGym parity here
            # means a system call may act on an explicit subject for write
            # operations only, and only when auto-trust is enabled.
            # runtime.execute Gate B still requires the subject's user row
            # to exist, so no lane can be created anonymously; reads and
            # deletes stay identity-bound.
            if self.auto_trust is None or scope not in {"diary:write", "foods:write", "goals:write"}:
                raise AccessDenied()
            return Identity("technical", subject, frozenset({scope}), True)
        identity = await resolved(self.identities.get(actor))
        if identity is not None and identity.kind == 'human' and self.auto_trust is not None and scope in {'goals:read', 'goals:write'}:
            # Human identity from an earlier provision (auto-trust or
            # onboarding): refresh scopes additively so newly added standard
            # scopes (e.g. goals:*) take effect. Only on goals operations,
            # so ordinary operations never mutate the DB (failed-operation
            # dump invariants stay intact). The store top-up only touches
            # lanes bound to this actor and never removes scopes.
            top_up = getattr(self.identities, 'top_up', None)
            if top_up is not None:
                await resolved(top_up(actor))
                identity = await resolved(self.identities.get(actor))
        if identity is None and self.auto_trust is not None:
            identity = await resolved(self.auto_trust(hass, actor, user))
        if (user is None or not user.is_active or identity is None
                or not identity.enabled or identity.kind not in {"human", "technical"}
                or scope not in identity.scopes):
            raise AccessDenied()
        # HA read-only membership is authoritative, not a supplied role.
        if scope.endswith((":write", ":delete", ":manage")) and any(
                group.id == "system-read-only" for group in user.groups):
            raise AccessDenied()
        if identity.kind == "human" and identity.subject == subject:
            return identity
        if not await resolved(self.grants.allows(actor, subject, scope, datetime.now(timezone.utc))):
            raise AccessDenied()
        return identity


class PersistentIdentities:
    """Every lookup is freshly queued on the database owner thread."""
    def __init__(self, runtime):
        self.runtime = runtime

    async def get(self, actor):
        return await self.runtime.worker(self.runtime.db.identity, actor)

    async def top_up(self, actor):
        return await self.runtime.worker(self.runtime.db.top_up_auto_trust_scopes, actor)

    async def legacy_row(self, subject):
        return await self.runtime.worker(self.runtime.db.subject_row, subject)


class PersistentGrants:
    def __init__(self, runtime):
        self.runtime = runtime

    async def allows(self, actor, subject, scope, now):
        return await self.runtime.worker(self.runtime.db.allows, actor, subject, scope, now)
