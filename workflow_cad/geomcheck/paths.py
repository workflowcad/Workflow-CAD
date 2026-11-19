"""Locations of the Workflow-CAD-Bench data.

The benchmark lives in ``<repo>/benchmark`` by default; set ``WORKFLOW_CAD_BENCH`` to use a copy
downloaded elsewhere (for example the Hugging Face dataset).
"""

from __future__ import annotations

import os
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
BENCH_ROOT = Path(os.environ.get("WORKFLOW_CAD_BENCH") or CODE_ROOT.parent / "benchmark")

TEXT_ROOT = BENCH_ROOT / "text_to_part"
TEXT_SPLITS = {split: TEXT_ROOT / split for split in ("easy", "medium", "hard")}

THREE_VIEW_ROOT = BENCH_ROOT / "three_view"
THREE_VIEW_RUBRICS = THREE_VIEW_ROOT / "rubrics"

ASSEMBLY_ROOT = BENCH_ROOT / "assembly"
ASSEMBLY_CASES = ASSEMBLY_ROOT / "cases"
ASSEMBLY_PART_RUBRICS = ASSEMBLY_ROOT / "part_rubrics"
ASSEMBLY_RUBRICS = ASSEMBLY_ROOT / "assembly_rubrics"
ASSEMBLY_GOLD_PARTS = ASSEMBLY_ROOT / "gold_parts"

# --track 名称 → rubric 目录；text 是 100 道 text-to-part 题（easy 50 + medium 30 + hard 20）
TRACKS = {
    "text": list(TEXT_SPLITS.values()),
    **{split: [path] for split, path in TEXT_SPLITS.items()},
    "three_view": [THREE_VIEW_RUBRICS],
}


def rubric_dirs(track: str | None = None, rubric_dir: list[str] | None = None) -> list[Path]:
    """--rubric-dir 优先；否则按 --track 取目录。"""
    if rubric_dir:
        return [Path(d) for d in rubric_dir]
    return TRACKS[track or "text"]


def find_rubric(case: str, dirs: list[Path]) -> Path | None:
    return next((d / f"{case}.yaml" for d in dirs if (d / f"{case}.yaml").is_file()), None)
