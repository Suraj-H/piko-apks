import os

from apps.common.bundle import require_arm64_bundle, verify_bundle_signature_sha1
from apps.mindicator.apkpure import ApkPureError, download_mindicator_bundle as download_apkpure
from apps.mindicator.policy import EXPECTED_SIGNATURE_SHA1
from apps.mindicator.uptodown import UptodownError, download_mindicator_bundle as download_uptodown
from utils import panic


def download_source_bundle(version: str, dest: str) -> None:
    if os.path.exists(dest):
        os.unlink(dest)

    apkpure_error: Exception | None = None
    try:
        download_apkpure(version, dest)
        return
    except ApkPureError as error:
        apkpure_error = error
        print(f"APKPure download failed: {error}")

    if os.path.exists(dest):
        os.unlink(dest)

    try:
        download_uptodown(version, dest)
        require_arm64_bundle(dest)
        verify_bundle_signature_sha1(dest, EXPECTED_SIGNATURE_SHA1)
        return
    except (UptodownError, ValueError) as error:
        if apkpure_error is not None:
            panic(
                f"Failed to download m-Indicator {version} from APKPure "
                f"({apkpure_error}) and Uptodown ({error})"
            )
        panic(f"Failed to download m-Indicator {version} from Uptodown: {error}")
