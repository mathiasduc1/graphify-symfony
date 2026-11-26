import re

HEADER = re.compile(r"^\s+(\S+)\s+Token Type\s*$")
CLASS_LIKE = re.compile(r"^\s+(\S+)\s+class-like\s*$")


def parse_layer_table(output: str, default_layer: str | None = None) -> dict[str, list[str]]:
    membership: dict[str, list[str]] = {}
    current = default_layer
    for line in output.splitlines():
        header = HEADER.match(line)
        if header:
            current = header.group(1)
            membership.setdefault(current, [])
            continue
        token = CLASS_LIKE.match(line)
        if token and current:
            membership.setdefault(current, []).append(token.group(1))
    return membership
