"""Safe SQL identifier quoting for DuckDB."""


def quote_identifier(name: str) -> str:
    """Quote a SQL identifier, escaping embedded quotes."""
    if not name:
        raise ValueError("Identifier must not be empty")
    if "\x00" in name:
        raise ValueError("Identifier must not contain NUL characters")
    return '"' + name.replace('"', '""') + '"'
