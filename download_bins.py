import os
import re
import time

import requests

from github import api_headers
from utils import download

X_SHIM_VERSION = os.environ.get("X_SHIM_VERSION")
APKSIG_VERSION = os.environ.get("APKSIG_VERSION", "8.7.3")
X_SHIM_BUNDLE_URL = "https://gitlab.com/inotia00/x-shim/-/raw/main/patches-bundle.json"
MORPHE_PATCHES_REPO = "rushiranpise/morphe-patches"
PIKO_NEWX_REPO = "crimera/piko-newx"


def normalize_morphe_tag(tag: str) -> str:
    return tag.removeprefix("v")


def fetch_latest_x_shim_version() -> str:
    if X_SHIM_VERSION:
        return X_SHIM_VERSION

    response = requests.get(X_SHIM_BUNDLE_URL, timeout=30)
    response.raise_for_status()
    version = response.json().get("version")
    if not version:
        raise Exception("x-shim patches-bundle.json did not include a version")
    return str(version)


def get_latest_github_release(
    repo: str,
    include_prereleases: bool = False,
    version: str | None = None,
) -> dict:
    url = f"https://api.github.com/repos/{repo}/releases"
    response = None
    for attempt in range(3):
        response = requests.get(url, headers=api_headers(), timeout=30)
        if response.status_code == 200:
            break
        if attempt < 2:
            print(
                f"GitHub releases fetch for {repo} returned "
                f"{response.status_code}, retrying..."
            )
            time.sleep(2 * (attempt + 1))
    if response is None or response.status_code != 200:
        raise Exception(f"Failed to fetch github releases for {repo}")

    releases = [
        release
        for release in response.json()
        if include_prereleases or not release["prerelease"]
    ]
    if not releases:
        raise Exception(f"No releases found for {repo}")

    if version is not None:
        releases = [release for release in releases if release["tag_name"] == version]
        if not releases:
            raise Exception(f"No release found for version {version} in {repo}")

    return releases[0]


def download_release_asset(
    repo: str,
    regex: str,
    out_dir: str,
    filename=None,
    include_prereleases: bool = False,
    version=None,
):
    latest_release = get_latest_github_release(
        repo,
        include_prereleases=include_prereleases,
        version=version,
    )

    link = None
    for asset in latest_release["assets"]:
        name = asset["name"]
        if re.search(regex, name):
            link = asset["browser_download_url"]
            if filename is None:
                filename = name
            break

    if link is None:
        raise Exception(
            f"Failed to find asset matching {regex} "
            f"on release {latest_release['tag_name']}"
        )

    download(link, f"{out_dir.lstrip('/')}/{filename}")
    return latest_release


def get_latest_piko_release(include_prereleases: bool = True) -> dict:
    return get_latest_github_release("crimera/piko", include_prereleases=include_prereleases)


def download_morphe_cli(include_prereleases: bool = False):
    # MorpheApp/morphe-cli was renamed to MorpheApp/morphe-desktop upstream;
    # its release assets now use the morphe-desktop-*-all.jar naming.
    # GitHub's repo-rename redirect still resolves the old slug, but we
    # point at the current name directly rather than depend on that.
    print("Downloading morphe cli")
    download_release_asset(
        "MorpheApp/morphe-desktop",
        r"^morphe-(cli|desktop).*-all\.jar$",
        "bins",
        "morphe-cli.jar",
        include_prereleases=include_prereleases,
    )


def download_piko_patches(
    include_prereleases: bool = True,
    version: str | None = None,
):
    print("Downloading piko patches")
    return download_release_asset(
        "crimera/piko",
        r"^patches.*\.mpp$",
        "bins",
        "patches.mpp",
        include_prereleases=include_prereleases,
        version=version,
    )


def get_latest_morphe_patches_release(include_prereleases: bool = False) -> dict:
    return get_latest_github_release(
        MORPHE_PATCHES_REPO,
        include_prereleases=include_prereleases,
    )


def download_morphe_patches(version: str | None = None):
    print("Downloading morphe patches")
    return download_release_asset(
        MORPHE_PATCHES_REPO,
        r"^patches-.*\.mpp$",
        "bins",
        "morphe-patches.mpp",
        version=version,
    )


def download_x_shim(version: str | None = None):
    resolved_version = version or fetch_latest_x_shim_version()
    print(f"Downloading x-shim v{resolved_version}")
    url = (
        f"https://gitlab.com/inotia00/x-shim/-/releases/v{resolved_version}/downloads/"
        f"patches-{resolved_version}.mpp"
    )
    download(url, "bins/x-shim.mpp")
    return resolved_version


def get_latest_piko_newx_release(include_prereleases: bool = False) -> dict:
    return get_latest_github_release(
        PIKO_NEWX_REPO,
        include_prereleases=include_prereleases,
    )


def download_piko_newx_patches(version: str | None = None):
    print("Downloading piko-newx patches")
    return download_release_asset(
        PIKO_NEWX_REPO,
        r"^patches.*\.mpp$",
        "bins",
        "newx-patches.mpp",
        version=version,
    )


def fetch_piko_newx_bundle(ref: str) -> dict:
    url = f"https://raw.githubusercontent.com/{PIKO_NEWX_REPO}/{ref}/patches-bundle.json"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError(f"{PIKO_NEWX_REPO} patches-bundle.json must be a JSON object")
    return payload


def download_apksig(version: str = APKSIG_VERSION):
    print(f"Downloading apksig v{version}")
    url = (
        f"https://dl.google.com/android/maven2/com/android/tools/build/apksig/"
        f"{version}/apksig-{version}.jar"
    )
    download(url, "bins/apksig.jar")
