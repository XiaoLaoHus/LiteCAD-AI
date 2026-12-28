# 第三方声明

## MitCad v0.97.0

LiteCAD-AI 基于 [MitCad](https://github.com/mitcad/Mitcad) 修改桌面界面，启动器通过 Qt 样式插件定制窗口、首页、聊天入口和关于页。命令行工具通过独立进程调用 `mitcad-cli`。准备脚本从 [上游发布页](https://github.com/mitcad/Mitcad/releases/tag/v0.97.0) 下载官方 Windows x64 便携包，并校验 SHA-256。

桌面插件使用 Qt Core、Qt Gui 与 Qt Widgets 的公开接口，动态链接便携包提供的 Qt 6 运行库。Qt 的许可与源码获取说明见 [Qt 开源许可](https://www.qt.io/licensing/open-source-lgpl-obligations) 和 [GNU LGPL v3](https://www.gnu.org/licenses/lgpl-3.0.html)。本项目未修改随包的 Qt 运行库。

- [对应版本的源码](https://github.com/mitcad/Mitcad/tree/88257ad2eb4f26f0d1deb677a14b2011c4541d45)
- [上游许可证](https://github.com/mitcad/Mitcad/blob/88257ad2eb4f26f0d1deb677a14b2011c4541d45/LICENSE)
- [上游第三方组件许可说明](https://github.com/mitcad/Mitcad/blob/88257ad2eb4f26f0d1deb677a14b2011c4541d45/README.md#license)

LiteCAD-AI 和 MitCad 分别采用 MIT 许可证，各自保留版权声明。以下为 MitCad 的许可原文。官方发行包中的 Qt、OCCT 等组件各自适用相应许可证，再分发该发行包时请保留并遵循随包的许可和声明。

```text
MIT License

Copyright (c) 2026 MitCad contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
