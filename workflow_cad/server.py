"""Workflow-CAD HTTP backend: runs the part workflow agent against the SolidWorks service.

    python -X utf8 -m server [--port 5000] [--sw-url http://localhost:5100]

POST /api/run runs one closed-loop workflow episode in the current SolidWorks session and returns the
agent summary, token usage and (optionally) the full LLM trace. The part stays open in SolidWorks;
save or export it through the SolidWorks service (/api/save-part-as, /api/export-step).

The LLM endpoint comes from .env / environment variables:
    OPENAI_API_KEY, OPENAI_BASE_URL   any OpenAI-compatible Chat Completions endpoint
    WORKFLOW_CAD_MODEL                default model id (a request may override it with "model")
"""

from __future__ import annotations

import argparse
import os
import threading
import traceback
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request

from load_env import ensure_env_loaded
from planner.executor import SwExecutor

ensure_env_loaded()

CODE_ROOT = Path(__file__).resolve().parent
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")
# 不改变几何的工具：不计入建模调用统计
WORKFLOW_QUERY_TOOLS = {"get_model_state", "set_parameters", "render_views", "view_model", "finish"}
# 消融开关（论文 Table 4）；正式评测全部保持 True
ABLATION_FLAGS = ("profile_precheck", "post_check_rollback", "semantic_face_refs", "canonical_uv_frames")

app = Flask(__name__)
executor: SwExecutor | None = None
_sw_execution_lock = threading.Lock()


def _image_mime(image_b64: str, declared: str = "") -> str:
    if declared:
        return declared
    if image_b64.startswith("iVBORw0KGgo"):
        return "image/png"
    if image_b64.startswith("R0lGOD"):
        return "image/gif"
    if image_b64.startswith("UklGR"):
        return "image/webp"
    return "image/jpeg"


def run_workflow(
    instruction: str,
    *,
    model: str,
    max_llm_calls: int,
    capture_trace: bool,
    image_b64: str = "",
    image_mime: str = "image/png",
    views_tool: bool = True,
    view_tool: bool = True,
    reasoning_effort: str | None = None,
    checkpoint_path: str = "",
    resume: bool = False,
    compact_context: bool = True,
    expected_bodies: int = 1,
    **ablations: bool,
) -> dict:
    """一次闭环建模。带图纸时图纸直接交给模型（须为多模态模型），并额外提供 render_views。"""
    from openai import OpenAI

    from planner.workflow.agent import WorkflowAgent
    from planner.workflow.tools_v2 import create_session

    extra_tools = ["render_views"] if image_b64 and views_tool else None
    # 截断重试会把输出上限放到 32000，推理模型生成这么长需要数分钟
    client = OpenAI(
        api_key=os.environ.get("OPENAI_API_KEY") or "EMPTY",
        base_url=os.environ.get("OPENAI_BASE_URL") or None,
        timeout=600,
        max_retries=2,
    )
    session = create_session(
        "v2", base_url=executor.base_url, executor=executor, extra_tools=extra_tools,
        expected_bodies=expected_bodies, **ablations,
    )
    session.start_part()
    label = Path(checkpoint_path).name.removesuffix(".checkpoint.json") if checkpoint_path else "run"

    def log(line: str) -> None:
        print(f"[{datetime.now():%H:%M:%S}] [{label}] {line}", flush=True)

    agent = WorkflowAgent(
        client, model, session, max_llm_calls=max_llm_calls, extra_tools=extra_tools,
        reasoning_effort=reasoning_effort, stream=True, checkpoint_path=checkpoint_path or None, version="v2",
        view_tool=view_tool, compact_context=compact_context, expected_bodies=expected_bodies, log=log,
    )
    outcome = agent.run(instruction, image_b64=image_b64 or None, image_mime=image_mime, resume=resume)
    modeling_calls = [item for item in outcome["tool_calls"] if item["tool"] not in WORKFLOW_QUERY_TOOLS]
    results = [
        {
            "step": index,
            "operation": item["tool"],
            "success": item["ok"],
            "message": item["message"] or ("OK" if item["ok"] else ""),
            "error_code": item["error_code"],
        }
        for index, item in enumerate(modeling_calls, 1)
    ]
    token_usage = outcome["token_usage"]
    payload = {
        "success": True,
        "results": results,
        "workflow": {key: value for key, value in outcome.items() if key != "messages"},
        "token_usage": token_usage,
        "summary": {
            "total": len(results),
            "succeeded": sum(item["success"] for item in results),
            "all_ok": outcome["status"] == "finished",
            "status": outcome["status"],
            "llm_calls": outcome["llm_calls"],
            "tool_calls": len(outcome["tool_calls"]),
            "token_usage": token_usage,
        },
    }
    if capture_trace:
        payload["raw_llm_trace"] = outcome["messages"]
    return payload


