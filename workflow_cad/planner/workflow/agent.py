"""闭环建模 Agent：调用工具 → 读取真实结果 → 思考 → 调整 → 继续，直到验证通过后 finish。

使用 OpenAI 兼容的原生 tool calling；每个工具结果（成功的体积/包围盒变化，
失败的错误码与回滚信息）都回到对话里，由模型自己决定下一步。
"""

from __future__ import annotations

import copy
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .context_compact import (
    COMPACT_DISCIPLINE,
    CONTINUE_FULL_CONTEXT,
    VERIFY_TOOLS,
    compact_history,
    verifier_messages,
    verifier_tools,
    with_recovery_instruction,
    with_semantic_recovery,
)
from .tools import IMAGE_KEY, TOOL_SPECS, WorkflowSession, dumps_result, tool_specs
from .tools_v2 import WORKFLOW_VERSIONS, dumps_result_v2, tool_specs_v2

SYSTEM_PROMPT = """你是一名资深机械设计工程师，正在 SolidWorks 中用工具逐步建出用户描述的零件。

## 坐标与单位
- 所有长度单位 mm，角度单位度。模型坐标：+Y 向上（顶），+Z 向前，+X 向右。
- 除非需求另有说明，零件底面放在 Y=0、高度沿 +Y，并在 X、Z 方向上以原点为中心；回转体的轴线沿 Y。
- 每个草图平面都有固定的 (u,v) 坐标，数值就是模型坐标：法向沿 Z → u=X, v=Y；法向沿 Y → u=X, v=Z；法向沿 X → u=Z, v=Y。
  例如在顶面（法向 +Y）上 [10, -5] 表示 X=10, Z=-5。

## 草图与特征规则
- 一次 extrude/cut 调用画一个区域：外环加上它内部的内环（孔）。部分重叠的轮廓会被拒绝，需要拆成先后两个特征（实体会自动合并）或合并成一个 polygon。
- 在已有实体上加特征时，用语义面引用（top/bottom/left/right/front/back、face(+X, innermost) 等）或 get_model_state 返回的 face#index，不要猜测。
- cut 默认朝实体内部切；hole 可以一次打多个同径孔；重复特征优先用 circular_pattern / linear_pattern。
- revolve 的轮廓是截面的一半，必须整体位于轴线一侧，可以贴着轴线。
- 带圆角的外形（耳片、圆角板、腰形孔、扇形窗口、带圆弧的截面）直接在轮廓里表达：rect/polygon 的 corner_radius、slot、annular_sector 或 path 的圆弧段，而不是先画尖角再补 fillet。
- 需要在没有现成平面的位置画草图时（悬空的凸台、离开实体表面一段距离的特征），先用 ref_plane 从已有平面偏移出基准面，再把它的名称作为 plane。
- 对称的特征建好一侧后用 mirror 镜像；整个零件左右对称时也可以先建一半再 mirror(body=true)。
- 侧凸台、支管接到已有实体时用 extrude(..., up_to=面或 body)，不要估一个 depth。
- 沉头孔用 counterbore / countersink，螺纹底孔用 tapped_hole；不要拆成两次普通 cut。
- 筋用 rib（开放线段，连接已有两个面）；弯管、沿路径的实体用 sweep；变截面用 loft。
- 空心壳体用 shell 抽掉开口面；侧面斜度用 draft，不要靠猜拉伸深度冒充。
- 钣金平板用 sheet_metal（必须是零件的第一特征）。改已有特征的尺寸用 edit_feature，不要删除重做。
- fillet/chamfer 一般放在最后，edges 不确定时先用 get_model_state 查看几何。

## 工作方式
1. 先读懂需求，列出总体尺寸和关键特征；可以用 set_parameters 定义驱动参数，之后用 "=表达式" 引用。
2. 先建基体，再逐个添加特征。每次调用后检查返回的 volume_delta_mm3 与 bbox_mm 是否符合预期。
3. 工具失败时会自动回滚，模型保持调用前的状态。阅读错误码和提示，修改参数或换一种做法再试；不要重复完全相同的失败调用。做错的特征可以用 delete_feature 删除。
4. 全部完成后调用 get_model_state，逐项核对总体尺寸、孔数、特征是否满足需求；不满足就继续修改。
5. 核对无误后调用 finish，并在 summary 中说明零件的组成与关键尺寸。
"""

