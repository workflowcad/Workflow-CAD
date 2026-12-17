# Workflow-CAD SolidWorks Add-in (AI Modeling Assistant) — User Guide

> Release: **`addin-v1.0.0`** · Download: [GitHub Releases](https://github.com/workflowcad/Workflow-CAD/releases/tag/addin-v1.0.0) · [中文用户手册](用户手册.md) · License: Non-commercial use only ([PolyForm Noncommercial License 1.0.0](../LICENSE))

## 1. What it does

Describe a part or a mechanism in the task pane on the right side of SolidWorks, in English or Chinese. An AI model plans the
features and builds them in SolidWorks step by step; afterwards you can keep changing it one sentence at a time.

| You can… | Example |
| --- | --- |
| Describe a part | "120×80×6 mounting plate, four M6 clearance holes in the corners, a 40×20 window in the middle" |
| Name a standard part | "DN50 PN16 slip-on plate flange", "pillow block for a 6207 bearing" |
| Ask for a moving assembly | "slider-crank mechanism with a 50 mm stroke", "a working 3:1 gear reducer", "a hand-cranked screw lift" |
| Sketch in SolidWorks | draw an outline, then say "extrude this sketch 8 mm, outside 120×80" |
| Attach a DXF, a hand sketch photo or a drawing | drop it into the panel and say "extrude 10 per the drawing" |
| Modify | "make the plate 12 thick", "8 holes instead of 4", "go back to two versions ago" |

## 2. Install

**Requirements:** Windows 10/11 x64, SolidWorks 2025 (Chinese UI fully verified; other versions pending), Microsoft Edge WebView2 runtime (built into Windows 11; installed automatically by Setup if missing), and an OpenAI-compatible LLM API that supports **function calling** (image input is optional but recommended).

### Option A: One-click installer (recommended)

1. Download **`SwAiAssistant-Setup-1.0.0.exe`** from [GitHub Releases](https://github.com/workflowcad/Workflow-CAD/releases/tag/addin-v1.0.0).
   - *Unsigned binary notice*: If Windows SmartScreen warns *"Windows protected your PC"*, verify the SHA-256 checksum on the release page and click **More info → Run anyway**.
2. Double-click the installer, approve the UAC administrator prompt, and follow the wizard. Administrator privileges are required so 64-bit SolidWorks can discover the add-in under `HKLM64\SOFTWARE\SolidWorks\Addins` (installs to `C:\Program Files\SwAiAssistant` by default; runtime data is stored in `%LOCALAPPDATA%\SwAiAssistant`).
3. Restart SolidWorks; **AI Modeling Assistant (AI 建模助手)** appears in the right Task Pane.
4. On the first screen, click **Connect your AI model**: pick a preset (OpenAI, DeepSeek, Qwen/DashScope, Kimi, Zhipu, Hunyuan, SiliconFlow, Gemini, Claude, Volcano Ark, OpenRouter, local vLLM / Ollama) or enter your own Base URL, paste the API key and model name, and click **Test & save**.
   - The key is encrypted for your Windows account via DPAPI, stays on your computer, and is sent only to your configured Base URL. You can change it later under Settings ⚙️ → *My model*.

**Uninstall:** Windows **Settings → Apps** → search *SolidWorks AI 建模助手* (prompts whether to delete `%LOCALAPPDATA%\SwAiAssistant`, kept by default).

### Option B: Portable ZIP / Enterprise batch deployment

1. Download **`SwAiAssistant-1.0.0.zip`** from [GitHub Releases](https://github.com/workflowcad/Workflow-CAD/releases/tag/addin-v1.0.0) and extract it to a permanent folder (e.g. `D:\Tools\SwAiAssistant`; do not move it afterwards).
2. Right-click `install.ps1` → *Run with PowerShell* (prompts for administrator rights to register the 64-bit SolidWorks add-in in `HKLM64`).
3. Restart SolidWorks and configure your model on the welcome screen.
4. Uninstall with `uninstall.ps1` (add `-RemoveData` to also delete `%LOCALAPPDATA%\SwAiAssistant`).

Silent Setup commands:
- Install: `SwAiAssistant-Setup-1.0.0.exe /VERYSILENT`
- Uninstall (keep user data): `unins000.exe /VERYSILENT`
- Uninstall (delete user data): `unins000.exe /VERYSILENT /DELETEDATA`

**Which model?** Any OpenAI-compatible endpoint with tool/function calling and a context window of **≥ 64k tokens** (32k is enough for simple parts only). Image input enables visual self-check and sketch-photo recognition; text-only models automatically disable vision tools. See the [Workflow-CAD benchmark results](https://workflowcad.github.io/#results) for model comparisons.

## 3. Using it

**Parts.** Type a request and press Enter. Sizes you leave out are chosen from engineering practice and standards (GB clearance
holes, counterbores, bearings, keyways, pipe flanges) and listed under *Assumptions made* — just say what to change.

**What the model looks like.** Features are named by purpose (base plate, mounting holes Ø9×4, R2 fillet,
gear z36 m2), every sketch is fully defined from the part origin, and the main sizes are global variables in
*Tools → Equations* with the sketch dimensions linked to them — change L from 120 to 160, rebuild, and the plate grows about
its centre while the holes stay 12 from the edge. Bosses and holes on an existing face are sketched on that face; helper planes
are named by position and hidden. Gears are standard 20° involutes.

**Part or assembly?** For a new request the assistant first decides whether you want a single part or a moving assembly. When
both make sense ("make a bench vise", "a small fan") it asks you to choose.

**Assemblies.** You get a **plan card**: mechanism type, part list, how it moves, the values it chose, and an estimate of the
time. Reply in the chat to change it ("crank 30", "ratio 5"), or click **Build the assembly**. Parametric mechanisms (four-bar,
slider-crank, one- and two-stage gear reducers, ring-gear turntable, lead-screw stage, bench vise, hinge) build in about 2 minutes;
the ready-made mechanisms (wiper linkage, pump jack, planetary reducer, parallel gripper, sewing machine…) take 6–9 minutes.
When it's done, press **▶ Animate** to watch it move. After a parametric mechanism is built, saying "stroke 60" or "ratio 6"
offers a rebuilt plan; detail edits ("add four mounting holes to the frame") are made on the existing assembly.
Parts are simplified (plates, links, pins, gears) — the assemblies show how the mechanism works, not a finished product.

**Undo and versions.** Every change to a part or an assembly is backed up first: **↩ Undo this change** or **🕘 Earlier
versions** under the result.

**Saving.** New parts are saved automatically to `%LOCALAPPDATA%\SwAiAssistant\models` (Settings → *My models folder*).
Files the assistant created are saved in place after each change; changes to **your own files are not saved automatically** —
press Ctrl+S in SolidWorks when you're happy.

**If SolidWorks gets stuck** (a dialog such as "system memory is low" is waiting, or it stops responding) a banner at the top of
the panel tells you what is waiting and offers **Close this dialog** (same as clicking No / Cancel). Above 10 GB of SolidWorks memory it suggests saving and restarting SolidWorks.

**Feedback.** Under every result: 👍 / 👎. After 👎 you can say what went wrong and **export a diagnostics package** (the
conversation, the log tail and the model files, with API keys masked) and share it via [GitHub Issues](https://github.com/workflowcad/Workflow-CAD/issues).

## 4. Data and privacy

- The assistant never closes documents you opened; it only closes documents it created or opened itself.
- Sent to the model: your request text, the feature tree and dimensions, check screenshots of the model, and pictures you attach.
  Part files are never uploaded.
- Conversation history, auto-saved parts, backups, logs, diagnostics packages and the encrypted key live in
  `%LOCALAPPDATA%\SwAiAssistant`. The program folder is never written to.
- The local API between the panel, the backend and SolidWorks requires a random token generated at each start.

## 5. Known limits

- Fully tested on SolidWorks 2025 (Chinese UI) only; English UI and other SolidWorks versions are pending verification.
- Assemblies cover the listed mechanism types with simplified parts; complete products (a full desk lamp or fan housing) are not
  generated as assemblies.
- Sketches on inclined planes, DWG files (convert to DXF first), sheet-metal flat patterns, weldments and drawing generation are not supported yet.
- The packaged build does not bundle `pythonocc`, so the three-view reference projection comparison tool is disabled in the installed add-in.
