"""Untrusted image sanitization and private image storage.

Sanitization (``sanitize``): size limit → magic-byte sniff (JPEG/PNG only; the filename and
the client's Content-Type are ignored) → header-only dimension and pixel limits before any
decode → single-frame check → Pillow ``verify`` → full decode → EXIF orientation applied →
pixels copied into a fresh image (drops EXIF, ICC, XMP, text chunks and every other
ancillary block) → re-encode as the same format → output size bound → re-open check.

Storage layout under ``AURA_UPLOAD_DIR`` (outside app/, never served by the static route):
    staging/   files being written for an upload in progress (random names)
    images/    committed or promoted images: ``<32 hex>.jpg|.png`` (server-generated)
    orphaned/  files moved here only by the operator CLI ``image-orphans --quarantine``

Files are only ever read through ``read_verified`` which checks the stored name against a
strict pattern, reads the bytes once and checks length and SHA-256 against the signed
manifest; the verified bytes are the bytes that are served (no check-then-read gap).
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import secrets
import warnings
from dataclasses import dataclass
from pathlib import Path

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_DIMENSION = 8192
MAX_PIXELS = 16_777_216            # 4096 x 4096
MAX_STORED_BYTES = 12 * 1024 * 1024
MAX_CAPTION = 300

FORMATS = {
    'JPEG': {'magic': (b'\xff\xd8\xff',), 'mime': 'image/jpeg', 'ext': '.jpg'},
    'PNG': {'magic': (b'\x89PNG\r\n\x1a\n',), 'mime': 'image/png', 'ext': '.png'},
}
MIME_EXT = {v['mime']: v['ext'] for v in FORMATS.values()}
STORED_NAME_RE = re.compile(r'^[0-9a-f]{32}\.(jpg|png)$')
_DECODE_ERRORS = (OSError, SyntaxError, ValueError, EOFError, IndexError, TypeError, MemoryError,
                  UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning)


class ImageRejected(ValueError):
    """The upload is not an acceptable image. The message is safe to show."""


@dataclass(frozen=True)
class SanitizedImage:
    data: bytes
    mime_type: str
    width: int
    height: int

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @property
    def ext(self) -> str:
        return MIME_EXT[self.mime_type]


def _sniff(data: bytes) -> str:
    for name, spec in FORMATS.items():
        if data.startswith(spec['magic']):
            return name
    raise ImageRejected('Only JPEG and PNG images are accepted.')


def _check_geometry(im) -> None:
    width, height = im.size
    if width < 1 or height < 1 or width > MAX_DIMENSION or height > MAX_DIMENSION or width * height > MAX_PIXELS:
        raise ImageRejected(f'Image dimensions exceed the limit ({MAX_DIMENSION} px per side, '
                            f'{MAX_PIXELS // 1_000_000} megapixels).')
    if getattr(im, 'n_frames', 1) != 1:
        raise ImageRejected('Animated or multi-frame images are not accepted.')


def _clean_mode(im, fmt: str):
    if fmt == 'JPEG':
        return im if im.mode in ('RGB', 'L') else im.convert('RGB')
    if im.mode in ('1', 'L', 'LA', 'RGB', 'RGBA', 'I;16'):
        return im
    if im.mode == 'P':
        return im.convert('RGBA' if 'transparency' in im.info else 'RGB')
    return im.convert('RGBA' if 'A' in im.mode else 'RGB')


def sanitize(data: bytes) -> SanitizedImage:
    if not data:
        raise ImageRejected('Choose an image file to upload.')
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImageRejected('The file is larger than 5 MB.')
    fmt = _sniff(data)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=[fmt]) as probe:
                if probe.format != fmt:
                    raise ImageRejected('Only JPEG and PNG images are accepted.')
                _check_geometry(probe)          # header only, before any pixel decode
                probe.verify()
            with Image.open(io.BytesIO(data), formats=[fmt]) as im:
                _check_geometry(im)
                im.load()                       # full decode; truncated/corrupt data raises
                im = ImageOps.exif_transpose(im)
                im = _clean_mode(im, fmt)
                # Fresh image from raw pixels: no info dict, so no metadata can be carried over.
                clean = Image.frombytes(im.mode, im.size, im.tobytes())
        out = io.BytesIO()
        if fmt == 'JPEG':
            clean.save(out, format='JPEG', quality=90, optimize=True)
        else:
            clean.save(out, format='PNG', compress_level=6)
        result = out.getvalue()
        if len(result) > MAX_STORED_BYTES:
            raise ImageRejected('The processed image is too large to store.')
        with Image.open(io.BytesIO(result), formats=[fmt]) as check:
            check.verify()
    except ImageRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageRejected(f'Image dimensions exceed the limit ({MAX_DIMENSION} px per side, '
                            f'{MAX_PIXELS // 1_000_000} megapixels).') from None
    except _DECODE_ERRORS:
        raise ImageRejected('The file could not be decoded as a valid image.') from None
    return SanitizedImage(result, FORMATS[fmt]['mime'], clean.size[0], clean.size[1])


# --------------------------------------------------------------------------- storage

def upload_root() -> Path:
    return Path(current_app.config['AURA_UPLOAD_DIR'])


def _dir(name: str) -> Path:
    path = upload_root() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_stored_name(ext: str) -> str:
    return secrets.token_hex(16) + ext


def image_path(stored_name: str) -> Path:
    if not isinstance(stored_name, str) or not STORED_NAME_RE.fullmatch(stored_name):
        raise ValueError('invalid stored name')
    return upload_root() / 'images' / stored_name


def stage(data: bytes) -> Path:
    """Write bytes to a new staging file (exclusive create, flushed and fsynced)."""
    path = _dir('staging') / (secrets.token_hex(16) + '.part')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def promote(staged: Path, stored_name: str) -> Path:
    """Atomically move a staged file to its final private name (never overwrites)."""
    target = image_path(stored_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError('stored name collision')
    os.replace(staged, target)
    return target


class ContentMismatch(Exception):
    pass


def read_verified(stored_name: str, byte_length: int, sha256: str) -> bytes:
    """Read the stored file once and return it only if it matches the signed manifest."""
    try:
        path = image_path(stored_name)
        with open(path, 'rb') as fh:
            if not os.path.isfile(path):
                raise ContentMismatch('not a regular file')
            data = fh.read(byte_length + 1)
    except (OSError, ValueError):
        raise ContentMismatch('file missing or unreadable') from None
    if len(data) != byte_length or hashlib.sha256(data).hexdigest() != sha256:
        raise ContentMismatch('content does not match manifest')
    return data


# --------------------------------------------------------------------------- operator maintenance

STAGING_GRACE_SECONDS = 3600


def find_orphans() -> list[Path]:
    """Files in images/ referenced by no image row and no signed manifest version, plus
    staging files older than an hour (younger ones may belong to an upload in progress).
    Read-only; call with the writer lock held."""
    import json
    import time

    from sqlalchemy import select

    from ..models import PatientImage, RecordVersion, db

    referenced = set(db.session.execute(select(PatientImage.stored_name)).scalars())
    for payload in db.session.execute(select(RecordVersion.payload).where(
            RecordVersion.record_type == 'patient_image')).scalars():
        try:
            referenced.add(json.loads(payload)['data']['stored_name'])
        except (ValueError, KeyError, TypeError):
            continue
    orphans = []
    images_dir = upload_root() / 'images'
    if images_dir.is_dir():
        orphans += [p for p in sorted(images_dir.iterdir()) if p.name not in referenced]
    staging = upload_root() / 'staging'
    if staging.is_dir():
        cutoff = time.time() - STAGING_GRACE_SECONDS
        orphans += [p for p in sorted(staging.iterdir()) if p.stat().st_mtime < cutoff]
    return orphans


def quarantine(paths: list[Path]) -> list[Path]:
    """Move files to orphaned/ (never deletes, never overwrites)."""
    target_dir = _dir('orphaned')
    moved = []
    for path in paths:
        target = target_dir / f'{secrets.token_hex(4)}-{path.name}'
        os.replace(path, target)
        moved.append(target)
    return moved