SYSTEM_PROMPT_V2 = """你是一名资深机械设计工程师，正在 SolidWorks 中用工具逐步建出用户描述的零件。

## 坐标与单位
- 所有长度单位 mm，角度单位度。SolidWorks 基准面：front_plane = XY（法向 +Z），top_plane = XZ（法向 +Y），right_plane = YZ（法向 +X）。
- 需求给了坐标系或坐标（如 "Z 轴向上"、"x ∈ [−50, 50]"、"底面在 z = 0"）时，严格按需求的坐标建模，不要换轴、不要平移。
  需求没有说明时：+Y 向上，底面放在 Y=0，X、Z 方向以原点为中心，回转体轴线沿 Y。
- 每个草图平面都有固定的 (u,v) 坐标，数值就是模型坐标：法向沿 Z → u=X, v=Y；法向沿 Y → u=X, v=Z；法向沿 X → u=Z, v=Y。
- 平面最稳定的写法是 "Z=10"、"Y=-12.5"、"X=0"：垂直于该轴、位于该坐标处的平面，法向为 +轴，自动创建或复用基准面。
  实体面用 face(+Z, outermost) 这类方向写法；top/bottom/front/back/left/right 固定指 ±Y/±Z/±X，Z 向上的零件不要用 top/bottom。
  face#index 每个特征之后都可能重新编号，只能用最新一次 get_model_state 里的。

## 草图与特征规则
- 一次 extrude/cut 画一个区域：外环加上它内部的内环（孔）。部分重叠的轮廓会被拒绝，需要拆成先后两个特征（实体会自动合并）或合并成一个 polygon/path。
- 零件必须是单一实体：每个新凸台都要和已有实体有面接触或伸入其中（建议伸入 ≥0.5mm）；只在一条线或一个点上相切（圆柱贴平面、两圆柱相切、棱对棱）会生成独立实体并被拒绝。
- 拉伸方向：基准面和 "Z=…" 平面默认沿 +法向，实体面默认沿外法向；direction=both 时 depth 是总厚度（两侧各一半）。
- cut 默认朝实体内部切。单向 through_all 只切穿草图平面一侧；草图平面（含实体面）背后还有凸台、轮毂等材料时，
  要整根贯穿就在零件端面上画，或用 direction=both。
- L 形、U 形、T 形、台阶等截面不变的形状，用一个 polygon/path 画出整个截面再拉伸一次，比多块拼接可靠。
- 外形上的圆角（板的竖直棱、耳片端部、槽口）直接在轮廓里表达：rect/polygon 的 corner_radius、slot、hull、annular_sector 或 path 的圆弧段；
  fillet/chamfer 只用于轮廓无法表达的棱（如顶面一圈的边），并放在最后。
- path 的半圆弧用 through 给出弧上一点；只给 center 的 180° 圆弧必须写 ccw。两圆外公切线外形（连杆、耳片）用 hull。
  两圆相交的 "8" 字形（齿轮腔等）不是 hull 也不是长圆形：两个圆分别 cut 一次，或用 path 画两段大圆弧。
- hull 的两个圆直径不等时，外公切线不平行，没有等宽直边。等宽手柄、板条用 rect 或等径圆的 hull；锥形耳片才用不等径 hull。
- slot 的 start/end 是中心线端点（含两端半圆圆心），净开口还要再算 ±width/2。径向槽若要求内缘 ≥ R，则 start 到原点的距离 ≥ R + width/2。
  轮辐、连杆这类细长圆柱或矩形条：在轮毂外与轮缘之间单独画 circle/rect 再拉伸或阵列，不要用穿过轴线的宽 slot（会堵住中心孔）。
  圆柱形轮辐的截面是圆：在垂直于轮辐的平面上画 circle 沿径向拉伸（或 sweep 的 profile_diameter）；在中面上拉伸 slot/rect 得到的是两面平的扁条。
- 圆周均布的孔用 hole 的 polar（center、radius 或 pcd、count、start_deg）；角度在草图 (u,v) 内从 +u 转向 +v。
  圆周阵列其它特征用 circular_pattern，并总是给 center；angle_deg 是阵列覆盖的总角度，整圈均分时省略。线性重复用 linear_pattern。
- 为了切透而把切除轮廓伸出实体边界时，沿原边线的方向延长（斜边保持原斜率）；题面给定的宽度仍在题面给定的位置上，不要挪到延长后的端点。
- revolve 的轮廓是截面的一半，必须整体位于轴线一侧，可以贴着轴线。
  回转体上的凹圆角（辐板与轮缘交接等）先画锐边剖面，再统一 fillet；不要把圆角画进 revolve 轮廓后又做特征圆角。
- 侧凸台、支管接到已有实体时用 extrude(..., up_to=面或 body)，不要估一个 depth。
- 沉头孔用 counterbore / countersink，螺纹底孔用 tapped_hole；筋用 rib（底板与背板之间的三角形加强）；弯管用 sweep；变截面用 loft；空心壳体用 shell；斜度用 draft；钣金用 sheet_metal。
- 杯/管外壁上的环形把手：草图平面要含轴线，环心放在壁外，使环的内径不进入内腔；不要把圆心贴在外壁上。
- 径向紧定螺钉孔、油孔等“钻到某个孔为止”的孔：depth 取外表面到该孔壁的距离（如 (轮毂外径 − 轴孔直径)/2），最多再加 1mm；
  钻通后不要再加深，也不要 through_all，否则会打到孔的对侧壁。
- 题面给出钻尖角（如 118° 锥底）的盲孔：hole / tapped_hole 加 tip_angle，depth 为全直径段深度；不要用 loft 或 revolve 自己拼锥底。
- 英制钻头代号（#21、"H"、17/64）和螺纹底孔（10-32 UNF、M8）直接把代号写进孔径，由系统查表换算；不要凭记忆换算成 mm。
- 轴线不沿坐标轴的孔和圆柱（斜孔、按纬度/经度给出的径向接管、指向某点的斜柱）用 axis_cylinder：
  给轴上一点 + direction（向量、{lat_deg, lon_deg} 或 {toward}），范围写成沿轴距离或 {z: 值}，不要自己算端点坐标；
  接管的凸台和内孔用同一个 origin/direction，只改 from/to 和直径，并核对结果回显的 axis。
- 双盘 + 立柱类零件：先拉伸贯通两盘间距的立柱（或一次画出柱+盘截面），再贴合拉伸第二盘并保持题面给定的盘厚；不要为了连体去加厚盘。
  “板的外侧面与轮毂端面齐平”表示板在轮毂长度之内、外侧面就是轮毂端面，不要贴在端面外侧。
- 题面按区间或“上端接…”给出的相邻各段首尾相接：后一段从前一段的端面开始，端面贴合就连成一体，不要把一段整段嵌进另一段。
- 孔、内腔、通槽要放在会占到它们位置的凸台之后：后拉伸的实体会把先切出的孔或内轮廓重新填上
  （例如先开环孔、再拉伸盖过它的杆；先做空心管、再把支管或凸台拉进管腔）。不确定时先做完所有实体，最后统一开孔。
- 螺栓：先杆后头（头在轴端），再在头端面做 depth 盲切六角窝，颈肩用最后的 fillet；特征成功后不要无依据地 delete 再重做。
- sweep 一般省略 profile_plane：路径第一段沿坐标轴时，截面自动放在路径起点并垂直于路径，loops 写相对路径起点的坐标（截面中心通常是 [0,0]）。
  圆截面（管、丝、弹簧）直接用 profile_diameter（空心管加 inner_diameter），不需要截面平面；
  空间弯管用 path_3d（折线 + corner_radius；各弯半径不同用 corner_radii 逐角给出），弹簧/螺旋槽用 helix（变螺距时 pitch 写 [[圈数, 螺距], ...]）。
- 由公式定义的曲线（渐开线齿廓、涡旋、凸轮廓线、翼型、摆线、变螺距或非圆螺旋等）不要自己算坐标、手写几十上百个点：
  平面轮廓里写 {curve:{u:"…t…", v:"…t…", t:[t0, t1]}} 段或 {type:"curve", u, v, t} 轮廓，空间路径写 path_3d={curve:{x, y, z, t}}，
  由系统按公式采样成光滑样条。表达式可引用 set_parameters 的参数；sin/cos 用弧度，sind/cosd 用度；分段函数用 step/clamp/min/max。
  平面曲线的等距线（滚子凸轮实际廓线、等壁厚轮廓）加 offset 由系统沿法向偏移，不要自己推导偏移公式。
  手写长点列既容易算错，也会让回复过长被截断。
- loft 首尾截面可以收成一点（{plane, point}）；需要控制中间形状时加 guides，要和相邻段平滑相接时用 start_tangent/end_tangent=normal。
- 改已有特征的尺寸用 edit_feature。delete_feature 会连带删除依赖它的后续特征（结果的 also_removed），删除前想清楚。

## 每步核对
- 每个特征的结果都有 volume_delta_mm3、bbox_mm、extent_mm（本特征在模型坐标中的范围）、removal_ratio/fill_ratio（实际体积变化 ÷ 轮廓面积×深度）
  和 new_cylinders（新出现的孔/凸台圆柱面及其轴线位置）。逐项和预期比较；出现 warnings 时先处理再继续。
- 倒圆/倒角结果的 estimated_edge_length_mm 是按 90° 棱估算的被处理总棱长，和预期差很多说明边选错了。
  edge_kind 看体积变化的符号：凹角（腹板与轮毂、筋与底板交接）倒圆应增加体积，外棱倒圆减少体积；符号不对就是选到了相邻的另一条棱。
  选凹角棱时，射线从凹角外侧射向与该棱相邻的面（如腹板侧面靠近轮毂处），命中点离凹角棱约 1mm。
- 阵列结果的 expected_delta_mm3 是种子×份数，和实际相差大说明有实例没生效。

## 工作方式
1. 先读懂需求，列出总体尺寸、各特征的坐标与数量；可以用 set_parameters 定义驱动参数，之后用 "=表达式" 引用。
   "相距 / 距轴线 / 偏心 / 中心距 X mm" 是中心到中心的距离，直接用 X，不要除以 2；只有直径换半径才除以 2。
   有方位要求的特征（"沿某条槽的方向"、"与销孔错开 30°"），先写出每个参照特征的实际方位角，再算这个特征的方位。
2. 先建基体，再逐个添加特征。互不依赖的特征可以在一次回复里并行调用多个工具，节省调用次数。
3. 工具失败时会自动回滚，模型保持调用前的状态。阅读错误码和提示，修改参数或换一种做法；同一个失败的调用不会被执行第三次。
4. 每个工具结果里有 llm_calls_left（剩余的模型调用次数），据此安排节奏，留出核对和 finish 的次数。
5. 全部完成后调用 get_model_state，逐项核对：总体尺寸、孔/凸台的数量与直径（cylinder_groups）、只有一个实体；不满足就继续修改。
6. 核对无误后调用 finish，并在 summary 中说明零件的组成与关键尺寸。
"""
STATE_PLACEHOLDER = "（此前的 get_model_state 结果已省略，以最新一次为准）"
BUDGET_WARNING_FRACTION = 0.25
MAX_IDENTICAL_FAILURES = 2
SEMANTIC_FAILURE_THRESHOLD = 3
BLOCKED_CODES = {"DUPLICATE_CALL", "REPEATED_FAILURE"}


