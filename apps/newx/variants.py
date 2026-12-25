from apkmirror import Version
from apps.newx.policy import (
    DEFAULT_EXCLUDES,
    TWITTER_BRANDING_PATCH,
    X_SWIPE_EXCLUDES,
    X_SWIPE_INCLUDES,
)
from apps.shared import MORPHE_CLI, PIKO_PATCHES, X_SWIPE_PATCHES
from utils import PatchBundle, patch_apk


def build_apks(latest_version: Version, patch_files: list[str], bundle_path: str) -> list[str]:
    version = latest_version.version
    outputs = [
        f"x-newx-v{version}.apk",
        f"twitter-newx-v{version}.apk",
    ]
    piko_path = patch_files[0] if patch_files else PIKO_PATCHES
    x_swipe_path = patch_files[1] if len(patch_files) > 1 else None

    def make_bundles(*, twitter_branding: bool) -> list[PatchBundle]:
        if twitter_branding:
            # The branding patch is disabled by default in Piko, so it must be
            # enabled explicitly; leaving it out of excludes is not enough.
            piko_bundle = PatchBundle(
                path=piko_path,
                includes=(TWITTER_BRANDING_PATCH,),
                excludes=tuple(
                    patch for patch in DEFAULT_EXCLUDES if patch != TWITTER_BRANDING_PATCH
                ),
            )
        else:
            piko_bundle = PatchBundle(
                path=piko_path,
                excludes=DEFAULT_EXCLUDES,
            )

        bundles = [piko_bundle]
        if x_swipe_path:
            bundles.append(
                PatchBundle(
                    path=x_swipe_path,
                    includes=X_SWIPE_INCLUDES,
                    excludes=X_SWIPE_EXCLUDES,
                )
            )
        return bundles

    patch_apk(
        MORPHE_CLI,
        patch_files,
        bundle_path,
        out=outputs[0],
        bundles=make_bundles(twitter_branding=False),
    )

    patch_apk(
        MORPHE_CLI,
        patch_files,
        bundle_path,
        out=outputs[1],
        bundles=make_bundles(twitter_branding=True),
    )

    return outputs
