"""Build a portable LEX source distribution with the original Demo datasets."""

import argparse
import gzip
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDE = (
    "Makefile",
    "docker-compose.yaml",
    "README.md",
    ".env.example",
    "package.json",
    "package-lock.json",
    "backend/Dockerfile",
    "backend/.dockerignore",
    "backend/pom.xml",
    "backend/native-mt5-worker",
    "backend/src",
    "frontend/Dockerfile",
    "frontend/.dockerignore",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/index.html",
    "frontend/nginx.conf",
    "frontend/tsconfig.json",
    "frontend/vite.config.ts",
    "frontend/src",
    "frontend/public",
    "fixtures/bundle",
    "docs/rewrite-parity.md",
    "docs/risk-metric-parity.json",
    "tools/deploy.py",
    "tools/mysql_backup.py",
    "tools/verify.py",
    "tools/package_release.py",
    "tests",
)


def package(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with (
        output.open("wb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w") as archive,
    ):
        for name in INCLUDE:
            source = ROOT / name
            files = sorted(source.rglob("*")) if source.is_dir() else [source]
            for file in files:
                if (
                    not file.is_file()
                    or file.name == ".DS_Store"
                    or "__pycache__" in file.parts
                ):
                    continue
                if file.is_symlink():
                    raise ValueError(
                        f"Cannot distribute a symlink: {file.relative_to(ROOT)}"
                    )
                entry = archive.gettarinfo(
                    str(file), str(Path("lex-risk") / file.relative_to(ROOT))
                )
                entry.mtime = 0
                entry.uid = entry.gid = 0
                entry.uname = entry.gname = ""
                entry.mode = 0o755 if file.stat().st_mode & 0o111 else 0o644
                with file.open("rb") as content:
                    archive.addfile(entry, content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
