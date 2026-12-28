# LiteCAD-AI

LiteCAD-AI 是基于 [MitCad](https://github.com/mitcad/Mitcad) 修改的参数化 CAD 工具。V0.4 提供 Windows 原生桌面界面和 AI 对话侧栏。也可通过 JSON 命令创建参数化底板、导入 SOLIDWORKS 零件（`.sldprt`）、尝试恢复特征并修改尺寸。

命令行恢复工具在副本上操作，保留输入文件。当前仅支持部分特征和数值型毫米参数，无法写回原生 `.sldprt`。

## 快速开始

在 Windows x64 上使用 Python 3.10 或更新版本，无需安装 Python 第三方包。只使用命令行时可以跳过桌面插件构建。

在项目根目录打开 PowerShell，运行以下命令下载并校验 MitCad v0.97.0 官方 Windows 便携包（约 606 MB）。下载和解压目录为 `local/runtime/`。如果已有对应版本的 `mitcad-cli.exe`，可直接将其完整路径赋给 `$cli`。

```powershell
$cli = python tools/prepare_mitcad.py
if ($LASTEXITCODE -ne 0) { throw 'MitCad 准备失败' }
& $cli --version
```

### 启动 LiteCAD-AI 桌面版

首次从源码构建时，先运行上面的准备脚本，保留完整便携包目录。打开已配置 MSVC 2022 x64 和 Windows SDK 的开发者终端，进入项目根目录，将 Qt 路径换成本机 Qt 6.10.0 MSVC 2022 x64 开发包的路径。

```powershell
python tools/desktop.py --build --qt-root "C:\Qt\6.10.0\msvc2022_64"
python tools/desktop.py --version
python tools/desktop.py
```

构建一次后，双击 [LiteCAD-AI.cmd](LiteCAD-AI.cmd) 即可启动，也可将一个模型拖到该文件上。按 `Ctrl+O` 打开模型，按 `Ctrl+Shift+L` 显示或隐藏 AI 对话侧栏。使用对话建模前，请在侧栏连接并登录受支持的助手。只有在确认可向所选服务提供相关设计内容后才发送消息。

桌面版通过 Qt 样式插件加载本项目的界面。窗口和“帮助 → 关于 LiteCAD-AI”使用 [VERSION](VERSION) 中的版本号。插件和独立偏好设置位于 `local/desktop/`，运行时仍使用原有 `.mitcad` 格式。直接运行上游 `mitcad.exe` 会启动原版界面。桌面版直接打开 SLDPRT 时使用上游导入器。如需 LiteCAD-AI 的额外恢复检查，请先运行下方的 `recover`，再打开输出的 `model.mitcad`。

### 用 JSON 创建四孔底板并改厚

下面的 PowerShell 示例无需输入零件。它创建一块 100 × 60 × 10 mm 的底板，四角半径为 5 mm，带四个直径 8 mm 的通孔。随后查询尺寸，把这块板的厚度参数 `d3` 改为 12 mm，并保存两个版本。每次运行请给 `--out` 指定一个新目录。

```powershell
@'
{
  "version": "0.3",
  "steps": [
    {
      "id": "plate1", "op": "plate",
      "width": 100, "height": 60, "thickness": 10, "fillet": 5,
      "holes": {"diameter": 8, "centers": [[10,10],[90,10],[10,50],[90,50]]}
    },
    {"id": "dims", "op": "inspect", "model": "@plate1"},
    {"id": "rev", "op": "edit", "model": "@plate1", "set": {"d3": 12}}
  ]
}
'@ | python tools/litecad.py --cli "$cli" --out local/board
if ($LASTEXITCODE -ne 0) { throw '底板任务失败，请查看输出中的 error 和 summary' }
$result = Get-Content local/board/result.json -Raw -Encoding utf8 | ConvertFrom-Json
$result.steps[1].summary.known_numeric_mm_parameters
$result.steps[2].model
```

初始模型在 `local/board/plate1/model.mitcad`，改厚后在 `local/board/rev/edited.mitcad`。底板以左下角为 XY 原点，沿 +Z 拉伸，孔中心用毫米坐标 `[x,y]` 表示。`fillet` 和 `holes` 均可省略。圆角半径须小于短边的一半，各孔须等径，孔之间及孔与外轮廓之间都须留有间隙。

### 用 JSON 导入并查看参数

将 `$part` 换成自己的零件路径。含中文路径的请求建议保存为 UTF-8 文件，再用 `--request` 读取。

```powershell
$part = 'D:\Parts\plate.sldprt'
New-Item -ItemType Directory -Force local | Out-Null
@{
  version = '0.3'
  steps = @(
    @{ id = 'part'; op = 'recover'; input = $part }
    @{ id = 'dims'; op = 'inspect'; model = '@part' }
  )
} | ConvertTo-Json -Depth 5 | Set-Content local/request.json -Encoding utf8
python tools/litecad.py --cli "$cli" --request local/request.json --out local/part
```

查看 `local/part/result.json`。第一步的 `summary.after` 说明恢复情况，第二步的 `summary.known_numeric_mm_parameters` 列出可识别的数值型毫米参数。不同模型的参数名和作用各异，改参前请核对尺寸含义。

| 操作 | 输入 | 成功输出 |
| --- | --- | --- |
| `plate` | 宽、高、厚，可选圆角和孔 | `model.mitcad` |
| `recover` | `input` 指定 SLDPRT 文件 | `model.mitcad`，可能只有实体 |
| `inspect` | `model` 指定模型 | 参数清单，无新模型 |
| `edit` | `model`、非空的 `set` 参数表，可选 `keep_through: true` | `edited.mitcad` |

请求中的 `version` 必须是字符串 `"0.3"`。`steps` 按顺序执行，每步用唯一的 `id` 作为子目录名。`model` 可填已有模型路径或 `@步骤名`，只能引用前面生成模型的步骤。相对路径以启动命令的工作目录为准。

退出码 `0` 表示全部成功。`1` 表示步骤执行或结果写入失败，保留已完成步骤，后续步骤停止。`2` 表示输入格式或输出目录检查失败。请以标准输出中的 JSON 为准，只有 `ok=true` 且 `model` 非空的步骤才提供可用模型。失败步骤的文件仅供诊断。

## 单步命令

### 导入零件

将输入路径换成自己的零件路径。每次运行都要为 `--out` 指定一个尚不存在的目录。

```powershell
$part = 'D:\Parts\plate.sldprt'
python tools/recover_v02.py --cli "$cli" --input "$part" --out local/import
Get-Content local/import/summary.json -Encoding utf8
```

查看 `summary.json` 的 `after` 和 `reason` 字段。

| after | 含义 |
| --- | --- |
| `parametric` | 检测到已重建的实体特征，可继续查看可编辑参数 |
| `solid_only` | 获得实体，未确认有可用的建模特征 |
| `no_solid` | 导入检查通过，但没有实体 |
| `failed` | 导入或检查失败，请查看原因 |

工具保留常规导入结果 `original.mitcad`。若只得到实体，工具会按条件在临时副本上依次尝试配置表适配和旧版拉伸、切除记录适配。恢复时比对配置、特征状态、实体数量、体积、面积、质心和包围盒。旧版拉伸路径还要求单实体、面数和边数一致，并检查重开后的几何有效性。无法确认时保留常规导入结果。最终模型为 `model.mitcad`。

`summary.json` 中的 `strategy` 表示采用的路径，`attempts` 记录尝试及拒绝原因。检测到特征后仍需验证具体改参，完整特征树和配置关系可能缺失。

### 查看并修改参数

```powershell
$model = 'local/import/model.mitcad'
python tools/edit_v02.py --cli "$cli" --model "$model" --out local/parameters
```

在输出的 `known_numeric_mm_parameters` 中确认参数名和数值。以下示例假设 `d1` 是平板厚度、目标厚度为 22 mm，且孔深需要随板厚联动。

```powershell
python tools/edit_v02.py --cli "$cli" --model "$model" --set d1=22 --keep-through --out local/edited
```

`--set` 可重复指定。普通改参可省略 `--keep-through`。自动联动仅适用于能识别的单基体拉伸和端面直孔，按原孔深与板厚的关系判断，无法覆盖复杂模型的设计意图。

只有退出码为 0 且输出目录中的 `summary.json` 显示 `mode=edit`、`success=true` 时，才可使用 `edited.mitcad`。工具会检查单一实体、特征重建状态、体积变化、重开后的参数一致性和几何有效性。失败时可能保留诊断文件。

## 许可证与致谢

Copyright © 2026 XiaoLaoHus

LiteCAD-AI 自有源码和文档采用 [MIT 许可证](LICENSE)。你可以使用、修改、分发或商用本项目。分发副本或实质性部分时，请保留版权声明和许可声明。本项目按原样提供，不作任何担保。

本项目基于 **MitCad v0.97.0** 的桌面程序定制界面，并使用其命令行程序完成零件导入、特征重建、参数修改和几何检查。感谢 MitCad 贡献者。上游程序单独下载，沿用上游 MIT 许可证，相关版权声明、许可原文和第三方依赖说明见 [第三方声明](THIRD_PARTY_NOTICES.md)。
