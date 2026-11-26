"""Regenerates the ICSA golden prompts in tests/golden/prompts/ from the `dev-icsa` templates.

The goldens are rendered with the generation templates of the ICSA submission (branch
`dev-icsa`), read with `git show`, and the current prompt builders, few-shot selector and
dataset. `tests/prompt_golden_test.py` then checks that the current templates reproduce them
byte for byte when CoT, RAG and agentic mode are off.

Run from `backend/` (the dataset is read from `resources/data/`):

    PYTHONPATH=src python tests/golden/make_prompt_goldens.py [--ref origin/dev-icsa]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prompt_golden_support import GOLDEN_DIR, PROMPT_CASES, render_prompt  # noqa: E402

TEMPLATE_FILES = ("base.jinja", "chat.jsonl.jinja", "completion.md.jinja", "grammar.gbnf")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ref", default="origin/dev-icsa", help="git ref of the ICSA templates")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        template_root = Path(tmp)
        for name in TEMPLATE_FILES:
            content = subprocess.run(
                ["git", "show", f"{args.ref}:backend/resources/prompt/generation/{name}"],
                check=True,
                capture_output=True,
            ).stdout
            (template_root / name).write_bytes(content)

        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        for case in PROMPT_CASES:
            case.golden_path.write_text(render_prompt(case, template_root), encoding="utf-8")

    print(f"Wrote {len(PROMPT_CASES)} golden prompts to {GOLDEN_DIR}")


if __name__ == "__main__":
    main()
