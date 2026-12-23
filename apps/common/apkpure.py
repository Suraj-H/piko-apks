from dataclasses import dataclass
import hashlib
import json
import os
import struct
import time
import zlib

import requests

from apps.common.bundle import require_arm64_bundle, verify_bundle_signature_sha1

APKPURE_VERSIONS_URL = "https://api.pureapk.com/m/v3/cms/app_version"
APKPURE_HEADERS = {
    "x-cv": "3172501",
    "x-sv": "29",
    "x-abis": "arm64-v8a",
    "x-gp": "1",
}
_ARM64_SPLIT_MARKERS = ("arm64_v8a", "arm64-v8a", "config.arm64")
_OTHER_ABI_MARKERS = ("armeabi_v7a", "armeabi-v7a", "config.armeabi", "x86_64", "config.x86")


class ApkPureError(Exception):
    pass


@dataclass(frozen=True)
class ApkpureRelease:
    package_name: str
    version_name: str
    version_code: int | None
    signature_sha1: str
    file_sha1: str
    file_size: int
    asset_type: str
    download_url: str


@dataclass(frozen=True)
class RemoteBundleInfo:
    has_arm64: bool | None
    abis: tuple[str, ...]
    outer_entries: tuple[str, ...]


def _decode_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, pos
        shift += 7


def _parse_proto(buf: bytes) -> list[tuple[int, int, int | bytes]] | None:
    pos = 0
    end = len(buf)
    fields: list[tuple[int, int, int | bytes]] = []
    while pos < end:
        try:
            tag, pos = _decode_varint(buf, pos)
        except IndexError:
            return None
        field_num = tag >> 3
        wire_type = tag & 7
        if field_num == 0:
            return None
        if wire_type == 0:
            try:
                value, pos = _decode_varint(buf, pos)
            except IndexError:
                return None
            fields.append((field_num, wire_type, value))
        elif wire_type == 2:
            try:
                length, pos = _decode_varint(buf, pos)
            except IndexError:
                return None
            if pos + length > end:
                return None
            fields.append((field_num, wire_type, buf[pos : pos + length]))
            pos += length
        elif wire_type == 1:
            if pos + 8 > end:
                return None
            fields.append((field_num, wire_type, buf[pos : pos + 8]))
            pos += 8
        elif wire_type == 5:
            if pos + 4 > end:
                return None
            fields.append((field_num, wire_type, buf[pos : pos + 4]))
            pos += 4
        else:
            return None
    return fields


def _field_map(buf: bytes) -> dict[int, list[int | bytes]]:
    parsed = _parse_proto(buf)
    if not parsed:
        return {}
    mapping: dict[int, list[int | bytes]] = {}
    for field_num, _wire_type, value in parsed:
        mapping.setdefault(field_num, []).append(value)
    return mapping


def _first_bytes(mapping: dict[int, list[int | bytes]], field_num: int) -> bytes:
    values = mapping.get(field_num)
    if values and isinstance(values[0], bytes):
        return values[0]
    return b""


def _first_int(mapping: dict[int, list[int | bytes]], field_num: int) -> int:
    values = mapping.get(field_num)
    if values and isinstance(values[0], int):
        return values[0]
    return 0


def _get_with_retry(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int | tuple[int, int] = 30,
    retries: int = 3,
    stream: bool = False,
) -> requests.Response:
    last_error = "unknown error"
    for attempt in range(retries):
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=timeout,
                stream=stream,
                allow_redirects=True,
            )
            if response.ok:
                return response
            last_error = f"HTTP {response.status_code}"
            response.close()
        except requests.RequestException as error:
            last_error = str(error)
        if attempt < retries - 1:
            print(f"APKPure request failed ({last_error}), retrying...")
            time.sleep(2 * (attempt + 1))
    raise ApkPureError(f"APKPure request to {url} failed: {last_error}")


