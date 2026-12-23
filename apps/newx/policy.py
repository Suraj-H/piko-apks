import requests

from apps.shared import extract_piko_target_versions

# NewX patches moved from the archived crimera/piko-newx repo into main Piko.
PACKAGE_NAME = "com.twitter.android"
EXPECTED_SIGNATURE_SHA1 = "40f3166bb567d3144bca7da466bb948b782270ea"
PATCHES_SOURCE = "crimera/piko"
PIKO_CONSTANTS_PATH = "patches/src/main/kotlin/app/crimera/patches/newx/utils/Constants.kt"

FALLBACK_SUPPORTED_VERSIONS: tuple[str, ...] = ("12.53.0-prod.01",)

_COMPATIBILITY_NEW_X_START = "val COMPATIBILITY_NEW_X ="

DEFAULT_EXCLUDES: tuple[str, ...] = (
    "NewX: Restore Twitter branding",
    "NewX: Browse tweet object",
    "NewX: Server error logging",
)

TWITTER_BRANDING_PATCH = "NewX: Restore Twitter branding"


def parse_version_tuple(version: str) -> tuple[int, ...]:
    base = version.split("-", maxsplit=1)[0]
    return tuple(int(part) for part in base.split("."))


def fetch_supported_versions(piko_ref: str) -> tuple[str, ...]:
    url = f"https://raw.githubusercontent.com/crimera/piko/{piko_ref}/{PIKO_CONSTANTS_PATH}"
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as error:
        print(f"Failed to fetch piko NewX supported versions from {piko_ref}: {error}")
        return FALLBACK_SUPPORTED_VERSIONS

    versions = extract_piko_target_versions(response.text, _COMPATIBILITY_NEW_X_START)
    if not versions:
        print("Failed to parse piko COMPATIBILITY_NEW_X block, using fallback versions")
        return FALLBACK_SUPPORTED_VERSIONS

    return versions


def resolve_pinned_version(
    supported_versions: tuple[str, ...],
    manual_version: str | None = None,
) -> str:
    if manual_version:
        return manual_version

    ordered = sorted(supported_versions, key=parse_version_tuple, reverse=True)
    if not ordered:
        raise ValueError("No piko-supported NewX X versions")
    return ordered[0]


def release_tag(version_name: str) -> str:
    return f"newx-{version_name}"
