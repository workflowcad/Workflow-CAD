"""Aggregate Workflow-CAD-Bench results into the metrics of the paper's main table.

    venv-occ\\Scripts\\python.exe -X utf8 -m eval.report ^
        --text runs\\text_mymodel --three-view runs\\tv_mymodel --assembly runs\\asm_mymodel.json

--text / --three-view take run directories produced by eval/run_part_bench.py that also contain the
offline grading file scores.json (geomcheck.rubric / geomcheck.three_view). --assembly takes the result JSON
of eval/run_assembly_bench.py. Any track may be omitted; Overall is reported only when all three are given.

Definitions (one run per task):
  text-to-part    pass@1 = accepted rate, Score = mean rubric score, Form = core-form (hard_ok) rate
  three-view      pass@1 = accepted rate, Score = mean rubric score, Image = mean projection score
  assembly        pass@1 = mean e2e (all parts pass and the motion check passes),
                  Score = mean assembly-structure score, Motion = mean motion score
  Tokens          mean total tokens (input + reasoning + output) per task; assembly counts every part
                  generation plus the assembly agent
  Overall         task-weighted over 100 / 50 / 50 tasks, not a mean of the three tracks
Missing runs count as 0 / not accepted; assembly rows flagged as infrastructure-contaminated are excluded
and reported separately, as in run_assembly_bench.py.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parent.parent
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from geomcheck.bench import load_tasks  # noqa: E402
from geomcheck.paths import TRACKS  # noqa: E402


def _tokens(usage: dict | None) -> int:
    return int((usage or {}).get("total_tokens") or 0)


def part_track(run_dir: Path, track: str) -> dict:
    scores_path = run_dir / "scores.json"
    if not scores_path.is_file():
        raise SystemExit(f"{scores_path} not found: grade the run first (see README)")
    graded = {Path(row["step"]).stem: row for row in json.loads(scores_path.read_text(encoding="utf-8"))}
    runs = json.loads((run_dir / "runs.json").read_text(encoding="utf-8"))
    tokens = {f"{row['case']}_r{row['repeat']}": _tokens(row.get("token_usage")) for row in runs}
    cases = [task["case"] for task in load_tasks(TRACKS[track])]
    rows = [graded.get(f"{case}_r1") for case in cases]
    n = len(cases)
    out = {
        "tasks": n,
        "missing": sum(row is None for row in rows),
        "pass@1": sum(bool(row and row["accepted"]) for row in rows) / n,
        "score": sum(row["score"] if row else 0.0 for row in rows) / n,
        "tokens_total": sum(tokens.get(f"{case}_r1", 0) for case in cases),
    }
    if track == "text":
        out["form"] = sum(bool(row and row["hard_ok"]) for row in rows) / n
    else:
        out["image"] = sum((row or {}).get("image", {}).get("image_score", 0.0) for row in rows) / n
    out["tokens"] = out["tokens_total"] / n
    return out


def assembly_track(path: Path) -> dict:
    report = json.loads(path.read_text(encoding="utf-8"))
    rows = [row for row in report["results"] if row.get("condition") != "gold"]
    clean = [row for row in rows if not row.get("infra_contaminated")]
    n = len(clean)
    if not n:
        raise SystemExit(f"{path}: no uncontaminated gen/e2e rows")

    def row_tokens(row: dict) -> int:
        return sum(_tokens(part.get("token_usage")) for part in row.get("parts") or []) + \
            _tokens((row.get("assembly") or {}).get("token_usage"))

    out = {
        "tasks": n,
        "infra_contaminated": len(rows) - n,
        "pass@1": sum(bool(row["e2e"]) for row in clean) / n,
        "score": sum(float(row.get("assembly_score") or 0) for row in clean) / n,
        "motion": sum(float(row.get("motion_score") or 0) for row in clean) / n,
        "part_pass_rate": sum(float(row.get("part_pass_rate") or 0) for row in clean) / n,
        "tokens_total": sum(row_tokens(row) for row in clean),
    }
    out["tokens"] = out["tokens_total"] / n
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--text", type=Path, help="text-to-part run directory (100 tasks)")
    parser.add_argument("--three-view", type=Path, help="three-view run directory (50 tasks)")
    parser.add_argument("--assembly", type=Path, help="assembly result JSON (50 cases)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = {}
    if args.text:
        t = report["text"] = part_track(args.text, "text")
        print(f"Text-to-part        pass@1={t['pass@1']:.2f}  score={t['score']:.1f}  form={t['form']:.2f}  "
              f"tokens={t['tokens'] / 1000:.1f}k  (tasks={t['tasks']}, missing={t['missing']})")
    if args.three_view:
        v = report["three_view"] = part_track(args.three_view, "three_view")
        print(f"Three-view-to-part  pass@1={v['pass@1']:.2f}  score={v['score']:.1f}  image={v['image']:.1f}  "
              f"tokens={v['tokens'] / 1000:.1f}k  (tasks={v['tasks']}, missing={v['missing']})")
    if args.assembly:
        a = report["assembly"] = assembly_track(args.assembly)
        print(f"Assembly            pass@1={a['pass@1']:.2f}  score={a['score']:.1f}  motion={a['motion']:.1f}  "
              f"tokens={a['tokens'] / 1000:.1f}k  (cases={a['tasks']}, infra-contaminated={a['infra_contaminated']})")
    if len(report) == 3:
        tracks = report.values()
        n = sum(t["tasks"] for t in tracks)
        overall = report["overall"] = {
            "tasks": n,
            "pass@1": sum(t["pass@1"] * t["tasks"] for t in tracks) / n,
            "score": sum(t["score"] * t["tasks"] for t in tracks) / n,
            "tokens": sum(t["tokens_total"] for t in tracks) / n,
        }
        print(f"Overall             pass@1={overall['pass@1']:.2f}  score={overall['score']:.1f}  "
              f"tokens={overall['tokens'] / 1000:.1f}k  (tasks={n})")
    if args.output:
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
