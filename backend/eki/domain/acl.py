"""Access control: which scopes a role may query. Pure logic, decided server-side only."""

from eki.domain.models import Role, Scope

_ROLE_SCOPES: dict[Role, frozenset[Scope]] = {
    Role.IT: frozenset({Scope.PUBLIC, Scope.IT}),
    Role.RH: frozenset({Scope.PUBLIC, Scope.RH}),
    Role.ADMIN: frozenset({Scope.PUBLIC, Scope.IT, Scope.RH}),
}


def allowed_scopes(role: Role) -> set[Scope]:
    """Scopes the role may search. Unknown roles get nothing (fail closed)."""
    return set(_ROLE_SCOPES.get(role, frozenset()))


def can_access(role: Role, scope: Scope) -> bool:
    return scope in allowed_scopes(role)
