"""Export the 100 text-to-part reference solids (the same constructors the rubric tests validate) as STEP.

    venv-occ\\Scripts\\python.exe -X utf8 -m geomcheck.tests.export_text_references [output_dir]

Writes <output_dir>/<split>/<case>.step (default output_dir: benchmark/text_to_part/references).
Scoring them is a positive control: every file must score 100 and be accepted, e.g.
    python -m geomcheck.rubric --track easy --artifacts <output_dir>/easy
"""

from __future__ import annotations

import sys
from pathlib import Path

from geomcheck.paths import TEXT_ROOT
from geomcheck.tests import fixtures as fx, refs, refs_hard as R, refs_hard2 as R2
from geomcheck.tests.refs_three_view import write_step
from geomcheck.tests.test_refs import POSITIVE
from geomcheck.tests.test_refs_extreme import BUILDERS as EXTREME_BUILDERS
from geomcheck.tests.test_refs_hard import HARD, HARD2


def builders() -> dict[str, dict]:
    return {
        "easy": {**{case: getattr(refs, case) for case in POSITIVE},
                 # 这 6 题的参考实体在 fixtures.py（test_rubrics.py 的 "ok" 变体）
                 "flange": fx.flange, "lidless_housing": fx.housing, "flanged_elbow": fx.elbow,
                 "socket_bolt": fx.bolt, "mug": fx.mug, "phone_stand": fx.phone_stand},
        "medium": {case: getattr(R, case, None) or getattr(R2, case) for case in HARD + HARD2},
        "hard": dict(EXTREME_BUILDERS),
    }


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else TEXT_ROOT / "references"
    for split, cases in builders().items():
        for case, build in cases.items():
            path = out / split / f"{case}.step"
            path.parent.mkdir(parents=True, exist_ok=True)
            write_step(build(), path)
            print(split, case, "->", path)


if __name__ == "__main__":
    main()
