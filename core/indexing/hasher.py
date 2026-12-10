from dataclasses import dataclass
from pathlib import Path

import blake3

CHUNK_READ_SIZE = 65536


@dataclass(frozen=True, slots=True)
class FileStat:
    rel_path: str
    mtime_ns: int
    size_bytes: int


def get_file_stat(path: Path, root_dir: Path) -> FileStat:
    stat = path.stat()
    rel_path = path.resolve().relative_to(root_dir.resolve()).as_posix()
    return FileStat(
        rel_path=rel_path,
        mtime_ns=stat.st_mtime_ns,
        size_bytes=stat.st_size,
    )


def hash_file_blake3(path: Path) -> str:
    """Stream-hashes a file using multi-threaded BLAKE3."""
    hasher = blake3.blake3()
    with path.open("rb") as f:
        while block := f.read(CHUNK_READ_SIZE):
            hasher.update(block)
    return hasher.hexdigest()


def hash_chunk_blake3(content: str, language: str = "text") -> str:
    """Hashes normalized code chunk content with language domain separation."""
    payload = f"{language}:{content}".encode()
    return blake3.blake3(payload).hexdigest()