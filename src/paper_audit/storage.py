import hashlib
import json
import os
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile

from pydantic import BaseModel

from .contracts import EvidenceItem


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plain(data):
    return data.model_dump(mode="json") if isinstance(data, BaseModel) else data


def canonical(data) -> bytes:
    return json.dumps(plain(data), sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def identifier(prefix: str, data) -> str:
    return f"{prefix}-{digest(canonical(data))[:24]}"


def evidence_identifier(item: EvidenceItem) -> str:
    return identifier("e", item.model_dump(mode="json", exclude={"evidence_id"}))


def atom(path: Path, data: bytes | str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data.encode() if isinstance(data, str) else data)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def write_json(path: Path, value):
    atom(path, json.dumps(plain(value), ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def safe_relative(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if (
        not value
        or value == "."
        or path.is_absolute()
        or ".." in path.parts
        or any(char in value for char in ("\\", ":", "\x00"))
    ):
        raise ValueError(f"unsafe relative path: {value!r}")
    return path


def inside(root: Path, value: str) -> Path:
    relative = safe_relative(value)
    target = root.joinpath(relative)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"path escapes root: {value!r}")
    return target


def derived(item: EvidenceItem) -> EvidenceItem:
    return item.model_copy(update={"evidence_id": evidence_identifier(item)})
