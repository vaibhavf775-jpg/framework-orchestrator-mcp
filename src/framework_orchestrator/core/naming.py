"""Identifier case conversion shared by rendering and the locator editors."""


def snake_case(name: str) -> str:
    """PascalCase or camelCase to snake_case: `LoginPage` -> `login_page`, `APIKey` -> `api_key`."""
    out: list[str] = []
    for i, char in enumerate(name):
        if char.isupper() and i and name[i - 1] != "_":
            after_lower = not name[i - 1].isupper()
            before_lower = i + 1 < len(name) and name[i + 1].islower()
            if after_lower or before_lower:
                out.append("_")
        out.append(char.lower())
    return "".join(out)