DRAWING_NOTE = (
    "附图是零件的三视图（第三角画法）。图纸坐标与模型坐标一致：主视图沿 -Z 方向看（图上右 = +X、上 = +Y）；"
    "俯视图在主视图上方，从 +Y 往下看（图上右 = +X、下 = +Z）；右视图在主视图右方，从 +X 看（图上右 = -Z、上 = +Y）。"
    "实线是可见边，虚线是隐藏边，点画线是中心线。全部尺寸从图纸读取。"
)
RENDERED_PLACEHOLDER = "（此前 render_views 的三视图已省略，只保留最新一张）"
IMAGE_PLACEHOLDER_V2 = "（此前的图片已省略，只保留最新一张）"
IMAGE_CAPTIONS = {
    "render_views": "render_views：当前零件的三视图如下，请与输入图纸逐个视图对照。",
    "view_model": "view_model：SolidWorks 中当前零件的截图如下，每格上方标有视向与坐标方向。",
}
# 续跑时不需要重放的工具：只读查询，不改变零件
NO_REPLAY_TOOLS = {"get_model_state", "render_views", "view_model", "finish"}
RESUMABLE_STATUSES = {"running", "llm_error", "sw_lost"}
ENVIRONMENT_ERRORS = {"NO_PART", "SW_UNAVAILABLE"}


def _image_part(image_b64: str, mime: str) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}}


# 未显式指定 reasoning_effort 时按模型取默认值；键是去掉 "basic/" 之类前缀后的完整模型名（小写）
DEFAULT_REASONING_EFFORTS = {
    "qwen3.8-flash-next-fp8": "medium",
    "claude-sonnet-5": "medium",
    "claude-opus-5": "medium",
    "gemini-3.1-pro": "medium",
    "deepseek-v4-pro": "medium",
    "gpt-5.6-sol": "medium",
    "kimi-k3": "medium",
    "glm-5.3": "medium",
    # GLM-4.6V 不区分推理强度；medium 在兼容接口上表示开启 thinking。
    "glm-4.6v": "medium",
}
# 输入 + 推理 + 输出共用的上下文窗口（token）。已知窗口的模型在输入变长时会按服务端报告的输入长度
# 自动压缩本轮输出；未列出的模型不做主动预算处理。自部署模型的窗口取决于部署参数，可用
# WORKFLOW_CAD_CONTEXT_LIMIT 环境变量覆盖。
CONTEXT_LIMITS = {
    # 论文中自部署的 Qwen3.8-Flash-Next-FP8（--max-model-len 73728）
    "qwen3.8-flash-next-fp8": 73728,
    "glm-4.6v": 65536,
    "claude-opus-5": 1_000_000,
    "gemini-3.1-pro": 1_048_576,
    "deepseek-v4-pro": 1_000_000,
    "gpt-5.6-sol": 1_000_000,
    "kimi-k3": 1_048_576,
    "glm-5.3": 1_048_576,
    "hy4": 960_000,
}
# 单轮输出上限（截断重试时翻倍的封顶值）。推理模型单次思考可能超过 8K，不能封得太低；
# 未列出的模型用 DEFAULT_MAX_OUTPUT_TOKENS。
MAX_OUTPUT_TOKENS: dict[str, int] = {
    # 给输入、视觉 token 和工具 schema 至少留半个窗口；服务端返回精确输入
    # token 数时，complete_within_context 还会继续收缩本轮输出预算。
    "glm-4.6v": 32768,
    "claude-opus-5": 128000,
    "gemini-3.1-pro": 64000,
    "deepseek-v4-pro": 50000,
    "gpt-5.6-sol": 128000,
    "kimi-k3": 32000,
    "glm-5.3": 48000,
}
DEFAULT_MAX_OUTPUT_TOKENS = 32000
COMPACT_VERIFIER_MAX_TOKENS = 4096
CONTEXT_MARGIN = 64
MIN_OUTPUT_TOKENS = 2048
_CONTEXT_OVERFLOW = re.compile(r"maximum context length is \d+ tokens.*?prompt contains at least (\d+) input tokens", re.S)
_OPAQUE_CONTEXT_OVERFLOW = re.compile(r"context_length_exceeded|prompt is too long", re.I)


def _model_key(model: str) -> str:
    return str(model or "").rsplit("/", 1)[-1].strip().lower()


def context_limit_for(model: str) -> int | None:
    override = os.environ.get("WORKFLOW_CAD_CONTEXT_LIMIT")
    return int(override) if override else CONTEXT_LIMITS.get(_model_key(model))


def _is_glm(model: str) -> bool:
    return _model_key(model) == "glm-4.6v"


