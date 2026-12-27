# v1.0.0 · Codex Monitor Bar for Windows

## 简体中文

- 在 Codex 输入框底栏显示 5 小时与每周剩余额度、估算生成速度、当前对话累计 Token、缓存命中率和上下文占用。
- 悬停卡片显示重置时间及完整 Token 数，支持浅色、深色和窄窗口。
- Windows x64 离线包内置 Python，提供当前用户安装、升级和卸载。安装后使用开始菜单里的 **ChatGPT · Status Bar**。
- 下载 **windows-x64.zip**，完整解压后双击 **Install.cmd**。等任务结束并完全退出 ChatGPT，再用新入口打开。
- 调试端口绑定到 `127.0.0.1:9222`，同一台设备的其他进程可访问该端口。使用前请阅读 [中文指南](https://github.com/LitingYan-QLU/Codex-Monitor-Bar/blob/v1.0.0/README.zh-CN.md)。

## English

- Six inline metrics for the Codex composer, including remaining quotas, estimated throughput, conversation tokens, cache hit rate and context usage.
- Hover details show quota reset times and full token counts. The bar supports light and dark themes and adapts to narrow windows.
- The Windows x64 ZIP includes Python and supports per-user install, upgrade, and uninstall. Launch with **ChatGPT · Status Bar** from Start.
- Download **windows-x64.zip**, extract it, then run **Install.cmd**. Let active tasks finish and quit ChatGPT fully before opening the new shortcut.
- This release uses a local debugging endpoint on `127.0.0.1:9222`. Other programs on the same machine can access it. Read the [English guide](https://github.com/LitingYan-QLU/Codex-Monitor-Bar/blob/v1.0.0/README.md) before installing.

Use **SHA256SUMS.txt** to verify the ZIP files. The custom **source.zip** includes the build script and test suite.
