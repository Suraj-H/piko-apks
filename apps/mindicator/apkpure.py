from apps.common.apkpure import ApkPureError, download_apkpure_bundle
from apps.mindicator.policy import EXPECTED_SIGNATURE_SHA1, PACKAGE_NAME

__all__ = ["ApkPureError", "PACKAGE_NAME", "download_mindicator_bundle"]


def download_mindicator_bundle(version: str, dest: str) -> None:
    download_apkpure_bundle(
        PACKAGE_NAME,
        version,
        dest,
        expected_signature_sha1=EXPECTED_SIGNATURE_SHA1,
    )
