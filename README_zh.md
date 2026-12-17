# Workflow-CAD 与 Workflow-CAD-Bench

[![SolidWorks 插件](https://img.shields.io/badge/SolidWorks%20插件-v1.0.0%20一键下载-2ea44f?logo=github)](https://github.com/workflowcad/Workflow-CAD/releases/tag/addin-v1.0.0) [![arXiv](https://img.shields.io/badge/arXiv-2611.38444-b31b1b.svg)](https://arxiv.org/abs/2611.38444) [![HF Paper](https://img.shields.io/badge/%F0%9F%A4%97%20Daily%20Paper-2611.38444-yellow)](https://huggingface.co/papers/2611.38444) [![Dataset](https://img.shields.io/badge/%F0%9F%A4%97%20Dataset-Workflow--CAD--Bench-blue)](https://huggingface.co/datasets/fansunqi/Workflow-CAD-Bench)

**论文：** [Mining and Simulating Engineer Workflows for Agentic CAD Modeling](https://arxiv.org/abs/2611.38444) · [项目主页](https://workflowcad.github.io) · [arXiv](https://arxiv.org/abs/2611.38444) · [Hugging Face Daily Paper](https://huggingface.co/papers/2611.38444) · [数据集](https://huggingface.co/datasets/fansunqi/Workflow-CAD-Bench)

[English](README.md) · [**SolidWorks 插件下载（v1.0.0）**](#solidworks-插件v100) · [微信交流群](#交流群)

> **最新动态（2026-12-16）—— Workflow-CAD SolidWorks 插件 v1.0.0 正式发布！**  
> 想在 SolidWorks 中直接体验自然语言建模与机构装配，**无需安装 Python、Visual Studio 或配置开发环境**？下载下方一键安装包（[**`SwAiAssistant-Setup-1.0.0.exe`**](https://github.com/workflowcad/Workflow-CAD/releases/tag/addin-v1.0.0)），连接自己的 OpenAI 兼容大模型 API 即可开箱即用。

---

## SolidWorks 插件（v1.0.0）

直接在 **SolidWorks 右侧任务窗格** 使用 Workflow-CAD：支持自然语言参数化建模、多轮对话连续修改与自动备份撤销、SolidWorks 草图 / DXF / 面板画板 / 手绘照片建模，以及常见机构的一句话装配与运动检查。

<p align="center">
  <img src="assets/addin_preview.png" alt="Workflow-CAD SolidWorks 插件界面" width="90%">
</p>

### 下载安装包

| 文件 | 大小 | 适用场景 | 下载链接 |
| --- | --- | --- | --- |
| **`SwAiAssistant-Setup-1.0.0.exe`** | 63.1 MB | **推荐**：一键向导安装（需管理员权限向 `HKLM64` 注册 64 位 SolidWorks 加载项） | [**前往下载（`addin-v1.0.0`）**](https://github.com/workflowcad/Workflow-CAD/releases/tag/addin-v1.0.0) |
| **`SwAiAssistant-1.0.0.zip`** | 90.1 MB | 免安装向导（含 `install.ps1`）或企业批量部署 | [**前往下载（`addin-v1.0.0`）**](https://github.com/workflowcad/Workflow-CAD/releases/tag/addin-v1.0.0) |

- **环境要求**：Windows 10/11 x64 · SolidWorks 2025（中文版已完整验证，其他版本待验证）· Edge WebView2 运行时（缺失时安装程序自动静默安装）· 任意 OpenAI 兼容大模型 API（**需支持工具调用**，建议上下文 ≥ 64k，支持图片输入可开启截图自查与识图建模）。
- **3 步快速上手**：
  1. 双击运行 `SwAiAssistant-Setup-1.0.0.exe`，允许管理员权限（64 位 SolidWorks 官方要求从 `HKLM64` 发现插件）后一路下一步完成安装（安装包暂未做商业代码签名，若 Windows SmartScreen 弹出提示，核对 [发布页](https://github.com/workflowcad/Workflow-CAD/releases/tag/addin-v1.0.0) SHA-256 后点击 **“更多信息” → “仍要运行”**）。
  2. 重启 SolidWorks，在右侧任务窗格打开 **「AI 建模助手」**。
  3. 首次打开按引导选择服务（内置 12 个常用服务预设及自定义接口）、填入 API Key 与模型名，点击 **「测试并保存」** 即可开始建模。
- **安全与卸载**：绝不关闭或覆盖用户打开的文档；API Key 通过 Windows DPAPI 加密存在本机 `%LOCALAPPDATA%\SwAiAssistant`；可在 Windows **「设置 → 应用」** 一键卸载。
- **完整文档**：[用户手册（中文）](addin/%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8C.md) · [User Guide (English)](addin/UserGuide_en.md) · 仅限非商业用途（[PolyForm Noncommercial License 1.0.0](LICENSE)）。

---

**Workflow-CAD** 是一个闭环的智能体 CAD 建模系统，直接驱动原生 **SolidWorks**。它的动作空间不是原子 API
调用，而是从大量特征树和装配关系中挖掘出来的**工程师级 workflow**。每个 workflow 都会解析语义几何引用，把统一的
草图坐标系映射到原生坐标系，提交前预检轮廓，执行后校验几何效果，失败时回滚。每一步之后，智能体读取真实的模型
状态（也可以请求原生渲染视图），再决定下一步。

**Workflow-CAD-Bench** 是一个包含 200 道题的智能体 CAD 建模基准：

| Track | 题数 | 输入 | 评分 |
|---|---:|---|---|
| Text-to-part | 100（easy 50 / medium 30 / hard 20） | 自然语言设计要求 | 对提交 STEP 逐题执行确定性的几何 rubric |
| Three-view-to-part | 50 | 第三角画法工程图（PNG）+ 一句中性题面 | 基于图纸的 rubric + 投影图像分 |
| Motion-aware assembly | 50 个机构，共 629 个组件角色 | 功能性装配要求 | 装配结构 rubric + 运动检查（由评测器驱动） |

本仓库包含在一台 Windows 电脑上搭建该智能体、并按论文协议完整运行 benchmark 所需的全部内容。

```
Workflow-CAD/
├── addin/                      SolidWorks 插件中英文用户手册（安装包发布在 GitHub Releases）
├── build_service.bat / run_service.bat   构建 / 启动 SolidWorks HTTP 服务
├── sw_service/                 C# SolidWorks 服务（.NET Framework 4.7.2，Xarial.XCad + COM），端口 5100
├── workflow_cad/               Python 端
│   ├── server.py               零件智能体的 HTTP 后端（/api/run），端口 5000
│   ├── planner/workflow/       零件智能体：工具、统一 (u,v) 坐标系、语义引用、轮廓预检、执行后校验与回滚、紧凑上下文
│   ├── planner/assembly_workflow/   装配智能体：关节、齿轮/丝杠耦合、自由度 / 位姿 / 运动检查
│   ├── planner/skills/recipes/ 交给装配智能体的五条挖掘出的装配策略
│   ├── geomcheck/              评测器（OpenCASCADE）：rubric、投影图像分、装配与运动评分、测试
│   └── eval/                   benchmark 运行脚本、SolidWorks 看门狗、结果汇总脚本、装配参考工具
└── benchmark/                  Workflow-CAD-Bench（题面、rubric、图纸、参考 STEP、装配规格）
```

较大的二进制文件（装配 track 的参考零件和参考装配体、text track 的参考 STEP）发布在 [Hugging Face](https://huggingface.co/datasets/fansunqi/Workflow-CAD-Bench)，见
[Benchmark 数据](#benchmark-数据)。

---

## 1. 环境要求

| | 我们测试过的版本 | 说明 |
|---|---|---|
| 操作系统 | Windows 11 x64 | SolidWorks COM 自动化只能在 Windows 上运行 |
| SolidWorks | SolidWorks 2025（中文版），已激活 | 必须能用默认零件模板新建零件。2024/2026 应该也可以（见 [2.2 节](#22-构建-solidworks-服务)） |
| Visual Studio 2022 或更新版本，或 *Build Tools for Visual Studio* | VS 2026 Community | 安装 **.NET 桌面开发** 工作负载，并勾选 **.NET Framework 4.7.2 目标包** |
| Python | 3.14.3（python.org 安装包，自带 `py` 启动器） | `cadquery-ocp==8.0.1.0.0` 需要有对应 Python 版本的 wheel，直接用 3.14 最省事 |
| Git | 任意 | |
| LLM | 任意 OpenAI 兼容的 Chat Completions 接口 | 必须支持 **tool / function calling**。三视图 track 以及默认开启的 `view_model` / `view_assembly` 工具还需要**图片输入** |

论文中所有系统都以 **Qwen3.8-Flash-Next**（自部署 FP8，上下文 73,728 token）为骨干模型。任何 OpenAI 兼容接口
都可以使用：OpenAI API、各类中转服务，或自部署的 vLLM / SGLang（需开启自动工具选择和对应模型的 tool-call parser）。

> 只给 STEP 文件打分（text 和三视图 track）既不需要 SolidWorks，也不需要 Visual Studio，只需要 Python，见
> [第 5 节](#5-评测其他-cad-系统)。

---

## 2. 环境搭建

以下命令都在 Windows 的 **PowerShell** 或 **cmd** 中执行，`<repo>` 表示克隆下来的仓库目录。

### 2.1 获取代码（以及可选的大文件）

```powershell
git clone https://github.com/workflowcad/Workflow-CAD.git
cd Workflow-CAD
```

text 和三视图 track 直接使用 `benchmark/` 即可。装配 track 的 `gold` 条件和装配阳性对照需要完整数据集：下载到 `benchmark/`（见
[Benchmark 数据](#benchmark-数据)），或者下载到其他位置并把环境变量 `WORKFLOW_CAD_BENCH` 指向该目录。

### 2.2 构建 SolidWorks 服务

```cmd
build_service.bat
```

脚本用 `vswhere` 查找 MSBuild，把 NuGet 包（Xarial.XCad 0.8.3，自带 SolidWorks Interop 程序集）还原到
`sw_service\packages`（`PATH` 中没有 `nuget.exe` 时自动下载），然后构建出
`sw_service\bin\Debug\Chapter1.ConnectToSw.exe`。

- 项目还会引用 SolidWorks 安装目录下的 `api\redist\SolidWorks.Interop.swmotionstudy.dll`。安装目录从注册表读取
  （支持 SOLIDWORKS 2024–2026）；读取失败时可显式传入：`build_service.bat "D:\Apps\SOLIDWORKS Corp\SOLIDWORKS\"`。
- 其余 Interop 引用固定为 `34.1.1.11` 版本（对应 SolidWorks 2025）。其他版本若报“找不到引用 / 版本不匹配”，
  把 `sw_service\Chapter1.ConnectToSw.csproj` 中这三个引用的版本号改为本机版本，或把 `HintPath` 指向本机
  `api\redist` 下的同名 DLL。
- 重新构建前先关闭正在运行的服务（运行时 exe 被占用）。

### 2.3 Python 环境

使用两个互相独立的虚拟环境：`venv` 用于智能体和运行脚本，`venv-occ` 用于 OpenCASCADE 评测器（智能体的
`render_views` 工具和装配零件打分也会调用它）。

```powershell
cd <repo>\workflow_cad
py -3.14 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
py -3.14 -m venv venv-occ
venv-occ\Scripts\python.exe -m pip install -r geomcheck\requirements.txt
```

检查：

```powershell
venv\Scripts\python.exe -c "import openai, flask, pydantic, requests, shapely; print('main ok')"
venv-occ\Scripts\python.exe -c "import OCP, numpy, yaml; print('occ ok')"
```

可选：运行评测器自检（不需要 SolidWorks，约 20 分钟）。它会重建三个零件 track 和装配零件 rubric 的全部参考实体
与针对性错误变体，检查参考实体得 100 分、每个错误变体恰好在预期条目上失败（应显示 `1117 passed`）：

```powershell
venv-occ\Scripts\python.exe -X utf8 -m pytest geomcheck/tests -q -p no:cacheprovider
```

### 2.4 配置 LLM

```powershell
copy .env.example .env     # 在 workflow_cad\ 下执行
```

编辑 `workflow_cad\.env`（已被 git 忽略，切勿提交）：

```ini
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://api.openai.com/v1     # 自部署服务填 http://<host>:8000/v1
WORKFLOW_CAD_MODEL=<model-id>
```

`OPENAI_BASE_URL` 填 OpenAI 兼容 API 的根路径（通常以 `/v1` 结尾，不要带 `/chat/completions`）。命令行环境中
已设置的变量优先于 `.env`。如果自部署模型的上下文窗口不在 `planner/workflow/agent.py` 的内置表中，请把
`WORKFLOW_CAD_CONTEXT_LIMIT` 设为其总窗口（输入 + 推理 + 输出），智能体在接近上限时会据此收缩输出预算。

---

## 3. 启动系统

1. **启动 SolidWorks**，以普通用户身份启动（不要“以管理员身份运行”，否则 COM 连接会失败）。
2. **启动 SolidWorks 服务**（保持窗口打开）：

   ```cmd
   run_service.bat
   ```

   服务会连接正在运行的 SolidWorks，并监听 `http://localhost:5100/`。可用 `curl http://localhost:5100/api/ping` 自检。
3. **启动 Workflow-CAD 后端**（零件 track 和交互使用需要）：

   ```powershell
   cd <repo>\workflow_cad
   venv\Scripts\python.exe -X utf8 -u -m server          # http://localhost:5000
   ```

4. **试一条设计要求**：

   ```powershell
   venv\Scripts\python.exe -c "import requests; r = requests.post('http://localhost:5000/api/run', json={'instruction': '创建 80×60×10mm 的安装板，四个角 R8 圆角，4-Ø7 贯穿孔，孔心距相邻两边各 12mm。'}, timeout=3600).json(); print(r['summary'])"
   ```

   SolidWorks 会建出带原生特征树的零件，零件保持打开。通过服务保存或导出（`POST /api/save-part-as {"savePath": ...}`、
   `POST /api/export-step {"stepPath": ...}`），用 `POST /api/close-all-documents` 关闭。

---

## 4. 评测协议（Workflow-CAD-Bench）

这是论文中 Workflow-CAD 结果所用的协议：三个 track 都使用**最新的 workflow 版本 + compact（紧凑上下文）**。
对比不同模型时只允许改变模型本身，其余设置全部保持不变。

### 4.1 固定设置

| 设置 | Text-to-part | Three-view-to-part | Assembly |
|---|---|---|---|
| 智能体 | 零件 workflow `L1_v2` + compact | 同左，图纸直接交给模型 | 零件：`L1_v2` + compact；装配：workflow v3 + compact + 加速优化 |
| 题面语言 | 英文（`prompt_en`） | 中文中性题面（`prompt`）+ 图纸 | 中文（`prompt`） |
| `reasoning_effort` | `medium` | `medium` | `medium` |
| LLM 调用预算 | 每题 40 次 | 每题 40 次 | 每个零件 40 次，装配 100 次 |
| 输出预算 | 每轮默认 32k（compact 核对请求 4k），截断时自动恢复 | 同左 | 装配每轮 16k |
| 视觉工具 | `view_model` | `view_model` + `render_views` | `view_model`（零件）、`view_assembly` |
| 每题运行次数 | 1 | 1 | 1 |
| 温度 / 缓存 | 0 / 不使用 LLM 响应缓存 | 同左 | 同左 |
| 看门狗 | `--sw-restarts 2 --sw-max-private-gb 12` | `--sw-restarts 3 --sw-max-private-gb 12` | 基础设施故障重试 1 次 |

以上都是运行脚本的默认值，下面的命令只需指定模型和运行名。

规则：

- 一个 SolidWorks 实例同一时间只服务一个评测进程，不要同时启动两个运行脚本。
- 每个模型 / 配置使用新的 `--name`。`--resume` 会拒绝在设置不一致的运行上续跑。
- 中断后用原命令加 `--resume` 续跑：外部故障（`llm_error`、SolidWorks 丢失、checkpoint 重放失败）会从保存的
  checkpoint 继续，已完成的运行保留。不要因为分数低而重跑某道题。
- 如果服务不接受 `reasoning_effort` 字段，加 `--no-reasoning-effort`（不要改填别的值），并在报告中注明。纯文本模型
  在 text 和装配 track 上加 `--no-view-tool` 并注明；三视图 track 必须支持图片输入。
- 报告中记录代码 commit、SolidWorks 版本、模型 id、模型服务配置和上下文窗口。

### 4.2 冒烟测试（每个 track 一题）

在 SolidWorks、服务和后端都已启动的情况下（在 `workflow_cad\` 下）：

```powershell
venv\Scripts\python.exe -X utf8 -u eval\run_part_bench.py --track text --ids stool --name smoke_text
venv-occ\Scripts\python.exe -X utf8 -m geomcheck.rubric --track text --artifacts runs\smoke_text --output runs\smoke_text\scores.json

venv\Scripts\python.exe -X utf8 -u eval\run_part_bench.py --track three_view --ids b01_l_bracket --name smoke_tv
venv-occ\Scripts\python.exe -X utf8 -m geomcheck.three_view --artifacts runs\smoke_tv --output runs\smoke_tv\scores.json

venv\Scripts\python.exe -X utf8 -u eval\run_assembly_bench.py --cases lead_screw_stage --name smoke_asm
```

预期：SolidWorks 依次建出一张四脚板凳和一个 L 型支架；`runs\smoke_text\` 下有 `stool_r1.step`、`.SLDPRT`、
`.trace.json`、`.checkpoint.json` 和 `runs.json`，打分输出形如 `stool_r1.step: score=100.0 ... accepted=True`。装配冒烟测试
会生成丝杠滑台的 6 个零件并完成装配，最后打印 `parts=... assembly=... motion=... e2e=...`。若某一步失败，见
[第 6 节](#6-常见问题)。

### 4.3 Track 1：text-to-part（100 题）

```powershell
# 1) 建模 100 题（easy 50 + medium 30 + hard 20），每题一个 STEP，写到 runs\text_<tag>\
venv\Scripts\python.exe -X utf8 -u eval\run_part_bench.py --track text --model <model-id> --name text_<tag>

# 2) 由 STEP 离线打分（不需要 SolidWorks 和 LLM）
venv-occ\Scripts\python.exe -X utf8 -m geomcheck.rubric --track text --artifacts runs\text_<tag> --output runs\text_<tag>\scores.json

# 3) 可选的细分统计：均分及 bootstrap 95% 置信区间、pass@1、核心形体率、按零件类别分解
venv-occ\Scripts\python.exe -X utf8 -m geomcheck.bench --track text summary runs\text_<tag>\scores.json --repeats 1
```

`--track easy|medium|hard` 只运行或只评分其中一组。缺少 STEP 的题记 0 分。

### 4.4 Track 2：three-view-to-part（50 题）

```powershell
venv\Scripts\python.exe -X utf8 -u eval\run_part_bench.py --track three_view --model <multimodal-model-id> --name tv_<tag>
venv-occ\Scripts\python.exe -X utf8 -m geomcheck.three_view --artifacts runs\tv_<tag> --output runs\tv_<tag>\scores.json
venv-occ\Scripts\python.exe -X utf8 -m geomcheck.bench --track three_view summary runs\tv_<tag>\scores.json --repeats 1
```

图纸直接交给模型，没有单独的 OCR / 读图阶段。`geomcheck.three_view` 会在每条 rubric 结果中附上投影图像分；
`--diff-dir <dir>` 可输出每题的差异图。`c3_gear_pair` 和 `d17_pipe_clamp` 要求恰好两个实体，运行脚本会把这一点告诉智能体。

### 4.5 Track 3：motion-aware assembly（50 个机构）

装配运行脚本自己驱动零件智能体和装配智能体，因此不需要 `server.py`（但需要 SolidWorks 和服务）。

```powershell
venv\Scripts\python.exe -X utf8 -u eval\run_assembly_bench.py --model <model-id> --name asm_<tag>
```

每个测例先由零件智能体按提示词逐个建出组件，每个零件建完立即按其接口 rubric（`benchmark/assembly/part_rubrics`）
打分；然后装配智能体拿到装配要求、五条挖掘出的装配策略和零件路径完成装配。智能体结束后，评测器自己保存装配体、
读取组件与配合，计算**装配结构 rubric**（刚体组、语义关节、活动度、接地、配合有效性、耦合），再独立地驱动机构
（33 个马达测例）或摆出规定位姿（17 个位姿测例）得到**运动分**。结果写入 `runs\asm_<tag>.json`，装配体和零件
写入 `runs\asm_<tag>\`。一个测例成功（`e2e`）要求其全部零件合格且运动检查通过。受 SolidWorks 崩溃影响的行会自动
重试一次，仍受影响则标记为 `infra_contaminated` 并排除在汇总之外，用 `--resume` 重跑即可。

其他条件：`--condition gold` 直接使用参考零件装配（需要 `benchmark/assembly/gold_parts`），单独考察装配规划；
`--condition e2e` 在任一零件不合格时停止该测例。`--cases gearbox,engine,...` 选择测例（`bench` / `bench2`
分别展开为 20 / 23 个扩展测例）。

三个 track 的每道题都同时提供中英文题面：`run_assembly_bench.py` 加 `--lang en`、`run_part_bench.py` 加
`--lang zh|en` 即可切换。默认值即论文协议；不同语言的结果不能直接比较，报告时请注明。装配题的英文题面维护在
`eval/assembly/prompts_en.yaml`，`python -m eval.assembly.prompts_en check` 会检查每段译文是否完整保留了所有数值和标识符。

### 4.6 汇总

```powershell
venv-occ\Scripts\python.exe -X utf8 -m eval.report --text runs\text_<tag> --three-view runs\tv_<tag> --assembly runs\asm_<tag>.json
```

输出论文主表中的指标：

| Track | pass@1 | Score | 辅助指标 | Tokens |
|---|---|---|---|---|
| Text-to-part | 合格率（全部条目通过） | rubric 均分 | Form：核心形体率 | 每题平均总 token |
| Three-view-to-part | 合格率 | rubric 均分 | Image：平均投影图像分 | 每题平均总 token |
| Assembly | `e2e` 均值 | 装配结构分均值 | Motion：运动分均值 | 每题零件 + 装配 token |
| Overall | 按 100 / 50 / 50 题数加权 | 按题数加权 | | 按题数加权 |

Token 包含输入、推理和输出。作为参考，论文中 Workflow-CAD + Qwen3.8-Flash-Next 的结果为：text-to-part
0.88 / 96.5 / 0.98 / 170.1k，三视图 0.84 / 96.4 / 97.6 / 136.7k，装配 0.50 / 91.1 / 68.3 / 2691.0k，
Overall 0.78 / 95.1 / 792.0k。每题只跑一次的结果包含采样随机性；如需估计方差，所有对比系统统一使用 `--repeats k`。

### 4.7 消融实验（论文 Table 4）

在零件 track 上可以逐个关闭 workflow 组件：`--no-canonical-uv-frames`、`--no-semantic-face-refs`、
`--no-profile-precheck`、`--no-post-check-rollback`，以及 `--no-view-tool`（原生视觉检查）。

### 4.8 装配评测器的阳性对照

放入完整数据集后，所有参考装配体都应得到 100 / 100：

```powershell
venv\Scripts\python.exe -X utf8 eval\assembly\rescore_assemblies.py --reference --out runs\reference_rescore.json
```

27 个测例使用独立搭建的参考装配体（`gold_parts/reference_<case>.SLDASM`）；第二批 23 个测例使用只用公开 v3 workflow
装出的 oracle 装配体（`gold_parts/<case>/oracle_assembly.SLDASM`，工具调用轨迹在 `oracle_trajectory.json`）。参考零件
可用 `eval\assembly\build_standard_parts.py all` 在 SolidWorks 中重建；扩展测例的规格和 rubric 由
`python -m eval.assembly.bench_cases write` / `bench_cases2 write` 生成。

---

## 5. 评测其他 CAD 系统

text 和三视图 track 的打分只读取提交 STEP 的几何，因此任何建模软件、CAD 内核或代码生成方法都可以在不安装
SolidWorks 的情况下评测：

```powershell
cd <repo>\workflow_cad
venv-occ\Scripts\python.exe -X utf8 -m geomcheck.bench --track text tasks --output tasks_text.jsonl
venv-occ\Scripts\python.exe -X utf8 -m geomcheck.bench --track three_view tasks --output tasks_three_view.jsonl
```

每行是 `{"case", "kind", "prompt"}`（三视图题另有 `"image"`，即图纸的绝对路径）。每题生成一个 STEP，命名为
`<case>_r1.step`（单位毫米，位置和朝向不限），放在同一目录下，再用 4.3 / 4.4 节的命令打分。装配 track 在
SolidWorks 中评测配合与运动，因此需要 SolidWorks 装配体。

---

## 6. 常见问题

- **服务连不上 SolidWorks**：先启动 SolidWorks，并保证它和服务的权限级别相同（都不是管理员）。
- **构建时报找不到引用 / 版本不匹配**：见 2.2 节，检查 SolidWorks 安装目录和 `.csproj` 中的 Interop 版本号。
- **无法新建零件**：检查 SolidWorks“工具 > 选项 > 默认模板”，默认零件模板文件必须存在。模板的单位制不影响结果
  （服务内部使用国际单位，STEP 自带单位）。
- **LLM 报错或超时**：检查 `OPENAI_BASE_URL` 和模型 id，模型必须支持 tool calls。若报与 `reasoning_effort` 有关的
  `400` 错误，加 `--no-reasoning-effort`。
- **`render_views` 失败**：智能体会调用 `workflow_cad\venv-occ\Scripts\python.exe`，请创建该环境或设置 `GEOMCHECK_PYTHON`。
- **长时间运行后 SolidWorks 变慢**：运行脚本在每题开始前检查 SolidWorks 私有内存，超过 12 GB 时重启 SolidWorks 和服务。
  看门狗从注册表查找 `SLDWORKS.exe`，找不到时请设置 `SOLIDWORKS_EXE`。
- **SolidWorks 导出的 STEP 被判为无效实体**：OCC 偶尔会把 SolidWorks 的退化曲面读成无效；零件运行脚本会在每个
  STEP 旁保存 SolidWorks 自己统计的实体数和体积（`.swmass.json`），评测器在实体、体积和包围盒检查中改用它。

---

## Benchmark 数据

本仓库的 `benchmark/` 包含题面、rubric、图纸、三视图参考 STEP 以及装配规格与 rubric。完整数据集另外包含：

- `text_to_part/references/<split>/<case>.step`：100 道 text 题的参考实体（由评测器的参考构造函数导出）；
- `assembly/gold_parts/`：50 个机构的参考零件（SLDPRT + STEP）、27 个参考装配体和 23 个 oracle 装配体（含别名与工具调用轨迹）。

完整数据集发布在 Hugging Face：**https://huggingface.co/datasets/fansunqi/Workflow-CAD-Bench**

下载到 `benchmark/`（已存在的文件内容相同，会被直接覆盖）：

```powershell
workflow_cad\venv\Scripts\python.exe -m pip install -U huggingface_hub
workflow_cad\venv\Scripts\hf.exe download fansunqi/Workflow-CAD-Bench --repo-type dataset --local-dir benchmark
```

也可以下载到其他位置，并把 `WORKFLOW_CAD_BENCH` 设为该目录（例如写在 `workflow_cad\.env` 中）。数据集页面说明了
文件结构、每个 track 的 `tasks.jsonl` 索引（可用 `datasets.load_dataset("fansunqi/Workflow-CAD-Bench", "text_to_part")`
等加载）以及如何只下载单个 track。

## 交流群

欢迎对智能体 CAD 建模感兴趣的朋友加入微信群聊（用微信扫描下方二维码）。微信群二维码 7 天后失效，如已过期，请在
[项目主页](https://workflowcad.github.io)获取最新的二维码。

<img src="assets/wechat_group.jpg" alt="微信群聊：Workflow-CAD 社区" width="260">

## 许可证

仅限非商业用途。

- 代码：[PolyForm Noncommercial License 1.0.0](LICENSE)（Required Notice: Copyright (c) 2026 The Workflow-CAD Authors，见 [NOTICE](NOTICE)）。
- Benchmark 数据（`benchmark/` 及 [Hugging Face 数据集](https://huggingface.co/datasets/fansunqi/Workflow-CAD-Bench)）：[CC BY-NC 4.0](benchmark/LICENSE)。

SOLIDWORKS 是商业软件，需另行获得授权；Xarial.XCad（MIT）在构建时从 NuGet 还原，不随本仓库分发。

## 引用

如果使用了 Workflow-CAD 或 Workflow-CAD-Bench，请引用：

```bibtex
@article{fan2026workflowcad,
  title={Mining and Simulating Engineer Workflows for Agentic CAD Modeling},
  author={Fan, Sunqi and Yin, Runqi and Chen, Lingshan and Liu, Zhiguang and Rao, Yongming and Xu, Qunce and Hu, Shi-Min},
  journal={arXiv preprint arXiv:2611.38444},
  year={2026}
}
```
