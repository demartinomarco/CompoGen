#!/usr/bin/env python3
"""Download the models of the study from Hugging Face and verify them.

GGUF files (self-hosted generators and judges) go to MODELS_DIR as <name>.gguf, the name the
pipeline expects (models.tsv lists repository, revision, size and SHA-256 of each file). The
embedding models (Qwen/Qwen3-Embedding-4B and -8B, loaded by sentence-transformers) go to the
Hugging Face cache (HF_HOME), where the pipeline finds them.

Selections (combinable):
  subset      small models of the Level 2 run: Qwen3-4B, gemma-3-4b-it + Qwen3-Embedding-4B
  judges      biggest model of each family, used as LLM judges: Qwen3-32B, gemma-3-27b-{it,pt}
  all         every model of the study (~115 GB GGUF + ~24 GB embedding models)
  embeddings  the two embedding models
  <name>      a single GGUF (e.g. Qwen3-8B-Q4_K_M) or embedding model (e.g. Qwen/Qwen3-Embedding-8B)

The Gemma repositories are gated: accept the license on their Hugging Face page and export
HF_TOKEN=<token> first. Qwen files need no token. Existing files with the right size are kept.

Usage: download_models.py [--models-dir DIR] [--verify-only] SELECTION...
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent
MANIFEST = PACKAGE / "models.tsv"
EMBEDDING_MODELS = {"Qwen/Qwen3-Embedding-4B": "subset", "Qwen/Qwen3-Embedding-8B": "full"}


def load_manifest() -> list[dict]:
    rows = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, repo, revision, size, sha256, group = line.split("\t")
        rows.append(dict(name=name, repo=repo, revision=revision, size=int(size),
                         sha256=None if sha256 == "-" else sha256, group=group))
    return rows


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 24), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(path: Path, entry: dict, full_hash: bool) -> str | None:
    if not path.is_file():
        return "missing"
    size = path.stat().st_size
    if size != entry["size"]:
        return f"size {size} != expected {entry['size']}"
    if full_hash and entry["sha256"] and sha256_of(path) != entry["sha256"]:
        return "SHA-256 mismatch"
    return None


def download_gguf(entry: dict, models_dir: Path) -> None:
    from huggingface_hub import hf_hub_download

    target = models_dir / f"{entry['name']}.gguf"
    if verify(target, entry, full_hash=False) is None:
        print(f"ok        {target.name} (already present)")
        return
    print(f"download  {entry['repo']}@{entry['revision'][:12]} -> {target}", flush=True)
    try:
        cached = hf_hub_download(repo_id=entry["repo"], filename=f"{entry['name']}.gguf",
                                 revision=entry["revision"], local_dir=models_dir)
    except Exception as exc:  # gated repository without token, network error, ...
        hint = ""
        if entry["repo"].startswith("google/"):
            hint = (f"\n  Gemma is gated: accept the license at https://huggingface.co/{entry['repo']} "
                    "and export HF_TOKEN=<your token>.")
        sys.exit(f"Could not download {entry['name']}: {exc}{hint}")
    if Path(cached).resolve() != target.resolve():
        shutil.move(cached, target)
    problem = verify(target, entry, full_hash=True)
    if problem:
        sys.exit(f"{target}: {problem}")
    print(f"ok        {target.name} ({entry['size'] / 1e9:.1f} GB, verified)")


def download_embedding(name: str) -> None:
    from huggingface_hub import snapshot_download

    print(f"download  {name} -> Hugging Face cache ({os.environ.get('HF_HOME', '~/.cache/huggingface')})", flush=True)
    snapshot_download(repo_id=name)
    print(f"ok        {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    parser.add_argument("selection", nargs="+")
    parser.add_argument("--models-dir", type=Path,
                        default=Path(os.environ.get("COMPOGEN_MODELS_DIR", PACKAGE / "models")))
    parser.add_argument("--verify-only", action="store_true", help="Check the files (size + SHA-256), download nothing.")
    args = parser.parse_args()

    manifest = load_manifest()
    by_name = {e["name"]: e for e in manifest}
    ggufs: list[dict] = []
    embeddings: list[str] = []
    for token in args.selection:
        if token == "all":
            ggufs += manifest
            embeddings += list(EMBEDDING_MODELS)
        elif token == "subset":
            ggufs += [e for e in manifest if e["group"] == "subset"]
            embeddings += [m for m, g in EMBEDDING_MODELS.items() if g == "subset"]
        elif token == "judges":
            ggufs += [e for e in manifest if e["group"] == "judge"]
        elif token == "embeddings":
            embeddings += list(EMBEDDING_MODELS)
        elif token.removesuffix(".gguf") in by_name:
            ggufs.append(by_name[token.removesuffix(".gguf")])
        elif token in EMBEDDING_MODELS:
            embeddings.append(token)
        else:
            sys.exit(f"Unknown selection {token!r}. Known GGUF names: {', '.join(by_name)}")

    seen = set()
    ggufs = [e for e in ggufs if not (e["name"] in seen or seen.add(e["name"]))]
    embeddings = list(dict.fromkeys(embeddings))
    args.models_dir.mkdir(parents=True, exist_ok=True)

    if args.verify_only:
        failed = False
        for entry in ggufs:
            problem = verify(args.models_dir / f"{entry['name']}.gguf", entry, full_hash=True)
            print(f"{'ok' if problem is None else 'FAIL':<9} {entry['name']}.gguf {problem or ''}")
            failed |= problem is not None
        sys.exit(1 if failed else 0)

    total = sum(e["size"] for e in ggufs if verify(args.models_dir / f"{e['name']}.gguf", e, False))
    if total:
        print(f"To download: {total / 1e9:.1f} GB of GGUF files into {args.models_dir}")
    for entry in ggufs:
        download_gguf(entry, args.models_dir)
    for name in embeddings:
        download_embedding(name)


if __name__ == "__main__":
    main()
