import re

import requests

from apkmirror import Version
from apps.shared import PIKO_PATCHES, extract_piko_target_versions

PACKAGE_NAME = "com.instagram.android"
EXPECTED_SIGNATURE_SHA1 = "c56fb7d591ba6704df047fd98f535372fea00211"

PIKO_CONSTANTS_PATH = (
    "patches/src/main/kotlin/app/crimera/patches/instagram/utils/Constants.kt"
)

FALLBACK_SUPPORTED_VERSIONS: tuple[str, ...] = ("435.0.0.37.76",)

_COMPATIBILITY_IG_START = "val COMPATIBILITY_INSTAGRAM ="


def parse_version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def fetch_supported_versions(piko_ref: str) -> tuple[str, ...]:
    url = (
        f"https://raw.githubusercontent.com/crimera/piko/{piko_ref}/"
        f"{PIKO_CONSTANTS_PATH}"
    )
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as error:
        print(
            f"Failed to fetch piko Instagram supported versions from {piko_ref}: {error}"
        )
        return FALLBACK_SUPPORTED_VERSIONS

    versions = extract_piko_target_versions(response.text, _COMPATIBILITY_IG_START)
    if not versions:
        print(
            "Failed to parse piko COMPATIBILITY_INSTAGRAM block, using fallback versions"
        )
        return FALLBACK_SUPPORTED_VERSIONS

    return versions


def fetch_preferred_version_code(piko_ref: str, version_name: str) -> int | None:
    url = (
        f"https://raw.githubusercontent.com/crimera/piko/{piko_ref}/"
        f"{PIKO_CONSTANTS_PATH}"
    )
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
    except requests.RequestException:
        return None

    # Match only within the AppTarget(...) containing version_name (allowing nested mapOf(...)).
    pattern = (
        rf'version\s*=\s*"{re.escape(version_name)}"'
        r"(?:(?!AppTarget\().)*?"
        r"ARM64_V8A\s+to\s+(\d+)"
    )
    match = re.search(pattern, response.text, re.DOTALL)
    return int(match.group(1)) if match else None


def get_best_buildable_version(
    versions: list[Version],
    supported: tuple[str, ...],
) -> Version | None:
    by_name = {version.version: version for version in versions}
    ordered = sorted(supported, key=parse_version_tuple, reverse=True)
    for version_name in ordered:
        if version_name in by_name:
            return by_name[version_name]
    return None


def release_tag(version_name: str) -> str:
    return f"ig-{version_name}"
