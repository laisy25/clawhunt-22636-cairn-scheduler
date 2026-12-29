"""Authentication and role-based authorization."""

from __future__ import annotations

from dataclasses import dataclass

from .errors import CairnError

ROLE_ACTIONS = {
    "viewer": {
        "schedule:read",
        "run:read",
        "task:read",
        "audit:read",
    },
    "operator": {
        "schedule:read",
        "run:read",
        "task:read",
        "audit:read",
        "schedule:write",
        "schedule:trigger",
        "run:retry",
        "backfill:write",
        "task:lease",
    },
    "admin": {
        "schedule:read",
        "run:read",
        "task:read",
        "audit:read",
        "schedule:write",
        "schedule:trigger",
        "run:retry",
        "backfill:write",
        "task:lease",
        "member:write",
    },
}

ROLES = tuple(sorted(ROLE_ACTIONS))


@dataclass(frozen=True)
class AuthContext:
    """An authenticated identity bound to one tenant."""

    user: str
    tenant: str
    role: str


class Authorizer:
    def __init__(self, store):
        self.store = store
        self._cache = {}

    def authenticate(self, token, tenant=None):
        principal = self.store.get_principal(token)
        if principal is None or not principal["active"]:
            raise CairnError("unauthorized", "unknown or inactive token")
        memberships = {
            row["tenant_id"]: row["role"]
            for row in self.store.memberships(principal["id"])
        }
        if not memberships:
            raise CairnError("forbidden", "no tenant membership")
        if tenant is not None:
            if tenant not in memberships:
                raise CairnError("forbidden", "not a member of tenant")
            return AuthContext(principal["id"], tenant, memberships[tenant])
        if len(memberships) != 1:
            raise CairnError("ambiguous_tenant", "tenant is required")
        only_tenant, role = next(iter(memberships.items()))
        return AuthContext(principal["id"], only_tenant, role)

    def authorize(self, ctx, action):
        # Resolve the current membership on every decision.  The cache is
        # keyed by the current role so a downgrade or removal cannot reuse an
        # earlier grant, and a grant in one tenant cannot leak into another.
        role = self.store.role(ctx.tenant, ctx.user)
        if role is None:
            raise CairnError("forbidden", "not a member of tenant")
        key = (ctx.tenant, ctx.user, role, action)
        cached = self._cache.get(key)
        if cached is not None:
            if not cached:
                raise CairnError("forbidden", "permission denied")
            return
        allowed = action in ROLE_ACTIONS.get(role, set())
        self._cache[key] = allowed
        if not allowed:
            raise CairnError("forbidden", "permission denied")
