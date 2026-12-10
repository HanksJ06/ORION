import os
from pathlib import Path

from core.indexing.store import CodeChunk, IncrementalIndexStore


def _simple_line_chunker(path: Path, text: str) -> list[CodeChunk]:
    """Splits text by blank-line blocks to simulate function-level AST."""
    blocks = [b.strip() for b in text.strip().split("\n\n") if b.strip()]
    chunks: list[CodeChunk] = []
    line_cursor = 1
    for idx, block in enumerate(blocks):
        line_count = block.count("\n") + 1
        chunks.append(
            CodeChunk(
                symbol_name=f"block_{idx}",
                start_line=line_cursor,
                end_line=line_cursor + line_count -1,
                content=block,
                language="python",
            )
        )
        line_cursor += line_count + 1
    return chunks


def test_incremental_indexing_skips_unchanged_and_deduplicates_move_chunks(tmp_path: Path) -> None:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    db_file = tmp_path / "index.db"

    target_file = repo / "engine.py"
    target_file.write_text("def alpha():\n    return 1\n\ndef beta():\n    return 2\n", encoding="utf-8")

    # Ignored file should never be scanned
    (repo / "ignored.db").write_bytes(b"binary-data")

    embed_calls: list[list[str]] = []

    def tracking_embedder(texts: list[str]) -> list[list[float]]:
        embed_calls.append(texts)
        return [[0.5] * 8 for _ in texts]

    store = IncrementalIndexStore(db_path=db_file, embedding_dim=8, embed_fn=tracking_embedder)

    # 1. Initial index: 1 file indexed, 2 chunks embedded
    stats1 = store.index_repository(repo, _simple_line_chunker)
    assert stats1.files_scanned == 1
    assert stats1.files_reindexed == 1
    assert stats1.chunks_embedded == 2
    assert len(embed_calls) == 1

    # 2. Second pass with zero edits. Tier-1 mtime fast-path skips file completely
    stats2 = store.index_repository(repo, _simple_line_chunker)
    assert stats2.files_skipped_fast == 1
    assert stats2.files_reindexed == 0
    assert len(embed_calls) == 1

    # 3. Touch mtime without modifying bytes (simulates git checkout): Tier-2 BLAKE3 skips re-indexing
    stat = target_file.stat()
    os.utime(target_file, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    stats3 = store.index_repository(repo, _simple_line_chunker)
    assert stats3.files_skipped_hash == 1
    assert stats3.files_reindexed == 0

    # 4. Reorder functions without changing bodies: 0 new embeddings generated, line numbers updated
    target_file.write_text("def beta():\n    return 2\n\ndef alpha():\n    return 1\n", encoding="utf-8")
    stats4 = store.index_repository(repo, _simple_line_chunker)
    assert stats4.files_reindexed == 1
    assert stats4.chunks_reused == 2
    assert stats4.chunks_embedded == 0
    assert len(embed_calls) == 1


    store.close()