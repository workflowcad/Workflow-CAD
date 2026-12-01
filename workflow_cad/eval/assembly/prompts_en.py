"""English prompts of the assembly track: template, consistency check and writing `prompt_en` into the case files.

    python -m eval.assembly.prompts_en check    # every case has English prompts that keep all numbers / identifiers
    python -m eval.assembly.prompts_en apply    # insert / refresh `prompt_en` blocks in benchmark/assembly/cases/*.yaml

The Chinese `prompt` fields are the originals used in the paper (default `--lang zh` of run_assembly_bench.py).
Templated part prompts (bench_cases.py / bench_cases2.py) are rendered by `part_prompt_en`; the hand-written part
prompts of the 7 core cases and all assembly prompts come from prompts_en.yaml.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "prompts_en.yaml"
_CJK = re.compile(r"[㐀-鿿＀-￯　-〿]")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_*]*[A-Za-z0-9*]|\b[A-Za-z]\b")


@lru_cache(maxsize=1)
def source() -> dict:
    return yaml.safe_load(SOURCE.read_text(encoding="utf-8"))


def _g(x) -> str:
    return f"{x:g}"


def part_prompt_en(p: dict) -> str:
    """English twin of bench_cases.part_prompt (same numbers, same order)."""
    k = p["kind"]
    label = source()["labels"][p["label"]] if "label" in p else ""
    if k == "plate":
        holes = ", ".join(f"({_g(x)},{_g(y)}) diameter {_g(d)} mm" for x, y, d in p["holes"])
        return (f"Create the {label}: on front_plane draw a rectangle with X from {_g(p['x'][0])} to {_g(p['x'][1])} mm "
                f"and Y from {_g(p['y'][0])} to {_g(p['y'][1])} mm, and extrude it {_g(p['t'])} mm toward +Z.\n"
                f"Cut through holes: {holes}. Do not shell.")
    if k == "link":
        holes = ", ".join(f"at X={_g(x)} diameter {_g(d)} mm" for x, d in p["holes"])
        return (f"Create the {label}: on front_plane draw a bar with rounded ends, {_g(p['w'])} mm wide, "
                f"with the end-arc centers at the origin and at ({_g(p['L'])},0), and extrude it {_g(p['t'])} mm toward +Z.\n"
                f"Cut through holes on the X axis: {holes}.")
    if k == "pin":
        return (f"Create the {label}: a cylinder {_g(p['d'])} mm in diameter and {_g(p['L'])} mm long, "
                f"axis along Z, extruded from Z=0 toward +Z.")
    if k == "disk":
        text = (f"Create the {label}: a disk with outer diameter {_g(p['od'])} mm and thickness {_g(p['t'])} mm, "
                f"axis along Z, extruded from Z=0 toward +Z, with a central through hole of diameter {_g(p['bore'])} mm.")
        if p["holes"]:
            text += " Also cut through holes: " + ", ".join(
                f"({_g(x)},{_g(y)}) diameter {_g(d)} mm" for x, y, d in p["holes"]) + "."
        return text
    if k == "gear":
        return (f"Create an involute spur gear: module {_g(p['m'])} mm, {p['z']} teeth, pressure angle 30°, "
                f"face width {_g(p['face'])} mm, bore diameter {_g(p['bore'])} mm, axis along Z, "
                f"extruded from Z=0 toward +Z. Prefer spur_gear.")
    if k == "ring":
        return (f"Create an involute internal ring gear: module {_g(p['m'])} mm, {p['z']} teeth, pressure angle 30°, "
                f"face width {_g(p['face'])} mm, outer diameter {_g(p['od'])} mm, axis along Z, "
                f"extruded from Z=0 toward +Z. Prefer internal_gear.")
    raise ValueError(k)


def english_prompts(name: str) -> dict:
    """{'parts': {part_id: text}, 'assembly': text} for one case file name (texts end with a newline)."""
    from eval.assembly.bench_cases import CASES
    from eval.assembly.bench_cases2 import CASES2

    src = source()
    generated = {**CASES, **CASES2}
    if name in generated:
        parts = {pid: part_prompt_en(p) + "\n" for pid, p in generated[name].parts.items()}
    else:
        parts = dict(src["parts"][name])
    return {"parts": parts, "assembly": src["assembly"][name]}


def compare(zh: str, en: str) -> list[str]:
    """Translation must keep every number and identifier of the original and contain no CJK text."""
    issues = []
    if _CJK.search(en):
        issues.append(f"CJK text left in English: {_CJK.findall(en)[:5]}")
    zn, en_n = Counter(_NUMBER.findall(zh)), Counter(_NUMBER.findall(en))
    if zn != en_n:
        issues.append(f"numbers differ: missing {dict(zn - en_n)}, extra {dict(en_n - zn)}")
    zi, ei = set(_IDENT.findall(zh)), set(_IDENT.findall(en))
    if zi - ei:
        issues.append(f"identifiers missing: {sorted(zi - ei)}")
    return issues


def _blocks(text: str, key: str = "prompt") -> list[tuple[int, int, str]]:
    """(start, end, indent) line ranges of every `<key>: |` block scalar, in file order (trailing blanks excluded)."""
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        m = re.match(rf"^(\s*){key}: \|\s*$", line)
        if not m:
            continue
        indent = m.group(1)
        j = i + 1
        while j < len(lines) and (lines[j].strip() == "" or len(lines[j]) - len(lines[j].lstrip()) > len(indent)):
            j += 1
        while j > i + 1 and lines[j - 1].strip() == "":
            j -= 1
        out.append((i, j, indent))
    return out


def with_english(text: str, case: dict, en: dict) -> str:
    """Insert (or replace) a `prompt_en: |` block after every `prompt: |` block of a case file."""
    lines = text.split("\n")
    for start, end, _ in reversed(_blocks(text, "prompt_en")):
        del lines[start:end]
    text = "\n".join(lines)
    order = [en["parts"][p["id"]] for p in case["parts"]] + [en["assembly"]]
    blocks = _blocks(text)
    if len(blocks) != len(order):
        raise ValueError(f"{case['case_id']}: {len(blocks)} prompt blocks, expected {len(order)}")
    lines = text.split("\n")
    for (start, end, indent), english in reversed(list(zip(blocks, order))):
        body = [f"{indent}  {line}" if line else "" for line in english.rstrip("\n").split("\n")]
        lines[end:end] = [f"{indent}prompt_en: |", *body]
    return "\n".join(lines)


def case_files() -> list[Path]:
    from geomcheck.paths import ASSEMBLY_CASES
    return sorted(ASSEMBLY_CASES.glob("*.yaml"))


def check() -> int:
    bad = 0
    total = 0
    for path in case_files():
        case = yaml.safe_load(path.read_text(encoding="utf-8"))
        try:
            en = english_prompts(path.stem)
        except KeyError as exc:
            print(f"{path.stem}: no English prompts for {exc}")
            bad += 1
            continue
        pairs = [(f"part {p['id']}", p["prompt"], en["parts"].get(p["id"], "")) for p in case["parts"]]
        pairs.append(("assembly", case["assembly"]["prompt"], en["assembly"]))
        for label, zh, english in pairs:
            total += 1
            issues = compare(zh, english) if english else ["missing"]
            for issue in issues:
                print(f"{path.stem} {label}: {issue}")
            bad += bool(issues)
    print(f"{total} prompts checked, {bad} with issues")
    return 1 if bad else 0


def apply() -> None:
    for path in case_files():
        text = path.read_text(encoding="utf-8")
        case = yaml.safe_load(text)
        new = with_english(text, case, english_prompts(path.stem))
        after = yaml.safe_load(new)
        # 中文原文与其余字段必须原样保留
        for key in after:
            if key not in ("parts", "assembly"):
                assert after[key] == case[key], (path.name, key)
        assert [{k: v for k, v in p.items() if k != "prompt_en"} for p in after["parts"]] == \
            [{k: v for k, v in p.items() if k != "prompt_en"} for p in case["parts"]], path.name
        assert after["assembly"]["prompt"] == case["assembly"]["prompt"], path.name
        if new != text:
            path.write_text(new, encoding="utf-8", newline="\n")
    print(f"prompt_en written to {len(case_files())} case files")


if __name__ == "__main__":
    ROOT = HERE.parents[1]
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    if command == "apply":
        apply()
        raise SystemExit(check())
    raise SystemExit(check())