def _prepare_glm_request(request: dict) -> dict:
    """Build and validate the GLM-4.6V OpenAI-compatible request.

    Keep this provider-specific so existing L1 request bytes remain unchanged.
    GLM's deployed context window counts input, vision, reasoning and final
    output together; the dynamic context retry handles the exact input count.
    """
    prepared = copy.deepcopy(request)
    maximum = CONTEXT_LIMITS["glm-4.6v"] - CONTEXT_MARGIN
    requested = prepared.get("max_tokens")
    if isinstance(requested, bool) or not isinstance(requested, int) or not 0 < requested <= maximum:
        raise ValueError(f"GLM max_tokens 必须在 1–{maximum} 之间")
    messages = prepared.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("GLM 请求必须包含非空 messages")
    for index, message in enumerate(messages):
        if not isinstance(message, dict) or message.get("role") not in {
            "system", "user", "assistant", "tool",
        }:
            raise ValueError(f"GLM messages[{index}] 的 role/结构无效")

    tools = prepared.get("tools")
    if not isinstance(tools, list) or not tools:
        raise ValueError("GLM workflow 请求必须包含非空 tools")
    names: set[str] = set()
    for index, tool in enumerate(tools):
        function = tool.get("function") if isinstance(tool, dict) else None
        parameters = function.get("parameters") if isinstance(function, dict) else None
        name = function.get("name") if isinstance(function, dict) else None
        if (
            tool.get("type") != "function"
            or not isinstance(name, str)
            or not name
            or not isinstance(parameters, dict)
            or parameters.get("type") != "object"
        ):
            raise ValueError(f"GLM tools[{index}] 不是合法 function tool")
        if name in names:
            raise ValueError(f"GLM tools 包含重复名称 {name}")
        names.add(name)
        function["strict"] = True
        parameters["additionalProperties"] = False

    prepared["parallel_tool_calls"] = False
    extra_body = copy.deepcopy(prepared.get("extra_body") or {})
    template = dict(extra_body.get("chat_template_kwargs") or {})
    template["enable_thinking"] = True
    extra_body["chat_template_kwargs"] = template
    prepared["extra_body"] = extra_body

    # Force an actual UTF-8 JSON round trip before touching the provider. This
    # catches replacement characters and non-serializable values client-side.
    encoded = json.dumps(prepared, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if b"\xef\xbf\xbd" in encoded:
        raise ValueError("GLM 请求含 Unicode replacement character，拒绝发送")
    json.loads(encoded.decode("utf-8"))
    return prepared


def default_reasoning_effort(model: str, reasoning_effort: str | None = None) -> str | None:
    if reasoning_effort:
        return reasoning_effort
    return DEFAULT_REASONING_EFFORTS.get(_model_key(model))


def _workflow_system_prompt_v2(
    expected_bodies: int,
    *,
    semantic_face_refs: bool = True,
    canonical_uv_frames: bool = True,
) -> str:
    prompt = SYSTEM_PROMPT_V2
    if not canonical_uv_frames:
        prompt = prompt.replace(
            "- 每个草图平面都有固定的 (u,v) 坐标，数值就是模型坐标：法向沿 Z → u=X, v=Y；法向沿 Y → u=X, v=Z；法向沿 X → u=Z, v=Y。",
            "- 本实验不提供统一的模型轴 (u,v)。每次首次在某个平面上建模前，必须调用 "
            "inspect_sketch_frame(plane)，读取 SolidWorks 实际的局部 (s,t) 原点和基向量；"
            "紧接着的建模调用复用同一草图，所有二维点按 [s,t]（mm）填写。不要根据平面法向猜轴向或翻转。",
        )
        prompt = prompt.replace(
            "- 圆周均布的孔用 hole 的 polar（center、radius 或 pcd、count、start_deg）；角度在草图 (u,v) 内从 +u 转向 +v。",
            "- 圆周均布的孔用 hole 的 polar（center、radius 或 pcd、count、start_deg）；"
            "角度在已检查的 SolidWorks 原生草图 (s,t) 内从 +s 转向 +t。",
        )
    if not semantic_face_refs:
        prompt = prompt.replace(
            '  实体面用 face(+Z, outermost) 这类方向写法；top/bottom/front/back/left/right 固定指 ±Y/±Z/±X，Z 向上的零件不要用 top/bottom。\n'
            '  face#index 每个特征之后都可能重新编号，只能用最新一次 get_model_state 里的。',
            '  本实验不提供方向别名或语义面引用。实体面只能使用最新一次 get_model_state 返回的 face#<index>；'
            '该编号在每个特征之后都可能变化，引用前必须重新查询。',
        )
    if expected_bodies == 1:
        return prompt
    prompt = prompt.replace(
        "- 零件必须是单一实体：每个新凸台都要和已有实体有面接触或伸入其中（建议伸入 ≥0.5mm）；"
        "只在一条线或一个点上相切（圆柱贴平面、两圆柱相切、棱对棱）会生成独立实体并被拒绝。",
        f"- 本任务要求恰好 {expected_bodies} 个分开的实体。允许建立彼此不接触的实体，但实体总数不得超过"
        f" {expected_bodies}；同一实体内部的新凸台仍要与该实体有面接触或伸入其中（建议伸入 ≥0.5mm）。",
    )
    return prompt.replace(
        "总体尺寸、孔/凸台的数量与直径（cylinder_groups）、只有一个实体",
        f"总体尺寸、孔/凸台的数量与直径（cylinder_groups）、实体数量恰好为 {expected_bodies}",
    )


def _context_overflow_prompt_tokens(exc: Exception) -> int | None:
    """vLLM 式的超长报错（400）里给出的输入 token 数；不是这类错误时返回 None。"""
    match = _CONTEXT_OVERFLOW.search(str(exc))
    return int(match.group(1)) if match else None


def _is_opaque_context_overflow(exc: Exception) -> bool:
    """Some providers report an overflow without a usable input-token count."""
    return bool(_OPAQUE_CONTEXT_OVERFLOW.search(str(exc)))


def raw_response(response: Any) -> dict:
    """完整的 provider 响应（含 reasoning_content、finish_reason、逐次 usage），只用于记录。"""
    dump = getattr(response, "model_dump", None)
    if callable(dump):
        try:
            return json.loads(json.dumps(dump(mode="json"), ensure_ascii=False, default=str))
        except Exception:
            pass
    return {"repr": repr(response)}


FINISH_REASONS = {"stop", "length", "tool_calls", "content_filter", "function_call"}
STREAM_ATTEMPTS = 3


class StreamFailed(RuntimeError):
    """网关在流中途以非标准 finish_reason（如 error）结束：上游临时故障，可原样重试。"""


def _streamed_completion(client: Any, **kwargs: Any) -> Any:
    """流式请求并拼回完整的 ChatCompletion：长回复不会因为上游等整段响应而读超时。"""
    from openai.types.chat import ChatCompletion

    head: dict = {}
    content, reasoning, finish_reason, usage = [], [], None, None
    calls: dict[int, dict] = {}
    for chunk in client.chat.completions.create(stream=True, stream_options={"include_usage": True}, **kwargs):
        head = head or {"id": chunk.id, "created": chunk.created, "model": chunk.model}
        if getattr(chunk, "usage", None) is not None:
            usage = chunk.usage.model_dump(mode="json")
        for choice in chunk.choices or []:
            delta = choice.delta
            if delta.content:
                content.append(delta.content)
            if getattr(delta, "reasoning_content", None):
                reasoning.append(delta.reasoning_content)
            for tc in delta.tool_calls or []:
                slot = calls.setdefault(tc.index, {"id": None, "type": "function",
                                                   "function": {"name": "", "arguments": ""}})
                slot["id"] = slot["id"] or tc.id
                if tc.function is not None:
                    if tc.function.name and not slot["function"]["name"]:
                        slot["function"]["name"] = tc.function.name
                    slot["function"]["arguments"] += tc.function.arguments or ""
            if choice.finish_reason:
                finish_reason = choice.finish_reason
    if finish_reason is not None and finish_reason not in FINISH_REASONS:
        raise StreamFailed(f"流以 finish_reason={finish_reason} 结束: {''.join(content)[-300:]}")
    message: dict = {"role": "assistant", "content": "".join(content) or None,
                     "tool_calls": [calls[i] for i in sorted(calls)] or None}
    if reasoning:
        message["reasoning_content"] = "".join(reasoning)
    return ChatCompletion.model_validate({
        **head, "object": "chat.completion", "usage": usage,
        "choices": [{"index": 0, "finish_reason": finish_reason or "stop", "message": message}],
    })


def complete_request(client: Any, request: dict, stream: bool) -> Any:
    if not stream:
        return client.chat.completions.create(**request)
    for attempt in range(1, STREAM_ATTEMPTS + 1):
        try:
            return _streamed_completion(client, **request)
        except StreamFailed:
            if attempt == STREAM_ATTEMPTS:
                raise


def complete_within_context(
    complete: Callable[[dict], Any], request: dict, context_limit: int | None, log: Callable[[str], None],
) -> tuple[Any, int | None]:
    """返回 (response, None)；上下文装不下、本轮输出上限已压到 MIN_OUTPUT_TOKENS 以下时返回 (None, 输入 token 数)。
    其他错误原样抛出。"""
    requested = request["max_tokens"]
    while True:
        try:
            return complete({**request, "max_tokens": requested}), None
        except Exception as exc:
            prompt_tokens = _context_overflow_prompt_tokens(exc)
            if prompt_tokens is None and context_limit and _is_opaque_context_overflow(exc):
                # Some providers report normalized values such as 100001 > 100000
                # even for a ~1M-token request. Do not derive a budget from those
                # values or waste calls probing the same prompt; let compact mode
                # rebuild a materially smaller prompt immediately.
                log("上下文接近上限：provider 未返回可用输入 token，立即压缩上下文")
                return None, context_limit
            if prompt_tokens is None or not context_limit:
                raise
            # 服务端报的输入长度可能只是下界（上限 - 请求输出 + 1），所以每次至少缩到 3/4
            room = min(context_limit - prompt_tokens - CONTEXT_MARGIN, requested * 3 // 4)
            if room < MIN_OUTPUT_TOKENS:
                return None, prompt_tokens
            log(f"上下文接近上限：输入至少 {prompt_tokens} token，本轮 max_tokens {requested} → {room}")
            requested = room


def _first_user_message(goal: str, image_b64: str | None, image_mime: str) -> dict:
    text = f"建模需求：\n{goal}\n\n当前是一个空零件，请开始建模。"
    if not image_b64:
        return {"role": "user", "content": text}
    return {
        "role": "user",
        "content": [{"type": "text", "text": f"{text}\n\n{DRAWING_NOTE}"}, _image_part(image_b64, image_mime)],
    }


def _without_images(messages: list[dict]) -> list[dict]:
    """记录用的消息副本：图片 base64 换成占位文字，避免 trace 文件膨胀。"""
    out = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            content = [
                {"type": "text", "text": "[image]"} if part.get("type") == "image_url" else part for part in content
            ]
            message = {**message, "content": content}
        out.append(message)
    return out


def _tool_calls_payload(message: Any) -> list[dict]:
    calls = []
    for call in message.tool_calls or []:
        calls.append({
            "id": call.id,
            "type": "function",
            "function": {"name": call.function.name, "arguments": call.function.arguments or "{}"},
        })
    return calls


def _all_args_parse(calls: list[dict]) -> bool:
    if not calls:
        return False
    for call in calls:
        try:
            if not isinstance(json.loads(call["function"]["arguments"]), dict):
                return False
        except ValueError:
            return False
    return True


class WorkflowAgent:
    def __init__(
        self,
        client: Any,
        model: str,
        session: WorkflowSession,
        *,
        max_llm_calls: int = 40,
        max_tokens: int = 16000,
        temperature: float = 0.0,
        max_stalls: int = 2,
        extra_tools: list[str] | None = None,
        reasoning_effort: str | None = None,
        stream: bool = False,
        checkpoint_path: str | Path | None = None,
        version: str | None = None,
        view_tool: bool = True,
        log: Callable[[str], None] | None = None,
        context_limit: int | None = None,
        compact_context: bool = False,
        expected_bodies: int = 1,
    ):
        """version：v1 = L1，v2 = L1_v2；缺省跟随 session.version。
        view_tool：L1_v2 是否提供 view_model 截图工具（骨干模型不支持图片输入时关掉）。
        log：逐步进度输出（每次 LLM 调用、每个工具调用一行），评测时供终端监控。
        context_limit：模型上下文 token 数，缺省查 CONTEXT_LIMITS；超长时压缩本轮输出上限，仍装不下则以
        context_exceeded 结束。
        compact_context：仅 L1_v2 生效；对请求副本压缩旧工具结果，并用紧凑核对请求决定 finish/回退。
        缺省 false，保持历史评测行为。
        expected_bodies：compact L1_v2 任务期望的实体数；缺省 1，旧任务行为不变。"""
        self.log = log
        self.context_limit = context_limit or context_limit_for(model)
        model_output_limit = MAX_OUTPUT_TOKENS.get(_model_key(model))
        self.max_output_tokens = model_output_limit or DEFAULT_MAX_OUTPUT_TOKENS
        self.version = version or getattr(session, "version", "v1")
        if self.version not in WORKFLOW_VERSIONS:
            raise ValueError(f"未知的 workflow 版本 {self.version}")
        self.client = client
        self.stream = stream
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else None
        self.model = model
        self.session = session
        self.max_llm_calls = max_llm_calls
        self.max_tokens = min(max_tokens, model_output_limit) if model_output_limit else max_tokens
        self.temperature = temperature
        self.reasoning_effort = default_reasoning_effort(model, reasoning_effort)
        self.max_stalls = max_stalls
        self.v2 = self.version == "v2"
        self.compact_context = self.v2 and compact_context
        if isinstance(expected_bodies, bool) or not isinstance(expected_bodies, int) or expected_bodies < 1:
            raise ValueError("expected_bodies 必须是正整数")
        if expected_bodies != 1 and not self.compact_context:
            raise ValueError("expected_bodies > 1 仅支持 compact L1_v2")
        self.expected_bodies = expected_bodies
        self.view_tool = self.v2 and view_tool
        self.profile_precheck = bool(getattr(session, "profile_precheck", True))
        self.post_check_rollback = bool(getattr(session, "post_check_rollback", True))
        self.semantic_face_refs = bool(getattr(session, "semantic_face_refs", True))
        self.canonical_uv_frames = bool(getattr(session, "canonical_uv_frames", True))
        self.tools = (
            tool_specs_v2(
                extra_tools,
                view_tool=view_tool,
                semantic_face_refs=self.semantic_face_refs,
                canonical_uv_frames=self.canonical_uv_frames,
            )
            if self.v2
            else tool_specs(extra_tools)
        )
        self.image_placeholder = IMAGE_PLACEHOLDER_V2 if self.v2 else RENDERED_PLACEHOLDER
        self.system_prompt = (
            _workflow_system_prompt_v2(
                expected_bodies,
                semantic_face_refs=self.semantic_face_refs,
                canonical_uv_frames=self.canonical_uv_frames,
            )
            if self.v2
            else SYSTEM_PROMPT
        )
        self._dumps = dumps_result_v2 if self.v2 else dumps_result

    def run(
        self, goal: str, image_b64: str | None = None, image_mime: str = "image/png", *, resume: bool = False,
    ) -> dict:
        """image_b64：看图建模时的输入图纸，放在首条用户消息里，之后每次调用模型都能看到。

        设置了 checkpoint_path 时，每次拿到 LLM 回复、每轮工具执行完都把对话与中间结果落盘；
        resume=True 且存在未完成的 checkpoint 时，在当前空零件上按顺序重放已执行的工具恢复模型，
        再接着原对话继续，已拿到但还没执行的回复直接使用，不重新请求。
        """
        started = time.perf_counter()
        messages: list[dict] = [
            {"role": "system", "content": self.system_prompt},
            _first_user_message(goal, image_b64, image_mime),
        ]
        rendered_at: int | None = None
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "calls": 0}
        tool_log: list[dict] = []
        llm_responses: list[dict] = []
        finish_reasons: list[str | None] = []
        failed_signatures: dict[str, int] = {}
        failure_families: dict[str, int] = {}
        status, summary, stalls, error = "max_llm_calls", "", 0, None
        max_tokens, truncations = self.max_tokens, 0
        if self.compact_context:
            max_tokens = max(max_tokens, min(32000, self.max_output_tokens))
        pending: dict | None = None
        prior_seconds, resumed = 0.0, None
        last_round_tools: list[str] = []
        force_full_context_once = False
        length_recovery_mode: str | None = None
        length_retries = 0
        compact_verifier_calls = 0
        compact_fallbacks = 0
        semantic_recovery_pending: dict | None = None
        semantic_recoveries = 0
        request_modes: list[str] = []
        compact_requests: list[dict] = []

        # 未指定时不发送该字段，保持与历史结果相同的请求体（由服务端默认值决定推理强度）。
        extra = {"reasoning_effort": self.reasoning_effort} if self.reasoning_effort else {}
        saved = self._load_checkpoint(goal) if resume else None
        done = False
        if saved:
            messages = saved["messages"]
            if self.expected_bodies != 1:
                messages[0] = {"role": "system", "content": self.system_prompt}
            messages[1] = _first_user_message(goal, image_b64, image_mime)
            rendered_at = saved.get("rendered_at")
            if rendered_at is not None:
                messages[rendered_at]["content"] = self.image_placeholder
                rendered_at = None
            usage, tool_log, llm_responses = saved["usage"], saved["tool_log"], saved["llm_responses"]
            finish_reasons, failed_signatures = saved.get("finish_reasons", []), saved["failed_signatures"]
            failure_families = dict(saved.get("failure_families") or {})
            stalls, truncations, max_tokens = saved["stalls"], saved["truncations"], saved["max_tokens"]
            pending, prior_seconds = saved.get("pending"), float(saved.get("duration_seconds") or 0)
            last_round_tools = list(saved.get("last_round_tools") or [])
            force_full_context_once = bool(saved.get("force_full_context_once", False))
            length_recovery_mode = saved.get("length_recovery_mode")
            length_retries = int(saved.get("length_retries") or 0)
            compact_verifier_calls = int(saved.get("compact_verifier_calls") or 0)
            compact_fallbacks = int(saved.get("compact_fallbacks") or 0)
            semantic_recovery_pending = saved.get("semantic_recovery_pending")
            semantic_recoveries = int(saved.get("semantic_recoveries") or 0)
            request_modes = list(saved.get("request_modes") or [])
            compact_requests = list(saved.get("compact_requests") or [])
            if self.compact_context:
                max_tokens = max(max_tokens, min(32000, self.max_output_tokens))
            mismatch = self._replay(tool_log)
            resumed = {"from_llm_calls": usage["calls"], "replayed_tools": len(tool_log), "mismatch": mismatch}
            self._log(f"续跑：重放 {len(tool_log)} 个工具，从第 {usage['calls']} 次 LLM 调用继续"
                      + (f"，重放不一致：{mismatch}" if mismatch else ""))
            if mismatch:
                status, error, pending, done = "resume_failed", mismatch, None, True
            elif saved.get("status") not in RESUMABLE_STATUSES:
                # 上次已经正常结束，只是结果没送回评测端：恢复模型后直接返回原结果
                status, summary, error, pending, done = saved["status"], saved["summary"], saved["error"], None, True

        def checkpoint(current_status: str = "running") -> None:
            self._save_checkpoint({
                "goal": goal, "model": self.model, "status": current_status, "summary": summary,
                "error": error, "messages": _without_images(messages), "rendered_at": rendered_at,
                "usage": usage, "tool_log": tool_log, "llm_responses": llm_responses,
                "finish_reasons": finish_reasons, "failed_signatures": failed_signatures, "stalls": stalls,
                "failure_families": failure_families,
                "truncations": truncations, "max_tokens": max_tokens, "pending": pending, "resumed": resumed,
                "reasoning_effort": self.reasoning_effort,
                "compact_context": self.compact_context, "last_round_tools": last_round_tools,
                "expected_bodies": self.expected_bodies,
                "profile_precheck": self.profile_precheck,
                "post_check_rollback": self.post_check_rollback,
                "semantic_face_refs": self.semantic_face_refs,
                "canonical_uv_frames": self.canonical_uv_frames,
                "force_full_context_once": force_full_context_once,
                "length_recovery_mode": length_recovery_mode, "length_retries": length_retries,
                "compact_verifier_calls": compact_verifier_calls, "compact_fallbacks": compact_fallbacks,
                "semantic_recovery_pending": semantic_recovery_pending,
                "semantic_recoveries": semantic_recoveries,
                "request_modes": request_modes, "compact_requests": compact_requests,
                "duration_seconds": round(prior_seconds + time.perf_counter() - started, 2),
            })

        while not done and (pending is not None or usage["calls"] < self.max_llm_calls):
            if pending is None:
                request_mode = "full"
                request_messages = messages
                request_tools = self.tools
                consume_full_fallback = False
                consume_semantic_recovery = False
                if self.compact_context:
                    latest_image = (
                        messages[rendered_at]
                        if rendered_at is not None and rendered_at < len(messages)
                        else None
                    )
                    verify_ready = bool(last_round_tools and last_round_tools[-1] in VERIFY_TOOLS)
                    if length_recovery_mode and length_recovery_mode.startswith("compact_verifier"):
                        try:
                            state = self.session.state_summary()
                        except Exception:
                            state = {}
                        request_messages = verifier_messages(
                            messages[1], state, latest_image, expected_bodies=self.expected_bodies,
                        )
                        request_messages.append({"role": "user", "content": COMPACT_DISCIPLINE})
                        request_tools = verifier_tools(self.tools)
                        request_mode = "compact_verifier_recovery"
                    elif length_recovery_mode:
                        request_messages = with_recovery_instruction(messages)
                        request_mode = "length_recovery"
                    elif force_full_context_once:
                        request_messages = copy.deepcopy(messages)
                        request_messages.append({"role": "user", "content": COMPACT_DISCIPLINE})
                        request_mode = "full_fallback"
                        consume_full_fallback = True
                    elif semantic_recovery_pending:
                        try:
                            state = self.session.state_summary()
                        except Exception:
                            state = {}
                        request_messages = with_semantic_recovery(
                            messages,
                            state,
                            tool=str(semantic_recovery_pending["tool"]),
                            error_code=str(semantic_recovery_pending["error_code"]),
                            count=int(semantic_recovery_pending["count"]),
                        )
                        blocked_tool = str(semantic_recovery_pending["tool"])
                        request_tools = [
                            item for item in self.tools
                            if (item.get("function") or {}).get("name") != blocked_tool
                        ]
                        request_mode = "semantic_recovery"
                        consume_semantic_recovery = True
                    elif verify_ready:
                        try:
                            state = self.session.state_summary()
                        except Exception:
                            state = {}
                        request_messages = verifier_messages(
                            messages[1], state, latest_image, expected_bodies=self.expected_bodies,
                        )
                        request_tools = verifier_tools(self.tools)
                        request_mode = "compact_verifier"
                    else:
                        request_messages = compact_history(messages)
                        request_messages.append({"role": "user", "content": COMPACT_DISCIPLINE})
                        request_mode = "compact_history"
                request_modes.append(request_mode)
                if request_mode in {
                    "compact_verifier", "compact_verifier_recovery", "length_recovery", "semantic_recovery",
                }:
                    compact_requests.append({
                        "call": usage["calls"] + 1,
                        "mode": request_mode,
                        "messages": _without_images(request_messages),
                        "tools": [
                            (item.get("function") or {}).get("name")
                            for item in request_tools
                        ],
                    })
                if request_mode.startswith("compact_verifier"):
                    compact_verifier_calls += 1
                request_max_tokens = max_tokens
                request_extra = dict(extra)
                if request_mode == "compact_verifier":
                    request_max_tokens = min(max_tokens, COMPACT_VERIFIER_MAX_TOKENS)
                    if request_extra.get("reasoning_effort") in {"medium", "high", "xhigh"}:
                        request_extra["reasoning_effort"] = "low"
                elif request_mode == "compact_verifier_recovery":
                    if request_extra.get("reasoning_effort") in {"medium", "high", "xhigh"}:
                        request_extra["reasoning_effort"] = "low"
                request = {"model": self.model, "messages": request_messages, "tools": request_tools,
                           "tool_choice": "auto",
                           "temperature": self.temperature, "max_tokens": request_max_tokens, **request_extra}
                if _is_glm(self.model):
                    request = _prepare_glm_request(request)
                try:
                    response, prompt_tokens = complete_within_context(
                        self._complete, request, self.context_limit, self._log)
                    if response is None:
                        status = "context_exceeded"
                        error = f"输入 {prompt_tokens} token，上下文上限 {self.context_limit}，剩余不足 {MIN_OUTPUT_TOKENS}"
                        self._log(f"上下文用尽：{error}")
                        break
                except Exception as exc:
                    status, error = "llm_error", f"{type(exc).__name__}: {exc}"
                    self._log(f"LLM 错误：{error[:300]}")
                    break
                llm_responses.append(raw_response(response))
                usage["calls"] += 1
                if response.usage is not None:
                    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                        usage[key] += int(getattr(response.usage, key, 0) or 0)
                choice = response.choices[0]
                self._log(
                    f"LLM #{usage['calls']}/{self.max_llm_calls} finish={getattr(choice, 'finish_reason', None)} "
                    f"累计 {usage['total_tokens']} token，{time.perf_counter() - started + prior_seconds:.0f} s"
                )
                # 推理 token 计入 max_tokens；截断（length）时部分网关会把 usage 置 0，需单独记录。
                finish_reasons.append(getattr(choice, "finish_reason", None))
                pending = {"finish_reason": getattr(choice, "finish_reason", None),
                           "content": choice.message.content or "",
                           "tool_calls": _tool_calls_payload(choice.message),
                           "request_mode": request_mode}
                if consume_full_fallback:
                    force_full_context_once = False
                if consume_semantic_recovery:
                    semantic_recovery_pending = None
                length_recovery_mode = None
                checkpoint()
            reply, pending = pending, None
            calls = reply["tool_calls"]
            # 输出被截断（推理模型常把额度用在思考上）不算停滞：丢掉残缺回复，放宽长度再要一次
            if reply["finish_reason"] == "length" and not _all_args_parse(calls):
                truncations += 1
                if self.compact_context:
                    length_retries += 1
                    length_recovery_mode = str(reply.get("request_mode") or "compact_history")
                max_tokens = min(max(max_tokens, self.max_tokens) * 2, self.max_output_tokens)
                if truncations == 1 and not self.compact_context:
                    messages.append({"role": "user", "content": "上一条回复太长被截断了。少写分析，直接输出下一步的工具调用。"})
                checkpoint()
                continue
            if self.compact_context and str(reply.get("request_mode") or "").startswith("compact_verifier"):
                call = calls[0] if len(calls) == 1 else None
                name = ((call or {}).get("function") or {}).get("name")
                try:
                    args = json.loads(((call or {}).get("function") or {}).get("arguments") or "{}")
                except ValueError:
                    args = {}
                if name == CONTINUE_FULL_CONTEXT:
                    reason = str(args.get("reason") or "紧凑核对未确认完成，需要恢复完整历史继续检查。")
                    messages.append({"role": "user", "content": f"紧凑核对结果：{reason}\n请根据完整历史继续修改。"})
                    force_full_context_once = True
                    compact_fallbacks += 1
                    last_round_tools = []
                    checkpoint()
                    continue
                if name == "finish":
                    result = self._finish(args)
                    entry = {
                        "tool": "finish", "args": args, "ok": bool(result.get("ok")),
                        "error_code": (result.get("error") or {}).get("code"),
                        "message": (result.get("error") or {}).get("message", ""),
                        "compact_verifier": True,
                    }
                    tool_log.append(entry)
                    if result.get("ok"):
                        summary = str(args.get("summary", ""))
                        status = "finished"
                        checkpoint(status)
                        break
                    reason = entry["message"] or "finish 校验未通过"
                else:
                    reason = "紧凑核对没有返回 finish 或 continue_full_context"
                messages.append({"role": "user", "content": f"紧凑核对无法结束：{reason}。请根据完整历史继续修改。"})
                force_full_context_once = True
                compact_fallbacks += 1
                last_round_tools = []
                checkpoint()
                continue
            # 放宽后的上限保留到本题结束：同一题后续步骤的思考量相近，重置会让每步都先白白截断几次
            round_start = (len(messages), len(tool_log), dict(failed_signatures))
            assistant = {"role": "assistant", "content": reply["content"]}
            if calls:
                assistant["tool_calls"] = calls
            messages.append(assistant)

            if not calls:
                stalls += 1
                if stalls > self.max_stalls:
                    status = "stalled"
                    break
                messages.append({
                    "role": "user",
                    "content": "请继续通过调用工具推进建模；确认零件满足需求后调用 finish。",
                })
                checkpoint()
                continue
            stalls = 0

            finished = False
            images: list[tuple[str, str]] = []
            seen_in_reply: set[str] = set()
            round_tools: list[str] = []
            for call in calls:
                name = call["function"]["name"]
                round_tools.append(name)
                raw_args = call["function"]["arguments"]
                try:
                    args = json.loads(raw_args) if raw_args.strip() else {}
                    if not isinstance(args, dict):
                        raise ValueError("参数必须是 JSON 对象")
                except ValueError as exc:
                    result = {"ok": False, "error": {
                        "code": "TOOL_ARGS", "message": f"参数不是合法 JSON: {exc}；收到的是: {raw_args[:300]}"}}
                    args = {"_raw": raw_args}
                    # 网关要把历史里的 arguments 解析成对象，非法 JSON 留在历史里会让之后每次请求都 400
                    call["function"]["arguments"] = "{}"
                else:
                    blocked = self._blocked(name, args, seen_in_reply, failed_signatures) if self.v2 else None
                    if blocked:
                        result = {"ok": False, "error": blocked}
                    elif name == "view_model" and not self.view_tool:
                        result = {"ok": False, "error": {"code": "TOOL_ARGS", "message": f"未知工具 {name}"}}
                    elif name == "finish":
                        result = self._finish(args)
                        finished = result["ok"]
                        if finished:
                            summary = str(args.get("summary", ""))
                    else:
                        result = self.session.call(name, args)
                code = (result.get("error") or {}).get("code")
                if code in ENVIRONMENT_ERRORS and getattr(self.session, "has_part", True):
                    # 零件文档或 SolidWorks 服务丢了，不是模型的错：撤回这一轮，留给 --resume 重放后重做
                    messages[round_start[0]:] = []
                    del tool_log[round_start[1]:]
                    failed_signatures = round_start[2]
                    status, error, pending = "sw_lost", f"{name}: {result['error'].get('message')}", reply
                    break
                if IMAGE_KEY in result:
                    images.append((name, result.pop(IMAGE_KEY)))
                was_blocked = self.v2 and (result.get("error") or {}).get("code") in BLOCKED_CODES
                if not result.get("ok") and not was_blocked:
                    signature = f"{name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
                    failed_signatures[signature] = failed_signatures.get(signature, 0) + 1
                    if failed_signatures[signature] > 1:
                        result["repeat_warning"] = "这个调用与之前失败的调用完全相同，请换一种做法。"
                    if self.compact_context and name not in NO_REPLAY_TOOLS and code:
                        family = f"{name}:{code}"
                        failure_families[family] = failure_families.get(family, 0) + 1
                        family_count = failure_families[family]
                        if family_count % SEMANTIC_FAILURE_THRESHOLD == 0:
                            semantic_recovery_pending = {
                                "tool": name,
                                "error_code": code,
                                "count": family_count,
                            }
                            semantic_recoveries += 1
                            result["recovery_note"] = (
                                f"{name} 已累计 {family_count} 次出现 {code}；"
                                "下一轮会暂时隐藏该工具，要求改用另一种策略。"
                            )
                entry = {
                    "tool": name,
                    "args": args,
                    "ok": bool(result.get("ok")),
                    "error_code": (result.get("error") or {}).get("code"),
                    "message": (result.get("error") or {}).get("message", ""),
                }
                if was_blocked:
                    entry["blocked"] = True
                tool_log.append(entry)
                if entry["ok"]:
                    self._log(f"  {name} ok")
                else:
                    self._log(f"  {name} 失败 {entry['error_code']}: {str(entry['message'])[:200]}")
                if self.v2:
                    self._annotate_v2(name, result, messages, usage["calls"])
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": self._dumps(result)})
            if status == "sw_lost":
                break
            if images and not finished:
                # 图片很占 token，历史里只保留最新一张
                if rendered_at is not None:
                    messages[rendered_at]["content"] = self.image_placeholder
                rendered_at = len(messages)
                tool, image = images[-1]
                messages.append({
                    "role": "user",
                    "content": [
                        {"type": "text", "text": IMAGE_CAPTIONS.get(tool, f"{tool}：图片如下。")},
                        _image_part(image, "image/png"),
                    ],
                })
            last_round_tools = round_tools
            if finished:
                status = "finished"
                break
            checkpoint()

        discard = getattr(self.session, "discard_inspected_sketch", None)
        if callable(discard):
            try:
                discard()
            except Exception as exc:
                error = error or f"discard_inspected_sketch: {exc}"
        final_state = None
        try:
            final_state = self.session.state_summary()
        except Exception as exc:  # 最终状态只用于记录
            error = error or f"final_state: {exc}"
        if status != "resume_failed":
            checkpoint(status)
        self._log(f"结束：status={status}，{usage['calls']} 次 LLM 调用，{len(tool_log)} 个工具调用，"
                  f"{usage['total_tokens']} token" + (f"，error={str(error)[:200]}" if error else ""))
        return {
            "status": status,
            "summary": summary,
            "error": error,
            "llm_calls": usage["calls"],
            "reasoning_effort": self.reasoning_effort,
            "context_limit": self.context_limit,
            "view_tool": self.view_tool,
            "compact_context": self.compact_context,
            "expected_bodies": self.expected_bodies,
            "profile_precheck": self.profile_precheck,
            "post_check_rollback": self.post_check_rollback,
            "semantic_face_refs": self.semantic_face_refs,
            "canonical_uv_frames": self.canonical_uv_frames,
            "request_modes": request_modes,
            "compact_requests": compact_requests,
            "length_retries": length_retries,
            "compact_verifier_calls": compact_verifier_calls,
            "compact_fallbacks": compact_fallbacks,
            "semantic_recoveries": semantic_recoveries,
            "failure_families": failure_families,
            "finish_reasons": finish_reasons,
            "tool_calls": tool_log,
            "token_usage": usage,
            "final_state": final_state,
            "messages": _without_images(messages),
            "llm_responses": llm_responses,
            "resumed": resumed,
            "duration_seconds": round(prior_seconds + time.perf_counter() - started, 2),
        }

    def _complete(self, request: dict) -> Any:
        return complete_request(self.client, request, self.stream)

    def _log(self, line: str) -> None:
        if self.log:
            self.log(line)

    def _load_checkpoint(self, goal: str) -> dict | None:
        if not self.checkpoint_path or not self.checkpoint_path.is_file():
            return None
        saved = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        if saved.get("goal") != goal or saved.get("model") != self.model:
            raise ValueError(f"checkpoint {self.checkpoint_path} 属于另一个需求或模型，不能续跑")
        if bool(saved.get("profile_precheck", True)) != self.profile_precheck:
            raise ValueError(f"checkpoint {self.checkpoint_path} 的 profile_precheck 设置与本次运行不一致")
        if bool(saved.get("post_check_rollback", True)) != self.post_check_rollback:
            raise ValueError(f"checkpoint {self.checkpoint_path} 的 post_check_rollback 设置与本次运行不一致")
        if bool(saved.get("semantic_face_refs", True)) != self.semantic_face_refs:
            raise ValueError(f"checkpoint {self.checkpoint_path} 的 semantic_face_refs 设置与本次运行不一致")
        if bool(saved.get("canonical_uv_frames", True)) != self.canonical_uv_frames:
            raise ValueError(f"checkpoint {self.checkpoint_path} 的 canonical_uv_frames 设置与本次运行不一致")
        return saved

    def _save_checkpoint(self, state: dict) -> None:
        if not self.checkpoint_path:
            return
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        state = {"version": 1, "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"), **state}
        tmp = self.checkpoint_path.with_name(self.checkpoint_path.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(tmp, self.checkpoint_path)

    def _replay(self, tool_log: list[dict]) -> str | None:
        """按原顺序重放会改动零件的工具（失败的也重放，保证特征编号一致）；结果与记录不符时返回说明。"""
        for index, item in enumerate(tool_log, 1):
            if item["tool"] in NO_REPLAY_TOOLS or "_raw" in item["args"] or item.get("blocked"):
                continue
            result = self.session.call(item["tool"], item["args"])
            result.pop(IMAGE_KEY, None)
            code = (result.get("error") or {}).get("code")
            if bool(result.get("ok")) != item["ok"] or code != item["error_code"]:
                return (f"重放第 {index} 个工具调用 {item['tool']} 时结果与记录不一致："
                        f"记录 ok={item['ok']} code={item['error_code']}，重放 ok={bool(result.get('ok'))} code={code}")
        return None

    def _finish(self, args: dict) -> dict:
        discard = getattr(self.session, "discard_inspected_sketch", None)
        if callable(discard):
            discard()
        state = self.session.state_summary()
        if not state.get("volume_mm3"):
            return {"ok": False, "error": {"code": "NO_BODY", "message": "零件中还没有实体，不能结束"}}
        bodies = int(state.get("bodies") or 1)
        if self.v2 and self.expected_bodies == 1 and bodies > 1:
            return {"ok": False, "error": {
                "code": "MULTI_BODY",
                "message": f"零件现在有 {state['bodies']} 个实体，需求要求单一实体",
                "hint": "用 get_model_state 查看各实体的范围，把没连上的部分伸入主体或删掉重做。",
                "bodies": state.get("body_list"),
            }}
        if self.v2 and self.expected_bodies != 1 and bodies != self.expected_bodies:
            return {"ok": False, "error": {
                "code": "BODY_COUNT",
                "message": f"零件现在有 {bodies} 个实体，需求要求恰好 {self.expected_bodies} 个分开的实体",
                "hint": "用 get_model_state 查看各实体范围；补齐缺失实体，或删除/合并多余实体。",
                "bodies": state.get("body_list"),
                "expected_bodies": self.expected_bodies,
            }}
        return {"ok": True, "final_state": {"bbox_mm": state["bbox_mm"], "volume_mm3": state["volume_mm3"]}}

    @staticmethod
    def _blocked(name: str, args: dict, seen: set[str], failed: dict[str, int]) -> dict | None:
        """v2：同一回复里的重复调用只执行一次；已经原样失败两次的调用不再执行。"""
        signature = f"{name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
        if signature in seen:
            return {"code": "DUPLICATE_CALL", "message": "与本次回复中前面的调用完全相同，已跳过，结果见前一个调用"}
        seen.add(signature)
        if failed.get(signature, 0) >= MAX_IDENTICAL_FAILURES:
            return {"code": "REPEATED_FAILURE",
                    "message": f"这个调用已经以完全相同的参数失败了 {failed[signature]} 次，不再执行；请换一种做法"}
        return None

    def _annotate_v2(self, name: str, result: dict, messages: list[dict], calls_used: int) -> None:
        left = max(self.max_llm_calls - calls_used, 0)
        result["llm_calls_left"] = left
        if left <= self.max_llm_calls * BUDGET_WARNING_FRACTION:
            result["budget_note"] = (
                f"只剩 {left} 次模型调用：优先完成缺失的主要特征，合并互不依赖的调用，留 1~2 次核对并 finish。"
            )
        if name == "get_model_state" and result.get("ok"):
            for message in messages:
                content = message.get("content")
                if message.get("role") == "tool" and isinstance(content, str) and content.startswith('{"ok": true, "state": '):
                    message["content"] = STATE_PLACEHOLDER