@app.route("/api/ping", methods=["GET"])
def ping():
    return jsonify({"success": True, "sw_url": executor.base_url if executor else None})


@app.route("/api/run", methods=["POST"])
def run():
    """
    请求体: {
      "instruction": "Create a 100 mm cube ...",
      "model": "<model id>",          (可选；缺省用 WORKFLOW_CAD_MODEL)
      "max_turns": 40,                (可选；LLM 调用预算)
      "reasoning_effort": "medium",   (可选；原样传给每次 LLM 请求)
      "image": "<base64 或 data URI>", (可选；三视图图纸，模型须支持图片输入)
      "views_tool": true,             (可选；带图时是否提供 render_views)
      "view_tool": true,              (可选；是否提供 view_model 截图工具，纯文本模型设 false)
      "compact_context": true,        (可选；紧凑上下文，正式评测协议为 true)
      "expected_bodies": 1,           (可选；任务要求的实体数)
      "capture_trace": false,         (可选；返回完整 LLM 对话)
      "checkpoint_path": "...json",   (可选；每轮保存 agent 状态，配合 resume 续跑)
      "resume": false
    }
    """
    data = request.get_json(force=True)
    instruction = str(data.get("instruction") or "").strip()
    model = str(data.get("model") or os.environ.get("WORKFLOW_CAD_MODEL") or "").strip()
    if not model:
        return jsonify({"success": False, "error": "未指定模型：请求里给出 model，或在 .env 中设置 WORKFLOW_CAD_MODEL"}), 400
    try:
        max_turns = max(1, min(int(data.get("max_turns") or 40), 100))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "max_turns 必须是整数"}), 400
    flags = {}
    for key in ("compact_context", "views_tool", "view_tool", "capture_trace", "resume", *ABLATION_FLAGS):
        value = data.get(key, key not in ("capture_trace", "resume"))
        if not isinstance(value, bool):
            return jsonify({"success": False, "error": f"{key} 必须是布尔值"}), 400
        flags[key] = value
    expected_bodies = data.get("expected_bodies", 1)
    if isinstance(expected_bodies, bool) or not isinstance(expected_bodies, int) or not 1 <= expected_bodies <= 16:
        return jsonify({"success": False, "error": "expected_bodies 必须是 1–16 的整数"}), 400
    if expected_bodies != 1 and not flags["compact_context"]:
        return jsonify({"success": False, "error": "expected_bodies > 1 需要 compact_context"}), 400
    reasoning_effort = str(data.get("reasoning_effort") or "").strip().lower() or None
    if reasoning_effort is not None and reasoning_effort not in REASONING_EFFORTS:
        return jsonify({"success": False, "error": f"未知 reasoning_effort: {reasoning_effort}"}), 400
    image_b64 = str(data.get("image") or "").strip()
    declared_mime = ""
    if image_b64.startswith("data:") and "," in image_b64:
        header, image_b64 = image_b64.split(",", 1)
        declared_mime = header[5:].split(";", 1)[0]
    if not instruction and not image_b64:
        return jsonify({"success": False, "error": "指令与图片不能同时为空"}), 400
    checkpoint_path = str(data.get("checkpoint_path") or "").strip()
    if checkpoint_path and Path(checkpoint_path).suffix != ".json":
        return jsonify({"success": False, "error": "checkpoint_path 必须是 .json 文件"}), 400
    if executor is None:
        return jsonify({"success": False, "error": "SolidWorks executor 尚未初始化"}), 503

    from planner.workflow.agent import default_reasoning_effort

    try:
        with _sw_execution_lock:
            return jsonify(run_workflow(
                instruction,
                model=model,
                max_llm_calls=max_turns,
                capture_trace=flags["capture_trace"],
                image_b64=image_b64,
                image_mime=_image_mime(image_b64, declared_mime) if image_b64 else "image/png",
                views_tool=flags["views_tool"],
                view_tool=flags["view_tool"],
                reasoning_effort=default_reasoning_effort(model, reasoning_effort),
                checkpoint_path=checkpoint_path,
                resume=flags["resume"],
                compact_context=flags["compact_context"],
                expected_bodies=expected_bodies,
                **{key: flags[key] for key in ABLATION_FLAGS},
            ))
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(exc)}), 500


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--sw-url", default=os.environ.get("SW_API_URL") or "http://localhost:5100")
    args = parser.parse_args()

    global executor
    executor = SwExecutor(base_url=args.sw_url)
    print(f"Workflow-CAD backend: http://localhost:{args.port}  (SolidWorks service: {args.sw_url})")
    print(f"LLM endpoint: {os.environ.get('OPENAI_BASE_URL') or 'https://api.openai.com/v1'}  "
          f"default model: {os.environ.get('WORKFLOW_CAD_MODEL') or '(none)'}")
    # 单 SolidWorks 实例：请求在 _sw_execution_lock 下串行执行
    app.run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()
