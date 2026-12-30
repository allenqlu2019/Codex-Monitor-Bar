# Codex Monitor Bar

[English](README.md) · [下载发布包](https://github.com/allenqlu2019/Codex-Monitor-Bar/releases/latest) · [Windows 指南](docs/windows.md) · [Codex 帮助插件](docs/codex-plugin.md) · [更新日志](CHANGELOG.md)

[![Windows CI](https://github.com/allenqlu2019/Codex-Monitor-Bar/actions/workflows/windows.yml/badge.svg)](https://github.com/allenqlu2019/Codex-Monitor-Bar/actions/workflows/windows.yml) [![最新版本](https://img.shields.io/github/v/release/allenqlu2019/Codex-Monitor-Bar)](https://github.com/allenqlu2019/Codex-Monitor-Bar/releases/latest) [![MIT 许可](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

在 Windows 版 ChatGPT 的 Codex 输入框底栏查看六项指标，包括 5 小时与每周剩余额度、估算生成速度、当前对话累计 Token、缓存命中率和上下文占用。

| 浅色模式 | 深色模式 |
| :---: | :---: |
| ![浅色模式下的底栏与悬停详情，图中为示例数据](assets/composer-light.png) | ![深色模式下的底栏与悬停详情，图中为示例数据](assets/composer-dark.png) |

## 安装和使用

1. 打开 [Releases](https://github.com/allenqlu2019/Codex-Monitor-Bar/releases/latest)，从 **Assets** 下载以 `-windows-x64.zip` 结尾的文件，完整解压到一个文件夹。
2. 双击 `Install.cmd`。安装包内置 Python，只为当前 Windows 用户安装，无需管理员权限。
3. 等当前任务结束，完全退出 ChatGPT，包括系统托盘里的进程。从开始菜单打开 **ChatGPT · Status Bar**，进入 Codex 对话。以后用这个入口启动，也可以将它固定到任务栏。
4. 悬停或按 **Tab** 聚焦，可查看模型、上下文用量与容量、完整 Token 数、API 预估费用和本地重置时间。按 **Esc** 关闭。窗口较矮时，聚焦后可用方向键或 **Page Up / Page Down** 滚动。

**适用环境**为 Windows 11 x64、Windows PowerShell 5.1 和已登录的微软商店版 ChatGPT。已验证应用包 `OpenAI.Codex` 的 `26.1218.6710.0` 版本。浏览器版和便携版尚未纳入测试。

## 指标说明

| 指标 | 含义 |
| --- | --- |
| 5h、周 | Codex 账号在对应窗口中的剩余额度百分比。悬停可查看本地时区的重置时间。 |
| tok/s | 根据输出 Token 数和日志时间估算的本轮生成速度。 |
| tok | 当前对话日志记录的累计 Token。 |
| API 预估费用（USD） | 悬停详情中显示，按 API 标准文本费率估算当前对话的费用。 |
| 缓存 | 当前对话累计缓存输入 Token 占累计输入 Token 的比例。 |
| 上下文 | 最近一次请求的输入 Token 占日志所记窗口容量的比例。液位表示已用比例，达到 85% 时变为橙色。窄窗口改用横条。 |

## 升级、卸载和排查

- **升级**。等任务结束，完全退出 ChatGPT，再运行新版里的 `Install.cmd`。
- **卸载**。双击解压目录或 `%LOCALAPPDATA%\CodexMonitor\bar` 中的 `Uninstall.cmd`。如果固定过快捷方式，可以一并取消固定。聊天和应用设置会保留。
- **底栏没出现**。完全退出 ChatGPT 后，用 **ChatGPT · Status Bar** 重开。商店更新可能从原版入口自动启动，可按上述方式重开。诊断日志位于 `%LOCALAPPDATA%\CodexMonitor\launcher.log`。
- **部分数据没出现**。悬停可区分未识别对话、等待日志、等待首次用量和读取失败。无法取得的单项显示 `—`。账号额度单独刷新，初次查询可能需要几秒钟。

## 本机调试与数据

这个入口在每次新启动 ChatGPT 时选择一个可用的本机端口，监听地址为 `127.0.0.1`。再次点击会复用当前实例。启动器核对应用路径和监听进程，工具条在连接和重连时检查实际对端。动态端口无法隔离同机其他软件，请仅在可信电脑上使用，避免端口转发。需要停用时，完全退出后用原版快捷方式打开。

工具读取本机 Codex 会话日志，通过桌面版自带的 Codex CLI 查询已登录账号的额度，无额外遥测。Windows 安装包中的脚本未签名，可用同一 Release 的 `SHA256SUMS.txt` 验证 ZIP 的完整性。

## 源码和署名

日常运行和构建使用同一份 `src`。已有本机 Python 的开发者可直接运行 `start-composer-monitor.cmd`。编辑 [pricing.json](src/pricing.json) 可维护模型费率，保存后会自动重算当前对话的费用。详见[费率设置](docs/windows.md#维护费率)和[开发文档](docs/development.md)。可选的 [Codex 帮助插件](docs/codex-plugin.md) 提供安装和排查指导。

此社区版基于 [Kevin Ke 的 Codex Monitor](https://github.com/KevinKE93/Codex-Monitor)。详见 [MIT 许可](LICENSE) 和[第三方许可说明](THIRD_PARTY_NOTICES.md)。
