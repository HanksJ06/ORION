import os
import sqlite3
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import sqlite_vec

from core.indexing.hasher import get_file_stat, hash_chunk_blake3, hash_file_blake3
from core.indexing.ignore_parser import IgnoreFilter


@dataclass(slots=True)
class CodeChunk:
    symbol_name: str
    start_line: int
    end_line: int
    content: str
    language: str = "Python"


@dataclass(slots=True)
class IndexStats:
    files_scanned: int = 0
    files_skipped_fast: int = 0
    files_skipped_hash: int = 0
    files_reindexed: int = 0
    chunks_reused: int = 0
    chunks_embedded: int = 0


def _serialize_f32(vector: Sequence[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)

class IncrementalIndexStore:
    """SQLite + sqlite-vec incremental codebase store with BLAKE3 chunk deduplication."""

    def __init__(
            self,
            db_path: Path,
            embedding_dim: int = 384,
            embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    ) -> None:
        self.db_path = db_path
        self.embedding_dim = embedding_dim
        self.embed_fn = embed_fn or self._default_dummy_embed
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.enable_load_extension(True)
        sqlite_vec.load(self.conn)
        self.conn.enable_load_extension(False)
        self._init_schema()

    def _default_dummy_embed(self, texts: list[str]) -> list[list[float]]:
        """Deterministic fall back embedder for offline unit tests."""
        return [[0.01] * self.embedding_dim for _ in texts]

    def _init_schema(self) -> None:
        with self.conn:
            self.conn.executescript(
                f"""
                PRAGMA journal_mode = WAL;
                PRAGMA foreign_keys = ON;

                CREATE TABLE IF NOT EXISTS indexed_files (
                rel_path TEXT PRIMARY KEY,
                mtime_ns INTEGER NOT NULL,
                size_bytes INTEGER NOT NULL,
                file_hash TEXT NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS chunk_embeddings (
                chunk_hash TEXT PRIMARY KEY,
                language TEXT NOT NULL,
                content TEXT NOT NULL,
                vec_rowid INTEGER UNIQUE
                );

                CREATE TABLE IF NOT EXISTS file_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rel_path TEXT NOT NULL,
                chunk_hash TEXT NOT NULL,
                symbol_name TEXT NOT NULL,
                start_line INTEGER NOT NULL,
                end_line INTEGER NOT NULL,
                FOREIGN KEY (rel_path) REFERENCES indexed_files(rel_path) ON DELETE CASCADE,
                FOREIGN KEY (chunk_hash) REFERENCES chunk_embeddings(chunk_hash)
                );

                CREATE INDEX IF NOT EXISTS idx_file_chunks_path ON file_chunks(rel_path);

                CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks USING vec0(
                    embedding float[{self.embedding_dim}]
                );
                """
            )

    def _iter_files_fast(self, root_dir: Path, ignore_filter: IgnoreFilter):
        """Yield (rel_path, Path, mtime_ns, size_bytes) using a single os.scandir stat per entry."""
        root_resolved = root_dir.resolve()
        stack = [root_resolved]
        while stack:
            current_dir = stack.pop()
            with os.scandir(current_dir) as entries:
                for entry in entries:
                    entry_path = Path(entry.path)
                    if ignore_filter.is_ignored(entry_path):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry_path)
                    elif entry.is_file(follow_symlinks=False):
                        st = entry.stat(follow_symlinks=False)
                        rel_path = entry_path.relative_to(root_resolved).as_posix()
                        yield rel_path, entry_path, st.st_mtime_ns, st.st_size
    
    def index_repository(
            self,
            root_dir: Path,
            chunker_fn: Callable[[Path, str], list[CodeChunk]],
    ) -> IndexStats:
        stats = IndexStats()
        ignore_filter = IgnoreFilter(root_dir)
        seen_paths: set[str] = set()
        existing_meta = {
            row["rel_path"]: (row["mtime_ns"], row["size_bytes"], row["file_hash"])
            for row in self.conn.execute(
                "SELECT rel_path, mtime_ns, size_bytes, file_hash FROM indexed_files"
            )
        }

        for rel_path, file_path, mtime_ns, size_bytes in self._iter_files_fast(root_dir, ignore_filter):
            seen_paths.add(rel_path)
            stats.files_scanned += 1

            meta = existing_meta.get(rel_path)

            # Tier 1: Fast metadata check (mtime + byte size)
            if meta is not None and meta[0] == mtime_ns and meta[1] == size_bytes:
                stats.files_skipped_fast += 1
                continue

            # Tier 2: Cryptographic BLAKE3 file hash verification
            new_file_hash = hash_file_blake3(file_path)
            if meta is not None and meta[2] == new_file_hash:
                with self.conn:
                    self.conn.execute(
                        "UPDATE indexed_files SET mtime_ns = ?, size_bytes = ? WHERE rel_path = ?",
                        (mtime_ns, size_bytes, rel_path),
                    )
                stats.files_skipped_hash += 1
                continue

            # File is new or modified: extract chunks and deduplicate at chunk level
            source_text = file_path.read_text(encoding="utf-8", errors="ignore")
            chunks = chunker_fn(file_path, source_text)
            self._upsert_file_chunks(
                rel_path,
                mtime_ns,
                size_bytes,
                new_file_hash,
                chunks,
                stats,
            )

        # Prune deleted files
        existing_rows = self.conn.execute("SELECT rel_path FROM indexed_files").fetchall()
        deleted_paths = [r["rel_path"] for r in existing_rows if r["rel_path"] not in seen_paths]
        if deleted_paths:
            with self.conn:
                self.conn.executemany(
                    "DELETE FROM indexed_files WHERE rel_path = ?",
                    [(path,) for path in deleted_paths],
                )

        return stats

    def _upsert_file_chunks(
            self,
            rel_path: str,
            mtime_ns: int,
            size_bytes: int,
            file_hash: str,
            chunks: list[CodeChunk],
            stats: IndexStats,
    ) -> None:
        chunk_records: list[tuple[CodeChunk, str]] = []
        missing_chunks: dict[str, CodeChunk] = {}

        for chunk in chunks:
            c_hash = hash_chunk_blake3(chunk.content, chunk.language)
            chunk_records.append((chunk, c_hash))

            exists = self.conn.execute(
                "SELECT 1 FROM chunk_embeddings WHERE chunk_hash = ?",
                (c_hash,),
            ).fetchone()
            if exists:
                stats.chunks_reused += 1
            elif c_hash not in missing_chunks:
                missing_chunks[c_hash] = chunk

        # Batch embed only genuinely new code blocks
        new_embeddings: dict[str, list[float]] = {}
        if missing_chunks:
            ordered_hashes = list(missing_chunks.keys())
            ordered_texts = [missing_chunks[h].content for h in ordered_hashes]
            vectors = self.embed_fn(ordered_texts)
            new_embeddings = dict(zip(ordered_hashes, vectors, strict=True))
            stats.chunks_embedded += len(ordered_hashes)

        with self.conn:
            for c_hash, vector in new_embeddings.items():
                chunk_obj = missing_chunks[c_hash]
                cursor = self.conn.execute(
                    "INSERT INTO vec_chunks(embedding) VALUES (?)",
                    (_serialize_f32(vector),),
                )
                self.conn.execute(
                    """
                    INSERT INTO chunk_embeddings (chunk_hash, language, content, vec_rowid)
                    VALUES (?, ?, ?, ?)
                    """,
                    (c_hash, chunk_obj.language, chunk_obj.content, cursor.lastrowid),
                )

            self.conn.execute(
                """
                INSERT INTO indexed_files (rel_path, mtime_ns, size_bytes, file_hash, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(rel_path) DO UPDATE SET
                    mtime_ns = excluded.mtime_ns,
                    size_bytes = excluded.size_bytes,
                    file_hash = excluded.file_hash,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (rel_path, mtime_ns, size_bytes, file_hash),
            )

            self.conn.execute("DELETE FROM file_chunks WHERE rel_path = ?", (rel_path,))
            self.conn.executemany(
                """
                INSERT INTO file_chunks (rel_path, chunk_hash, symbol_name, start_line, end_line)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (rel_path, c_hash, c.symbol_name, c.start_line, c.end_line)
                    for c, c_hash in chunk_records
                ],
            )
            stats.files_reindexed += 1

    def close(self) -> None:
        self.conn.close()