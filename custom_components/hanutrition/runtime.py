"""Serialized worker owns SQLite connection for its entire lifetime."""
import asyncio
from concurrent.futures import ThreadPoolExecutor

from homeassistant.exceptions import HomeAssistantError

from .authorization import Authorizer, PersistentIdentities, PersistentGrants, resolved
from .database import NutritionDatabase
from .catalog import CatalogService
from .application import Application


class Unavailable(HomeAssistantError):
    def __init__(self):
        super().__init__("HANutrition: unavailable")


class Runtime:
    def __init__(self, path, directory):
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hanutrition")
        self.db = NutritionDatabase(path, directory)
        self.lock = asyncio.Lock()
        self.loaded = False
        self.closed = False
        self.authorizer = Authorizer(PersistentIdentities(self), PersistentGrants(self),
                                     auto_trust=self._auto_trust_identity)
        self.catalog = CatalogService(self)
        self.application = Application(self)

    async def _auto_trust_identity(self, hass, actor, user):
        """HAGym-parity trust hook: every active, non-read-only, non-system
        user owns exactly one deterministic diary lane (subject = HA user id).
        Never provisions for unknown/inactive/system users and never rebinds
        an existing identity; the normal scope/subject/grant checks then apply.
        """
        from .authorization import AUTO_TRUST_HUMAN_SCOPES, Identity
        if user is None or not getattr(user, 'is_active', False):
            return None
        if getattr(user, 'system_generated', False):
            return None
        if any(group.id == 'system-read-only' for group in (getattr(user, 'groups', None) or [])):
            return None
        name = getattr(user, 'name', None) or actor
        provisioned = await self.worker(self.db.auto_provision_human, actor, name)
        if provisioned is False:
            return await self.worker(self.db.identity, actor)
        return Identity('human', actor, frozenset(AUTO_TRUST_HUMAN_SCOPES), True)

    async def trust_identity(self, hass, actor):
        """HAGym-parity identity resolution: provisions the caller's own lane
        on first trusted contact; plain lookup when auto-trust is off or the
        caller is ineligible."""
        if self.authorizer.auto_trust is None or not actor:
            return await self.worker(self.db.identity, actor)
        user = await hass.auth.async_get_user(actor)
        return await self.authorizer.auto_trust(hass, actor, user)

    async def worker(self, fn, *args):
        future = asyncio.get_running_loop().run_in_executor(self.executor, fn, *args)
        cancelled = False
        while True:
            try:
                result = await asyncio.shield(future)
                break
            except asyncio.CancelledError:
                if future.done():
                    raise  # Worker itself aborted, or already drained: never spin on a cancelled Future.
                cancelled = True
            except Exception:
                if cancelled:
                    raise asyncio.CancelledError from None
                raise
        if cancelled:
            raise asyncio.CancelledError
        return result

    async def open(self):
        try:
            await self.worker(self.db.initialize)
            self.loaded = True
        except BaseException:
            await self.worker(self.db.close)
            self.executor.shutdown(wait=True)
            raise

    async def close(self):
        async with self.lock:
            if self.closed:
                return
            self.loaded = False
            try:
                await self.worker(self.db.close)
            finally:
                self.executor.shutdown(wait=True)
                self.closed = True

    async def execute(self, hass, call, operation, fn):
        async with self.lock:
            if not self.loaded:
                raise Unavailable()
            subject = call.data.get("subject")
            await self.authorizer.authorize(
                hass, getattr(getattr(call, "context", None), "user_id", None),
                subject, operation)
            row = await resolved(self.authorizer.identities.legacy_row(subject))
            if not isinstance(row, int) or row <= 0:
                from .authorization import AccessDenied
                raise AccessDenied()
            # No await between the current authorization decision and queued work.
            def work():
                from .authorization import AccessDenied
                if self.db.get_user_by_id(row) is None:
                    raise AccessDenied()
                self.db.actor_id = getattr(getattr(call, 'context', None), 'user_id', None)
                try:
                    return fn(self.db, row)
                finally:
                    self.db.actor_id = None
            try:
                return await self.worker(work)
            except HomeAssistantError:
                raise
            except Exception:
                raise Unavailable() from None
