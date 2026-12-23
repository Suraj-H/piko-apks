import json
import os
import subprocess
import tempfile
import zipfile

from utils import panic

ARM64_MARKERS = (
    "arm64_v8a",
    "arm64-v8a",
    "config.arm64",
)


def _zip_has_arm64_entries(archive: zipfile.ZipFile) -> bool:
    for name in archive.namelist():
        lowered = name.lower()
        if lowered.startswith("lib/arm64-v8a/"):
            return True
        if any(marker in lowered for marker in ARM64_MARKERS):
            return True
    return False


def _pick_base_apk_name(archive: zipfile.ZipFile) -> str | None:
    names = archive.namelist()
    if "manifest.json" in names:
        try:
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            manifest = {}
        for split in manifest.get("split_apks") or []:
            if split.get("id") == "base" and split.get("file") in names:
                return str(split["file"])
        pkg = manifest.get("package_name")
        if pkg and f"{pkg}.apk" in names:
            return f"{pkg}.apk"

    if "base.apk" in names:
        return "base.apk"

    top_level_apks = [
        name for name in names if name.endswith(".apk") and "/" not in name
    ]
    non_config = [name for name in top_level_apks if not name.startswith("config.")]
    if len(non_config) == 1:
        return non_config[0]
    if len(top_level_apks) == 1:
        return top_level_apks[0]
    return None


def bundle_has_arm64(path: str) -> bool:
    with zipfile.ZipFile(path, "r") as archive:
        if _zip_has_arm64_entries(archive):
            return True

        # Apps like Instagram ship arm64 native libraries inside the base APK
        # rather than a separate config.arm64_v8a.apk split.
        base_apk = _pick_base_apk_name(archive)
        if base_apk is None:
            return False

        with tempfile.TemporaryFile() as temp_apk:
            with archive.open(base_apk, "r") as src:
                while chunk := src.read(1024 * 1024):
                    temp_apk.write(chunk)
            temp_apk.seek(0)
            with zipfile.ZipFile(temp_apk, "r") as nested:
                return _zip_has_arm64_entries(nested)


def require_arm64_bundle(path: str) -> None:
    if not bundle_has_arm64(path):
        panic(
            f"Downloaded bundle {path} has no arm64 / config.arm64_v8a split; "
            "refusing to build"
        )


def ensure_verify_apk_cert() -> None:
    if os.path.exists("scripts/VerifyApkCert.class"):
        return
    if not os.path.exists("bins/apksig.jar"):
        raise FileNotFoundError(
            "bins/apksig.jar is missing; run download_apksig() first"
        )
    subprocess.run(
        ["javac", "-cp", "bins/apksig.jar", "scripts/VerifyApkCert.java"],
        check=True,
    )


def _read_apk_signer_sha1s(apk_path: str) -> list[str]:
    ensure_verify_apk_cert()
    result = subprocess.run(
        ["java", "-cp", "bins/apksig.jar:scripts", "VerifyApkCert", apk_path],
        check=True,
        capture_output=True,
        text=True,
    )
    return [
        line.strip().lower()
        for line in result.stdout.splitlines()
        if line.strip()
    ]


def verify_bundle_signature_sha1(bundle_path: str, expected_sha1: str) -> str:
    """Verify the base APK (or standalone APK) is signed by expected_sha1."""
    expected = expected_sha1.lower()
    with zipfile.ZipFile(bundle_path, "r") as archive:
        names = archive.namelist()
        if "AndroidManifest.xml" in names and not any(n.endswith(".apk") for n in names):
            certs = _read_apk_signer_sha1s(bundle_path)
        else:
            base_apk = _pick_base_apk_name(archive)
            if base_apk is None:
                raise ValueError(f"Could not locate base APK inside {bundle_path}")
            with tempfile.NamedTemporaryFile(suffix=".apk") as temp_apk:
                with archive.open(base_apk, "r") as src:
                    while chunk := src.read(1024 * 1024):
                        temp_apk.write(chunk)
                temp_apk.flush()
                certs = _read_apk_signer_sha1s(temp_apk.name)

    if expected not in certs:
        raise ValueError(
            f"Signature mismatch for {bundle_path}: expected {expected}, "
            f"got {certs}"
        )
    return expected