def list_releases(package_name: str, *, abis: str = "arm64-v8a") -> list[ApkpureRelease]:
    headers = {**APKPURE_HEADERS, "x-abis": abis}
    url = f"{APKPURE_VERSIONS_URL}?hl=en-US&package_name={package_name}"
    response = _get_with_retry(url, headers=headers, timeout=30)
    try:
        payload = response.content
    finally:
        response.close()

    top = _field_map(payload)
    p1 = _field_map(_first_bytes(top, 1))
    p7 = _field_map(_first_bytes(p1, 7))
    if not p7.get(2):
        raise ApkPureError(f"Unexpected APKPure response structure for {package_name}")

    releases: list[ApkpureRelease] = []
    for card_bytes in p7.get(2, []):
        if not isinstance(card_bytes, bytes):
            continue
        card = _field_map(card_bytes)
        for c3_bytes in card.get(3, []):
            if not isinstance(c3_bytes, bytes):
                continue
            c3 = _field_map(c3_bytes)
            for app_bytes in c3.get(2, []):
                if not isinstance(app_bytes, bytes):
                    continue
                app = _field_map(app_bytes)
                pkg = _first_bytes(app, 4).decode("utf-8", "replace")
                version_name = _first_bytes(app, 6).decode("utf-8", "replace")
                if pkg != package_name or not version_name:
                    continue
                asset = _field_map(_first_bytes(app, 24))
                download_url = _first_bytes(asset, 9).decode("utf-8", "replace")
                if not download_url.startswith("http"):
                    continue
                vc_raw = _first_bytes(app, 5).decode("utf-8", "replace")
                version_code = int(vc_raw) if vc_raw.isdigit() else None
                releases.append(
                    ApkpureRelease(
                        package_name=pkg,
                        version_name=version_name,
                        version_code=version_code,
                        signature_sha1=_first_bytes(app, 7).decode("utf-8", "replace").lower(),
                        file_sha1=_first_bytes(asset, 3).decode("utf-8", "replace").lower(),
                        file_size=_first_int(asset, 4),
                        asset_type=_first_bytes(asset, 8).decode("utf-8", "replace").upper(),
                        download_url=download_url,
                    )
                )
    return releases


def list_version_names(package_name: str) -> set[str]:
    return {release.version_name for release in list_releases(package_name)}


def _read_range(url: str, start: int, end: int) -> bytes:
    response = _get_with_retry(
        url,
        headers={"Range": f"bytes={start}-{end}"},
        timeout=20,
        retries=2,
    )
    try:
        if response.status_code != 206:
            raise ApkPureError(f"Expected HTTP 206 for Range request, got {response.status_code}")
        return response.content
    finally:
        response.close()


def _parse_central_directory(
    url: str,
    base_offset: int,
    zip_size: int,
    tail_size: int = 65536,
) -> dict[str, tuple[int, int, int, int]] | None:
    tail_len = min(zip_size, tail_size)
    if tail_len < 22:
        return None
    tail_start = zip_size - tail_len
    tail = _read_range(url, base_offset + tail_start, base_offset + zip_size - 1)
    eocd_pos = tail.rfind(b"PK\x05\x06")
    if eocd_pos < 0 or eocd_pos + 22 > len(tail):
        return None
    cd_size, cd_offset = struct.unpack_from("<II", tail, eocd_pos + 12)
    if cd_offset == 0xFFFFFFFF or cd_size == 0xFFFFFFFF:
        return None
    if cd_offset >= tail_start and cd_offset + cd_size <= zip_size:
        cd = tail[cd_offset - tail_start : cd_offset - tail_start + cd_size]
    else:
        cd = _read_range(url, base_offset + cd_offset, base_offset + cd_offset + cd_size - 1)

    entries: dict[str, tuple[int, int, int, int]] = {}
    pos = 0
    while pos + 46 <= len(cd) and cd[pos : pos + 4] == b"PK\x01\x02":
        comp_method = struct.unpack_from("<H", cd, pos + 10)[0]
        comp_size, uncomp_size = struct.unpack_from("<II", cd, pos + 20)
        fn_len, extra_len, cmt_len = struct.unpack_from("<HHH", cd, pos + 28)
        lfh_off = struct.unpack_from("<I", cd, pos + 42)[0]
        name_end = pos + 46 + fn_len
        if name_end > len(cd):
            break
        name = cd[pos + 46 : name_end].decode("utf-8", "replace")
        entries[name] = (lfh_off, comp_method, comp_size, uncomp_size)
        pos = name_end + extra_len + cmt_len
    return entries


