"""Server-owned department visibility rules for the demo accounts."""


FINANCE_MANAGER_USERNAME = "finance.manager@enterprise.local"


def visible_department_ids(
    *,
    username: str,
    department_id: str,
    is_admin: bool = False,
) -> set[str] | None:
    """Return the departments a non-admin may access, or None for admins."""

    if is_admin:
        return None

    departments = {department_id, "Global"}
    if username.casefold() == FINANCE_MANAGER_USERNAME:
        departments.add("General")
    return departments
