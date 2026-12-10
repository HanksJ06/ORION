from pathlib import Path

import pathspec

DEFAULT_IGNORES = [
    "/git/",
    ".venv/",
    "venv/",
    "__pycache__/",
    "node_modules/",
    "target/",
    "dist/",
    "build/",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite*",
    "*.lock",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.exe",
    ".dll",
    "*.so",
]

class IgnoreFilter:
    """Filters repository paths using default exclusions, .gitignore, and .orionignore"""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        patterns = list(DEFAULT_IGNORES)

        for ignore_name in (".gitignore", ".orionignore"):
            ignore_file = self.root_dir / ignore_name
            if ignore_file.is_file():
                lines = ignore_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                patterns.extend(
                    line.strip()
                    for line in lines
                    if line.strip() and not line.strip().startswitch("#")
                )

        self.spec = pathspec.PathSpec.from_lines("gitwildmatch", patterns)

    def is_ignored(self, path: Path) -> bool:
        try:
            rel_path = path.resolve().relative_to(self.root_dir)
        except ValueError:
            return True

        rel_str = rel_path.as_posix()
        if path.is_dir():
            rel_str += "/"
        return self.spec.match_file(rel_str)