# LiteCAD-AI

LiteCAD-AI 是一组使用 [MitCad](https://github.com/mitcad/Mitcad) 的 Python 命令行工具，用于将 SOLIDWORKS 零件（`.sldprt`）导入为 `.mitcad` 模型，尝试恢复可编辑特征，并验证参数修改后的几何结果。

工具在副本上操作，保留输入文件。当前仅支持部分特征和数值型毫米参数，无法写回原生 `.sldprt`。

## 快速开始

在 Windows x64 上使用 Python 3.10 或更新版本。脚本只依赖 Python 标准库和独立的 `mitcad-cli`，无需安装 Python 第三方包。

在项目根目录打开 PowerShell，运行以下命令下载并校验 MitCad v0.97.0 官方 Windows 便携包（约 606 MB）。下载和解压目录为 `local/runtime/`。如果已有对应版本的 `mitcad-cli.exe`，可直接将其完整路径赋给 `$cli`。

```powershell
$cli = python tools/prepare_mitcad.py
if ($LASTEXITCODE -ne 0) { throw 'MitCad 准备失败' }
& $cli --version
```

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

工具保留常规导入结果 `original.mitcad`。当配置表可能阻碍特征回放时，工具会尝试适配临时副本，并比对配置、特征状态、实体数量、体积、面积、质心和包围盒。通过检查才会采用恢复结果，否则保留常规导入结果。最终选择的模型为 `model.mitcad`。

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

本项目使用 **MitCad v0.97.0** 的命令行程序完成零件导入、特征重建、参数修改和几何检查。感谢 MitCad 贡献者。MitCad 作为独立外部程序运行，本仓库不包含其源码或二进制程序。MitCad 沿用上游 MIT 许可证，相关版权声明、许可原文和第三方依赖说明见 [第三方声明](THIRD_PARTY_NOTICES.md)。