def _read_zip_entry(url: str, info: tuple[int, int, int, int]) -> bytes:
    lfh_off, comp_method, comp_size, _uncomp_size = info
    hdr = _read_range(url, lfh_off, lfh_off + 29)
    if len(hdr) < 30 or hdr[:4] != b"PK\x03\x04":
        raise ApkPureError("Invalid ZIP local file header")
    fn_len, extra_len = struct.unpack_from("<HH", hdr, 26)
    data_off = lfh_off + 30 + fn_len + extra_len
    raw = _read_range(url, data_off, data_off + comp_size - 1)
    if comp_method == 0:
        return raw
    if comp_method == 8:
        return zlib.decompress(raw, -15)
    raise ApkPureError(f"Unsupported ZIP compression method: {comp_method}")


def _extract_abis_from_names(names: list[str] | tuple[str, ...]) -> set[str]:
    abis: set[str] = set()
    for name in names:
        lowered = name.lower()
        if lowered.startswith("lib/"):
            parts = lowered.split("/")
            if len(parts) >= 3 and parts[1]:
                abis.add(parts[1])
        elif lowered.startswith("config.") and lowered.endswith(".apk"):
            if "arm64_v8a" in lowered or "arm64-v8a" in lowered:
                abis.add("arm64-v8a")
            elif "armeabi_v7a" in lowered or "armeabi-v7a" in lowered:
                abis.add("armeabi-v7a")
            elif "x86_64" in lowered:
                abis.add("x86_64")
            elif "x86" in lowered:
                abis.add("x86")
    return abis


def _pick_remote_base_apk(
    url: str,
    entries: dict[str, tuple[int, int, int, int]],
) -> str | None:
    if "manifest.json" in entries:
        try:
            manifest = json.loads(_read_zip_entry(url, entries["manifest.json"]).decode("utf-8"))
        except (ApkPureError, ValueError, UnicodeDecodeError):
            manifest = {}
        for split in manifest.get("split_apks") or []:
            split_file = split.get("file")
            if split.get("id") == "base" and split_file in entries:
                return str(split_file)
        pkg = manifest.get("package_name")
        if pkg and f"{pkg}.apk" in entries:
            return f"{pkg}.apk"

    if "base.apk" in entries:
        return "base.apk"

    top_level_apks = [n for n in entries if n.endswith(".apk") and "/" not in n]
    non_config = [n for n in top_level_apks if not n.startswith("config.")]
    if len(non_config) == 1:
        return non_config[0]
    if len(top_level_apks) == 1:
        return top_level_apks[0]
    return None


def inspect_remote_bundle(release: ApkpureRelease) -> RemoteBundleInfo:
    if release.file_size <= 0:
        return RemoteBundleInfo(has_arm64=None, abis=(), outer_entries=())
    try:
        entries = _parse_central_directory(release.download_url, 0, release.file_size)
        if not entries:
            return RemoteBundleInfo(has_arm64=None, abis=(), outer_entries=())

        outer_names = tuple(entries.keys())
        abis = _extract_abis_from_names(outer_names)

        # Some XAPKs (e.g. Instagram) bundle native libs inside the base APK
        # rather than a config.arm64_v8a.apk split.
        if not abis and any(n.endswith(".apk") for n in outer_names):
            base_apk = _pick_remote_base_apk(release.download_url, entries)
            if base_apk and entries[base_apk][1] == 0:
                lfh_off, _method, _csize, usize = entries[base_apk]
                hdr = _read_range(release.download_url, lfh_off, lfh_off + 29)
                if len(hdr) >= 30 and hdr[:4] == b"PK\x03\x04":
                    fn_len, extra_len = struct.unpack_from("<HH", hdr, 26)
                    base_start = lfh_off + 30 + fn_len + extra_len
                    inner = _parse_central_directory(
                        release.download_url,
                        base_start,
                        usize,
                        tail_size=131072,
                    )
                    if inner:
                        abis = _extract_abis_from_names(tuple(inner.keys()))

        if abis:
            return RemoteBundleInfo(
                has_arm64=("arm64-v8a" in abis),
                abis=tuple(sorted(abis)),
                outer_entries=outer_names,
            )

        # Fallback for split/APK naming without standard lib/ or config.<abi> entries.
        lowered_names = [n.lower() for n in outer_names]
        if any(any(m in n for m in _ARM64_SPLIT_MARKERS) for n in lowered_names):
            return RemoteBundleInfo(has_arm64=True, abis=("arm64-v8a",), outer_entries=outer_names)
        if any(any(m in n for m in _OTHER_ABI_MARKERS) for n in lowered_names):
            return RemoteBundleInfo(has_arm64=False, abis=(), outer_entries=outer_names)
        return RemoteBundleInfo(has_arm64=None, abis=(), outer_entries=outer_names)
    except ApkPureError:
        return RemoteBundleInfo(has_arm64=None, abis=(), outer_entries=())


