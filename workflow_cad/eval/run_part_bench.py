"""Run the Workflow-CAD agent on the text-to-part or three-view-to-part track and keep one STEP per run.

Each task posts the prompt (and, for three-view tasks, the drawing PNG) to the Workflow-CAD backend
(server.py, /api/run), then exports the final part from SolidWorks as <out-dir>/<case>_r<k>.step together
with the native .SLDPRT, the LLM trace and a resumable agent checkpoint. Scoring is offline and needs no
SolidWorks:

    venv-occ\\Scripts\\python.exe -X utf8 -m geomcheck.rubric --track text --artifacts runs\\<name> --output runs\\<name>\\scores.json
    venv-occ\\Scripts\\python.exe -X utf8 -m geomcheck.three_view --artifacts runs\\<name> --output runs\\<name>\\scores.json

Protocol defaults (paper, Sec. 5): L1_v2 workflow + compact context, reasoning_effort=medium,
40 LLM calls per task, one run per task; text-to-part uses the English briefs, three-view the Chinese
neutral sentence plus the drawing.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
import yaml

CODE_ROOT = Path(__file__).resolve().parent.parent
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from eval import sw_watchdog  # noqa: E402
from geomcheck.paths import TRACKS  # noqa: E402
from load_env import ensure_env_loaded  # noqa: E402
from planner.workflow.agent import default_reasoning_effort  # noqa: E402

ensure_env_loaded()

PROMPT_FIELDS = {"zh": "prompt", "en": "prompt_en"}
# 题面语言与看门狗重启次数按论文协议区分 track
TRACK_DEFAULTS = {
    "text": {"lang": "en", "sw_restarts": 2, "pause_every": 3},
    "three_view": {"lang": "zh", "sw_restarts": 3, "pause_every": 0},
}
# 请求异常、LLM 接口出错、SolidWorks 文档丢失或续跑重放失败：都不是模型能力的结果，--resume 时续跑
RERUN_STATUSES = {"llm_error", "sw_lost", "resume_failed"}
# 写进每条记录、续跑时必须一致的协议设置
PROTOCOL_KEYS = ("track", "lang", "model", "reasoning_effort", "max_llm_calls", "compact_context", "view_tool",
                 "profile_precheck", "post_check_rollback", "semantic_face_refs", "canonical_uv_frames")


def _expected_bodies(rubric: dict) -> int:
    for item in rubric.get("rubrics") or []:
        for check in item.get("check") or []:
            value = check.get("solid_count") if isinstance(check, dict) else None
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                return value
    return 1


def load_tasks(track: str, lang: str, ids: list[str] | None) -> list[dict]:
    tasks = []
    for rubric_dir in TRACKS[track]:
        for path in sorted(rubric_dir.glob("*.yaml")):
            rubric = yaml.safe_load(path.read_text(encoding="utf-8"))
            if ids and rubric["case"] not in ids:
                continue
            tasks.append({
                "case": rubric["case"],
                "split": rubric_dir.name if track == "text" else track,
                "prompt": rubric[PROMPT_FIELDS[lang]],
                "image": rubric_dir.parent / rubric["image"] if rubric.get("image") else None,
                "expected_bodies": _expected_bodies(rubric),
            })
    if ids:
        missing = sorted(set(ids) - {task["case"] for task in tasks})
        if missing:
            raise SystemExit(f"unknown case ids for --track {track}: {' '.join(missing)}")
    return tasks


def _post_json(url: str, payload: dict, timeout: int) -> dict:
    response = requests.post(url, json=payload, timeout=timeout)
    try:
        body = response.json()
    except ValueError:
        body = {"error": response.text[:500]}
    if not response.ok or not body.get("success"):
        raise RuntimeError(body.get("error") or f"HTTP {response.status_code}")
    return body


def _close_documents(sw_url: str) -> None:
    _post_json(f"{sw_url}/api/close-all-documents", {}, timeout=60)


def _save_artifacts(sw_url: str, stem: Path) -> dict:
    """保存原生零件和 STEP；另记 SolidWorks 的实体数与体积，OCC 读不了个别 SolidWorks 曲面时 rubric 用它兜底。"""
    stem.parent.mkdir(parents=True, exist_ok=True)
    saved: dict[str, Any] = {}
    for key, route, field, suffix in (
        ("step", "/api/export-step", "stepPath", ".step"),
        ("sldprt", "/api/save-part-as", "savePath", ".SLDPRT"),
    ):
        path = stem.with_suffix(suffix).resolve()
        try:
            _post_json(f"{sw_url}{route}", {field: str(path)}, timeout=120)
            saved[key] = str(path)
        except Exception as exc:
            saved[f"{key}_error"] = str(exc)
    path = stem.with_suffix(".swmass.json").resolve()
    try:
        response = requests.get(f"{sw_url}/api/model-observation", timeout=120)
        body = response.json()
        if not body.get("success"):
            raise RuntimeError(body.get("message") or f"HTTP {response.status_code}")
        box = body.get("boundingBox") or {}
        keys = [f"{side}{axis}" for side in ("min", "max") for axis in "XYZ"]
        bbox = [float(box[key]) * 1000 for key in keys] if all(key in box for key in keys) else None
        path.write_text(json.dumps({"body_count": body.get("bodyCount"), "volume_mm3": body.get("volumeMm3"),
                                    "bbox_mm": bbox}), encoding="utf-8")
        saved["swmass"] = str(path)
    except Exception as exc:
        saved["swmass_error"] = str(exc)
    return saved


def strip_images(value):
    """trace 里的图片 data URI 换成占位：输入图纸在 benchmark 里，投影图可由 STEP 重新生成。"""
    if isinstance(value, dict):
        return {key: strip_images(item) for key, item in value.items()}
    if isinstance(value, list):
        return [strip_images(item) for item in value]
    if isinstance(value, str) and value.startswith("data:image/"):
        return "[image]"
    return value


def _write_trace(path: Path, request: dict, status: int | None, body: Any, error: str | None) -> None:
    trace = {"request": strip_images(request), "response_status": status, "response": strip_images(body), "error": error}
    path.write_text(json.dumps(trace, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def needs_rerun(row: dict) -> bool:
    return bool(row.get("error")) or row.get("status") in RERUN_STATUSES


def run_one(task: dict, k: int, args, resume: bool = False) -> dict:
    started = time.perf_counter()
    stem = args.out_dir / f"{task['case']}_r{k}"
    checkpoint = stem.parent / f"{stem.name}.checkpoint.json"
    if not resume:
        checkpoint.unlink(missing_ok=True)
    _close_documents(args.sw_url)
    time.sleep(1.0)
    payload: dict[str, Any] = {
        "instruction": task["prompt"],
        "model": args.model,
        "max_turns": args.max_llm_calls,
        "compact_context": args.compact_context,
        "expected_bodies": task["expected_bodies"],
        "view_tool": args.view_tool,
        "views_tool": True,
        "capture_trace": True,
        "checkpoint_path": str(checkpoint.resolve()),
        "resume": resume,
        **{key: getattr(args, key) for key in PROTOCOL_KEYS[-4:]},
    }
    if args.reasoning_effort:
        payload["reasoning_effort"] = args.reasoning_effort
    if task["image"] is not None:
        # 端到端：图纸直接交给模型（须为多模态模型），没有单独的读图阶段
        payload["image"] = "data:image/png;base64," + base64.b64encode(task["image"].read_bytes()).decode("ascii")
    trace_path = stem.parent / f"{stem.name}.trace.json"
    row: dict[str, Any] = {"case": task["case"], "split": task["split"], "repeat": k,
                           **{key: getattr(args, key) for key in PROTOCOL_KEYS},
                           "expected_bodies": task["expected_bodies"],
                           "trace": str(trace_path), "checkpoint": str(checkpoint)}
    status_code, body = None, None
    try:
        response = requests.post(f"{args.web_url}/api/run", json=payload, timeout=14400)
        status_code = response.status_code
        try:
            body = response.json()
        except ValueError:
            body = {"error": response.text[:500]}
        _write_trace(trace_path, payload, status_code, body, None)
        summary, workflow = body.get("summary") or {}, body.get("workflow") or {}
        row.update({
            "status": summary.get("status"),
            "token_usage": body.get("token_usage"),
            "llm_calls": summary.get("llm_calls"),
            "tool_calls": summary.get("tool_calls"),
            "failed_modeling_calls": sum(1 for item in body.get("results") or [] if not item.get("success")),
            "render_views_calls": sum(1 for item in workflow.get("tool_calls") or [] if item.get("tool") == "render_views"),
            "workflow_error": workflow.get("error"),
            "resumed": workflow.get("resumed"),
            "context_limit": workflow.get("context_limit"),
            "length_retries": workflow.get("length_retries"),
            "compact_verifier_calls": workflow.get("compact_verifier_calls"),
            "compact_fallbacks": workflow.get("compact_fallbacks"),
            "semantic_recoveries": workflow.get("semantic_recoveries"),
            "request_modes": workflow.get("request_modes"),
            "agent_duration_seconds": workflow.get("duration_seconds"),
        })
        if not response.ok or not body.get("success"):
            row["error"] = body.get("error") or f"HTTP {response.status_code}"
        # 失败的运行也导出当前零件：部分完成的几何同样按 rubric 计分
        row["artifacts"] = _save_artifacts(args.sw_url, stem)
    except Exception as exc:
        row["error"] = str(exc)
        if body is None:
            _write_trace(trace_path, payload, status_code, None, str(exc))
    finally:
        try:
            _close_documents(args.sw_url)
        except Exception as exc:
            row["cleanup_error"] = str(exc)
    row["duration_seconds"] = round(time.perf_counter() - started, 2)
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--track", choices=sorted(TRACKS), required=True,
                        help="text = 100 text-to-part tasks (easy/medium/hard = one split); three_view = 50 drawings")
    parser.add_argument("--ids", nargs="*", help="case ids (default: all tasks of the track)")
    parser.add_argument("--model", default=None, help="model id (default: WORKFLOW_CAD_MODEL from .env)")
    parser.add_argument("--reasoning-effort", choices=("none", "minimal", "low", "medium", "high", "xhigh"),
                        default="medium", help="sent on every LLM request (paper protocol: medium)")
    parser.add_argument("--no-reasoning-effort", action="store_true",
                        help="do not send reasoning_effort (provider does not support it)")
    parser.add_argument("--max-llm-calls", type=int, default=40)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--lang", choices=sorted(PROMPT_FIELDS),
                        help="prompt language (default: en for text, zh for three_view, as in the paper)")
    parser.add_argument("--no-compact-context", dest="compact_context", action="store_false",
                        help="send the full history every turn (not the paper protocol)")
    parser.add_argument("--no-view-tool", dest="view_tool", action="store_false",
                        help="do not offer the view_model screenshot tool (required for text-only models; "
                             "three-view tasks always need an image-capable model)")
    for flag, help_text in (
        ("profile-precheck", "send profiles without the 2D geometry pre-check"),
        ("post-check-rollback", "disable geometric post-checks and automatic rollback"),
        ("semantic-face-refs", "allow only raw face#<index> references"),
        ("canonical-uv-frames", "use SolidWorks native sketch frames instead of canonical (u,v)"),
    ):
        parser.add_argument(f"--no-{flag}", dest=flag.replace("-", "_"), action="store_false",
                            help=f"ablation: {help_text}")
    parser.add_argument("--web-url", default="http://localhost:5000")
    parser.add_argument("--sw-url", default=None, help="default: SW_API_URL or http://localhost:5100")
    parser.add_argument("--name", help="run name; outputs go to runs/<name>/ (default: <track>_<timestamp>)")
    parser.add_argument("--resume", action="store_true",
                        help="keep finished runs from runs/<name>/runs.json; runs that errored or were interrupted "
                             "(llm_error / sw_lost / resume_failed) continue from their checkpoints")
    parser.add_argument("--sw-restarts", type=int, default=None,
                        help="SolidWorks watchdog: restart SolidWorks + service before a run when either is down or "
                             "SolidWorks exceeds --sw-max-private-gb; a run that loses SolidWorks is resumed from its "
                             "checkpoint up to this many times (default: 2 for text, 3 for three_view; 0 = off)")
    parser.add_argument("--sw-max-private-gb", type=float, default=12.0)
    parser.add_argument("--pause-every", type=int, default=None,
                        help="pause 5 s after every N runs to let SolidWorks settle (default: 3 for text, 0 otherwise)")
    args = parser.parse_args()

    defaults = TRACK_DEFAULTS["three_view" if args.track == "three_view" else "text"]
    args.lang = args.lang or defaults["lang"]
    args.sw_restarts = defaults["sw_restarts"] if args.sw_restarts is None else args.sw_restarts
    args.pause_every = defaults["pause_every"] if args.pause_every is None else args.pause_every
    args.model = args.model or os.environ.get("WORKFLOW_CAD_MODEL")
    if not args.model:
        parser.error("no model: pass --model or set WORKFLOW_CAD_MODEL in workflow_cad/.env")
    args.reasoning_effort = None if args.no_reasoning_effort else default_reasoning_effort(args.model, args.reasoning_effort)
    args.web_url = args.web_url.rstrip("/")
    args.sw_url = (args.sw_url or os.environ.get("SW_API_URL") or "http://localhost:5100").rstrip("/")
    args.out_dir = CODE_ROOT / "runs" / (args.name or datetime.now().strftime(f"{args.track}_%Y%m%d_%H%M"))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    log_path = args.out_dir / "runs.json"

    rows = json.loads(log_path.read_text(encoding="utf-8")) if args.resume and log_path.exists() else []
    if rows:
        for key in PROTOCOL_KEYS:
            mismatched = {row.get(key) for row in rows} - {getattr(args, key)}
            if mismatched:
                parser.error(f"--resume: {log_path} was run with {key}={mismatched.pop()!r}, "
                             f"not {getattr(args, key)!r}; use a new --name")
        rows = list({(row["case"], row["repeat"]): row for row in rows if not needs_rerun(row)}.values())
        print(f"resume: keeping {len(rows)} finished runs from {log_path}", flush=True)
    done = {(row["case"], row["repeat"]) for row in rows}

    jobs = [(task, k) for task in load_tasks(args.track, args.lang, args.ids)
            for k in range(1, args.repeats + 1) if (task["case"], k) not in done]
    for index, (task, k) in enumerate(jobs, 1):
        checkpoint = args.out_dir / f"{task['case']}_r{k}.checkpoint.json"
        resuming = args.resume and checkpoint.is_file()
        print(f"[{index}/{len(jobs)}] {task['case']} r{k}{' (resume from checkpoint)' if resuming else ''}", flush=True)
        for attempt in range(1 + args.sw_restarts):
            if args.sw_restarts:
                reason = sw_watchdog.check(args.sw_url, args.sw_max_private_gb)
                if reason:
                    print(f"  [watchdog] {reason}", flush=True)
                    sw_watchdog.restart(args.sw_url)
            row = run_one(task, k, args, resume=resuming)
            lost = row.get("status") == "sw_lost" or (
                bool(row.get("error")) and sw_watchdog.check(args.sw_url, 0) is not None
            )
            if not args.sw_restarts or not lost or attempt == args.sw_restarts:
                break
            print(f"  [watchdog] SolidWorks lost during the run ({row.get('status') or row.get('error')}); "
                  "restarting and continuing from the checkpoint", flush=True)
            resuming = checkpoint.is_file()
        usage = row.get("token_usage") or {}
        print(f"    status={row.get('status')} tokens={usage.get('total_tokens')} llm_calls={row.get('llm_calls')} "
              f"error={row.get('error') or row.get('workflow_error')} {row['duration_seconds']}s", flush=True)
        rows.append(row)
        log_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.pause_every > 0 and index < len(jobs) and index % args.pause_every == 0:
            time.sleep(5.0)

    total = sum(int((row.get("token_usage") or {}).get("total_tokens") or 0) for row in rows)
    print(f"{len(rows)} runs, {total} tokens ({total / max(len(rows), 1) / 1000:.1f}k per run). "
          f"STEP files and run log in {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
