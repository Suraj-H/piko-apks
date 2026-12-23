from apkmirror import Version
from apps.shared import MORPHE_CLI
from utils import patch_apk

COMMON_INCLUDES = [
    "Disable ads",
    "Download media",
    "Add settings",
    "Disable video autoplay",
    "Hide suggested content",
    "Improve image viewing",
    "Open links externally",
    "Disable screenshot detection",
    "Unlock developer options",
]


def build_apks(latest_version: Version, patch_files: list[str], apkm: str) -> list[str]:
    version = latest_version.version
    arch = "arm64-v8a"
    outputs = [
        f"instagram-piko-v{version}-{arch}.apk",
        f"instagram-piko-amoled-v{version}-{arch}.apk",
    ]

    # pipeline.py already enforces the exact supported versionName, arm64-v8a,
    # and Meta's verified v3 signing lineage. APKPure serves a different DPI
    # split versionCode (e.g. 386421837 vs 386421780) for the same versionName,
    # so -f avoids Morphe skipping every patch; patch_apk asserts appliedPatches.
    patch_apk(
        MORPHE_CLI,
        patch_files,
        apkm,
        includes=COMMON_INCLUDES,
        excludes=["Theme"],
        out=outputs[0],
        force_compat=True,
    )

    patch_apk(
        MORPHE_CLI,
        patch_files,
        apkm,
        includes=["Theme", *COMMON_INCLUDES],
        excludes=[],
        out=outputs[1],
        patch_options={"Theme": {"amoled": True}},
        force_compat=True,
    )

    return outputs
