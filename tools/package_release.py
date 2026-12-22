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
    "LICENSE",
    "docs/screenshots/alerts.png",
    "docs/screenshots/ab-reconciliation.png",
    ".env.example",
    "package.json",
    "package-lock.json",
    "backend/Dockerfile",
    "backend/.dockerignore",
    "backend/pom.xml",
    "backend/native-mt5-worker",
    "backend/src",
    "backend/python-mt5-connect/Dockerfile",
    "backend/python-mt5-connect/.dockerignore",
    "backend/python-mt5-connect/RISK_READER.md",
    "backend/python-mt5-connect/requirements.txt",
    "backend/python-mt5-connect/requirements-optional.txt",
    "backend/python-mt5-connect/proto",
    "backend/python-mt5-connect/server",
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
            if not source.exists():
                raise FileNotFoundError(f"Missing release input: {name}")
            files = sorted(source.rglob("*")) if source.is_dir() else [source]
            for file in files:
                if file.is_symlink():
                    raise ValueError(
                        f"Cannot distribute a symlink: {file.relative_to(ROOT)}"
                    )
                if (
                    not file.is_file()
                    or file.name == ".DS_Store"
                    or {"__pycache__", ".pytest_cache", ".venv", ".ruff_cache"} & set(file.parts)
                    or file.suffix in {".pyc", ".pyo"}
                ):
                    continue
                if (file.name.startswith(".env") and file != ROOT / ".env.example"
                        or file.suffix.lower() in {".env", ".key", ".pem", ".p12", ".jks"}):
                    raise ValueError(f"Cannot distribute credentials: {file.relative_to(ROOT)}")
                if name.endswith("/server") and file.suffix not in {".py", ".pyi"}:
                    raise ValueError(f"Unexpected connector input: {file.relative_to(ROOT)}")
                entry = archive.gettarinfo(
                    str(file), str(Path("lex-risk") / file.relative_to(ROOT))
                )
                # Maven's resource copier treats mtime=0 as a missing/unchanged input.
                # Use a stable, non-zero date that can also be represented inside a JAR.
                entry.mtime = 946684800
                entry.uid = entry.gid = 0
                entry.uname = entry.gname = ""
                entry.mode = 0o755 if file.stat().st_mode & 0o111 else 0o644
                with file.open("rb") as content:
                    archive.addfile(entry, content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
