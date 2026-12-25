import os
import shutil

from apkmirror import Version
from apps.common.apkpure import download_apkpure_bundle, list_version_names
from apps.common.bundle import require_arm64_bundle, verify_bundle_signature_sha1
from apps.newx import policy, variants
from apps.shared import (
    PIKO_PATCHES,
    X_SWIPE_PATCHES,
    apkm_input_for,
    ensure_build_cache,
)
from build_metadata import format_newx_release_notes
from download_bins import (
    download_apksig,
    download_morphe_cli,
    download_piko_patches,
    download_x_swipe_patches,
)
from utils import panic, publish_release, report_to_telegram

APP_ID = "newx"


def resolve_version(
    supported_versions: tuple[str, ...],
    manual_version: str | None = None,
) -> Version:
    if manual_version:
        return Version(version=manual_version, link="")

    pinned = policy.resolve_pinned_version(supported_versions)
    if os.environ.get("LOCAL_APK"):
        return Version(version=pinned, link="")

    available = list_version_names(policy.PACKAGE_NAME)
    if pinned in available:
        return Version(version=pinned, link="")

    ordered = sorted(supported_versions, key=policy.parse_version_tuple, reverse=True)
    for version_name in ordered:
        if version_name in available:
            return Version(version=version_name, link="")

    panic(
        f"Could not find a supported NewX version on APKPure "
        f"(supported: {', '.join(ordered)})"
    )


def process(
    latest_version: Version,
    supported_versions: tuple[str, ...],
    patches_release: dict,
    *,
    manual_version: str | None = None,
    x_swipe_release: dict | None = None,
) -> None:
    if manual_version is None and latest_version.version not in supported_versions:
        allowed = ", ".join(supported_versions)
        panic(
            f"Unsupported X version {latest_version.version} for Piko NewX. "
            f"Supported builds: {allowed}"
        )

    bundle_input = apkm_input_for(APP_ID, latest_version.version)
    ensure_build_cache()
    download_apksig()

    local_apk = os.environ.get("LOCAL_APK")
    if local_apk:
        shutil.copyfile(local_apk, bundle_input)
        if not os.path.exists(bundle_input):
            panic(f"Failed to copy LOCAL_APK bundle: {bundle_input}")
        require_arm64_bundle(bundle_input)
        verify_bundle_signature_sha1(bundle_input, policy.EXPECTED_SIGNATURE_SHA1)
    else:
        download_apkpure_bundle(
            policy.PACKAGE_NAME,
            latest_version.version,
            bundle_input,
            expected_signature_sha1=policy.EXPECTED_SIGNATURE_SHA1,
        )
    if not os.path.exists(bundle_input):
        panic(f"Failed to download X apk bundle: {bundle_input}")

    download_morphe_cli(include_prereleases=True)
    download_piko_patches(include_prereleases=True, version=patches_release["tag_name"])

    patch_files = [PIKO_PATCHES]
    x_swipe_tag = None
    x_swipe_url = None
    if x_swipe_release is not None:
        x_swipe_tag = x_swipe_release["tag_name"]
        x_swipe_url = x_swipe_release["html_url"]
        download_x_swipe_patches(include_prereleases=True, version=x_swipe_tag)
        patch_files.append(X_SWIPE_PATCHES)

    message = format_newx_release_notes(
        app_version=latest_version.version,
        patches_tag=patches_release["tag_name"],
        patches_url=patches_release["html_url"],
        patches_source=policy.PATCHES_SOURCE,
        x_swipe_tag=x_swipe_tag,
        x_swipe_url=x_swipe_url,
    )

    output_files = variants.build_apks(
        latest_version,
        patch_files,
        bundle_input,
    )

    if os.environ.get("SKIP_PUBLISH") == "1":
        print("SKIP_PUBLISH=1, skipping GitHub release and Telegram notification")
        return

    tag = policy.release_tag(latest_version.version)
    publish_release(
        tag,
        output_files,
        message,
        f"NewX {latest_version.version}",
        mark_latest=True,
    )
    report_to_telegram(tag=tag)