def select_arm64_release(
    package_name: str,
    version_name: str,
    *,
    expected_signature_sha1: str | None = None,
    preferred_version_code: int | None = None,
) -> ApkpureRelease:
    candidates = [
        release
        for release in list_releases(package_name)
        if release.version_name == version_name
    ]
    if not candidates:
        raise ApkPureError(f"Version {version_name} of {package_name} not found on APKPure")

    if expected_signature_sha1:
        expected = expected_signature_sha1.lower()
        signed = [r for r in candidates if r.signature_sha1 == expected]
        if not signed:
            found = sorted({r.signature_sha1 or "none" for r in candidates})
            raise ApkPureError(
                f"APKPure signature mismatch for {package_name} {version_name}: "
                f"expected {expected}, got {found}"
            )
        candidates = signed

    candidates.sort(
        key=lambda r: (
            0 if r.asset_type == "XAPK" else 1,
            0 if (preferred_version_code is not None and r.version_code == preferred_version_code) else 1,
            -(r.version_code or 0),
        )
    )

    unknown_candidates: list[ApkpureRelease] = []
    for candidate in candidates:
        info = inspect_remote_bundle(candidate)
        if info.has_arm64 is True:
            print(
                f"Selected APKPure {candidate.asset_type} for {package_name} "
                f"{version_name} (vc={candidate.version_code}, abis={','.join(info.abis) or 'arm64-v8a'}, "
                f"size={candidate.file_size})"
            )
            return candidate
        if info.has_arm64 is None:
            unknown_candidates.append(candidate)

    if unknown_candidates:
        selected = unknown_candidates[0]
        print(
            f"Remote ABI probe inconclusive for {package_name} {version_name}; "
            f"falling back to vc={selected.version_code} (will verify arm64 after download)"
        )
        return selected

    raise ApkPureError(
        f"No arm64-v8a artifact found on APKPure for {package_name} {version_name}"
    )


def download_apkpure_bundle(
    package_name: str,
    version_name: str,
    dest: str,
    *,
    expected_signature_sha1: str | None = None,
    preferred_version_code: int | None = None,
) -> ApkpureRelease:
    release = select_arm64_release(
        package_name,
        version_name,
        expected_signature_sha1=expected_signature_sha1,
        preferred_version_code=preferred_version_code,
    )

    dir_name = os.path.dirname(dest)
    if dir_name:
        os.makedirs(dir_name, exist_ok=True)
    part_path = f"{dest}.part"
    if os.path.exists(part_path):
        os.unlink(part_path)

    print(
        f"Downloading {package_name} {version_name} from APKPure "
        f"(vc={release.version_code}, type={release.asset_type}, size={release.file_size})"
    )
    response = _get_with_retry(
        release.download_url,
        timeout=(30, 600),
        retries=3,
        stream=True,
    )
    hasher = hashlib.sha1()
    bytes_written = 0
    try:
        with open(part_path, "wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)
                    hasher.update(chunk)
                    bytes_written += len(chunk)
    except Exception:
        if os.path.exists(part_path):
            os.unlink(part_path)
        raise
    finally:
        response.close()

    if release.file_size > 0 and bytes_written != release.file_size:
        os.unlink(part_path)
        raise ApkPureError(
            f"Size mismatch for {package_name} {version_name}: "
            f"expected {release.file_size}, got {bytes_written}"
        )

    actual_sha1 = hasher.hexdigest().lower()
    if release.file_sha1 and actual_sha1 != release.file_sha1:
        os.unlink(part_path)
        raise ApkPureError(
            f"SHA-1 mismatch for {package_name} {version_name}: "
            f"expected {release.file_sha1}, got {actual_sha1}"
        )

    os.replace(part_path, dest)
    require_arm64_bundle(dest)

    if expected_signature_sha1:
        try:
            verify_bundle_signature_sha1(dest, expected_signature_sha1)
        except Exception as error:
            if os.path.exists(dest):
                os.unlink(dest)
            raise ApkPureError(
                f"APK signature verification failed for {package_name} {version_name}: {error}"
            ) from error
        print(f"Verified signing cert SHA-1 for {package_name}: {expected_signature_sha1.lower()}")

    return release
