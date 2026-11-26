import json

PACKAGE = "symfony/dependency-injection"
# Minor versions whose compiled container is pinned by a real-compile fixture under tests/fixtures.
VERIFIED_MINORS = ("7.4", "8.1")


def dependency_injection_version(lock_text: str) -> str | None:
    lock = json.loads(lock_text)
    for package in lock.get("packages", []) + lock.get("packages-dev", []):
        if package.get("name") == PACKAGE:
            return package.get("version")
    return None


def version_warning(version: str | None) -> str | None:
    verified = ", ".join(VERIFIED_MINORS)
    if version is None:
        return f"warning: the {PACKAGE} version could not be read from composer.lock; this tool is verified on Symfony {verified}"
    minor = ".".join(version.lstrip("v").split(".")[:2])
    if minor in VERIFIED_MINORS:
        return None
    return f"warning: {PACKAGE} {version} ({minor}) is not verified; this tool is verified on Symfony {verified}: check the stack nodes against debug:container"
