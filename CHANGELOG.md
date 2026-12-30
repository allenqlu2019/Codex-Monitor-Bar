# Changelog

## v1.3.0

### 简体中文

- 开发者可直接从仓库运行 `start-composer-monitor.cmd`。源码入口和 Windows 构建都使用 `src` 下的同一套文件。
- 模型费率、长上下文阈值和倍率移入 `src/pricing.json`。保存变更后自动重算当前对话。安装版可通过 `CODEX_MONITOR_PRICING` 指定完整的个人费率表。
- 通过快捷方式启动新实例时使用动态本机端口，重复启动会核对并复用现有端口。首次连接和断线重连时都会核验监听进程与实际连接对端。

### English

- Run `start-composer-monitor.cmd` directly from the checkout. Source launches and package builds use the same files in `src`.
- Moved model rates, the long-context threshold and multipliers to `src/pricing.json`. Edits reprice the active conversation. Set `CODEX_MONITOR_PRICING` to the absolute path of a full custom table.
- New shortcut launches use a dynamic loopback port. Repeated launches reuse the verified instance. The worker checks the listener and connected process on each connection and reconnect.

## v1.2.0

### 简体中文

- 悬停卡片新增模型、上下文液位刻度和已用量 / 窗口容量。窄窗口改用横条，保留完整统计和本地重置时间。缺少会话数据时说明原因。
- 修复隐藏输入框导致的会话误选、新建日志出现后仍等待、重复事件导致的速度丢失和费用重复累计。切换模型时避免将旧用量套用到新窗口。
- 修复客户端重载、快速重启和启动日志被占用时的恢复问题。增加 Windows 与 Chromium 回归测试。

### English

- Added the recorded model, a scaled context gauge, token capacity, and explanations for missing data. Small windows use a horizontal meter.
- Fixed incorrect selection of cached composers, delayed detection of new logs, speed loss and double-counted cost after replayed events. Model switches no longer pair old usage with a new window.
- Improved recovery on reload, quick restart, and launcher log contention. Added Windows and Chromium regression tests.

## v1.1.3

### 简体中文

- 在状态栏悬停详情的「累计 Token」下方新增「API 预估费用（USD）」。按日志记录的模型和 [OpenAI API 标准文本费率](https://developers.openai.com/api/docs/pricing)，分别计算未缓存输入、缓存输入和输出，支持对话中途切换模型和长上下文计价。
- 缺少定价或请求用量时标记为「部分」。估算不含缓存写入和工具调用等附加费用。订阅用量以 Codex 额度显示为准。

### English

- Added an estimated API cost in USD below the cumulative token count in the hover panel. The estimate uses [OpenAI Standard API text rates](https://developers.openai.com/api/docs/pricing) for uncached input, cached input, and output, accounting for model changes and long-context pricing.
- Estimates are marked partial when pricing or request usage is missing. The estimate excludes cache writes and separate tool fees. Codex subscription quotas are displayed separately.

## v1.1.2

### 简体中文

- 修复状态栏有剩余额度，但生成速度、累计 Token、缓存命中率和上下文占用全部显示为 `—` 的问题。现在从可见输入框识别当前对话，避免取到侧栏或后台保留的其他会话。
- 切换对话时清除上一条对话的统计，等当前对话的日志提供数据后再显示。默认约每 2 秒检查日志，并在日志追加时增量读取。

### English

- Fixed a status bar that could show account quotas while all four conversation metrics displayed `—`. The bar now identifies the conversation from the visible composer, even when the sidebar or a hidden composer points to another thread.
- Clear the previous conversation’s metrics on switch and display the new values after its log reports them. The monitor checks the log about every two seconds by default and reads appended entries incrementally.

## v1.1.1

- Windows 安装器改用 Unicode 快捷方式接口，修复在部分非中文 Windows 环境下安装到中文路径时的失败。
- The Windows installer now uses the Unicode Shell Link interface for paths outside the system code page.

## v1.1.0

- 源码、安装脚本、文档和测试分别归入 `src/`、`scripts/`、`docs/` 和 `tests/`。Windows CI 自动构建发布包并测试安装。
- 新增 Codex 市场清单和帮助 Skill，可在 Codex 中查看安装与排查指导。要显示输入框底栏，请继续使用 Windows 安装包。
- Organized the public source tree and added Windows CI for packaging and installer checks.
- Added a Codex marketplace catalog and a help skill. Install the Windows companion for the visual composer bar.

## v1.0.0 · Codex Monitor Bar for Windows

## 简体中文

- 在 Codex 输入框底栏显示 5 小时与每周剩余额度、估算生成速度、当前对话累计 Token、缓存命中率和上下文占用。
- 悬停卡片显示重置时间及完整 Token 数，支持浅色、深色和窄窗口。
- Windows x64 离线包内置 Python，提供当前用户安装、升级和卸载。安装后使用开始菜单里的 **ChatGPT · Status Bar**。
- 下载 **windows-x64.zip**，完整解压后双击 **Install.cmd**。等任务结束并完全退出 ChatGPT，再用新入口打开。
- 调试端口绑定到 `127.0.0.1:9222`，同一台设备的其他进程可访问该端口。使用前请阅读 [中文指南](https://github.com/allenqlu2019/Codex-Monitor-Bar/blob/v1.0.0/README.zh-CN.md)。

## English

- Six inline metrics for the Codex composer, including remaining quotas, estimated throughput, conversation tokens, cache hit rate and context usage.
- Hover details show quota reset times and full token counts. The bar supports light and dark themes and adapts to narrow windows.
- The Windows x64 ZIP includes Python and supports per-user install, upgrade, and uninstall. Launch with **ChatGPT · Status Bar** from Start.
- Download **windows-x64.zip**, extract it, then run **Install.cmd**. Let active tasks finish and quit ChatGPT fully before opening the new shortcut.
- This release uses a local debugging endpoint on `127.0.0.1:9222`. Other programs on the same machine can access it. Read the [English guide](https://github.com/allenqlu2019/Codex-Monitor-Bar/blob/v1.0.0/README.md) before installing.

Use **SHA256SUMS.txt** to verify the ZIP files. The custom **source.zip** includes the build script and test suite.
