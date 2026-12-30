# Codex Monitor Bar · Windows x64

在微软商店版 ChatGPT 的 Codex 输入框里查看剩余额度、生成速度、当前对话累计 Token、缓存命中率和上下文占用。基于 Kevin Ke 的 Codex Monitor 改编的社区工具，与 OpenAI 及原项目维护者没有隶属关系。

[浅色预览](../assets/composer-light.png) · [深色预览](../assets/composer-dark.png) · [English quick start](#english-quick-start)

![悬停查看详情，示例数据](../assets/composer-light.png)

## 安装

适用于 Windows 11 x64、Windows PowerShell 5.1 和已登录的微软商店版 ChatGPT。已验证的应用包为 `OpenAI.Codex`，版本 `26.1218.6710.0`。便携版、浏览器和其他系统不在这个安装包的测试范围内。

1. 下载文件名以 **windows-x64.zip** 结尾的发布包，解压到普通文件夹。此包内含 Python，可离线安装。直接下载的源码不含运行时。
2. 双击 **Install.cmd**，等到提示安装完成。只为当前用户安装，不需要管理员权限。安装和卸载会出现短暂的命令窗口，日常使用没有独立面板。
3. 等手头任务结束后，完全退出 ChatGPT，包括系统托盘里的进程。打开开始菜单里的 **ChatGPT · Status Bar**，进入 Codex 对话。首次连接和读取额度可能需要数秒。
4. 右键把 **ChatGPT · Status Bar** 固定到任务栏。保留原版图标作为备用。原版入口、系统自动重开和应用更新后的自动重启可能跳过状态栏。

**使用前须知**　新启动 ChatGPT 时，启动器向 Windows 申请临时端口，让 [Electron 调试接口](https://www.electronjs.org/docs/latest/api/command-line-switches#--remote-debugging-portport) 监听 `127.0.0.1`。重复点击会复用已核验的实例，包括升级前已启动的 9222 端口。启动器检查可执行文件、监听地址和进程，后台进程在连接和重连时通过 [Windows TCP 表](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable) 核对监听者与实际连接对端的进程号。无法核验就停止发送数据并等待重试。

这些检查帮助工具条连到正确的窗口。同机其他程序仍可能访问该端口，请仅在可信电脑上使用，避免端口转发。要停用调试接口，完全退出 ChatGPT 后从原版入口启动。

本工具没有代码签名。仅运行来自可信来源并校验过的文件。安装和启动脚本在独立的 Windows PowerShell 进程中运行，使用进程级 `-ExecutionPolicy Bypass`，不写入系统执行策略。受管理设备上的组织策略可能阻止运行。

## 看懂数字

| 项目 | 计算方式 |
|---|---|
| 5h、周 | Codex 账号 300 分钟和 10,080 分钟窗口的剩余额度。已用百分比向上取整后从 100 扣除。剩余不超过 20% 时以橙色提醒。 |
| tok/s | 本轮累计输出增量除以消息和推理计时区间的并集。包含模型输出的推理或工具参数，工具执行耗时不单独计入。这是估算值，无法等同于瞬时流式速度。 |
| tok | 当前对话日志累计 Token，包含重复输入和缓存输入。悬停可看完整数字。它与计费金额、上下文长度的含义不同。 |
| API 预估费用（USD） | 悬停查看。按日志中每次可计价请求的模型和 [OpenAI API 标准文本费率](https://developers.openai.com/api/docs/pricing)，分别计算未缓存输入、缓存输入和输出。超过 272,000 输入 Token 的请求使用长上下文费率。缺少模型价格或请求明细时标记为「部分」，没有可计价记录时显示 `—`。 |
| 缓存 | 当前对话累计缓存输入 Token 占累计输入 Token 的比例。 |
| 上下文 | 最近请求的输入 Token 占记录的模型上下文窗口的比例。卡片内显示日志中的模型和已用量 / 窗口容量。液位表示已用比例，达到 85% 时以橙色提醒。窄屏使用横条。 |

悬停约 0.2 秒或用 Tab 聚焦可查看详情和本地时区的重置时间。窗口较矮时，聚焦后可用上下方向键或 Page Up / Page Down 滚动，按 Esc 收起。底栏较窄时优先保留额度、速度和上下文，再缩为两项额度或图标。单项数据缺失时显示 `—`。

额度来自账号，会话用量来自本地日志。即使有剩余额度，打开新对话后仍可能需要等待首次用量记录。卡片会提示当前正在等待对话、等待日志、等待用量还是读取失败。若长时间等待日志，请确认 `CODEX_HOME` 与桌面客户端使用的目录一致。切换对话会立即清空上个对话的数值，切换模型后会等待与新窗口匹配的用量。

美元金额是按本地表格计算的 API 文本用量估算，未计入缓存写入、工具调用等附加费用。订阅用量以 Codex 额度显示为准。

## 维护费率

源码运行时直接修改 `src\pricing.json`。Windows 安装版的默认表在 `%LOCALAPPDATA%\CodexMonitor\bar\scripts\pricing.json`。如需跨版本保留个人价格，请将整份表复制到安装目录外，将用户环境变量 `CODEX_MONITOR_PRICING` 设为该副本的绝对路径，然后重启工具条。指定的文件会替换整张默认表。安装器会保留本地改动，直接修改已安装的默认表会使升级暂停。

| 字段 | 用途 |
| --- | --- |
| `models` | 用日志中的完整模型名作为键。每个模型填写 `input`、`cached_input`、`output`，依次代表未缓存输入、缓存输入、输出单价。 |
| `currency`、`tokens_per_unit` | 币种使用 `USD`，默认单价对应 1,000,000 Token。 |
| `long_context.above_input_tokens` | 单次请求的输入 Token 严格超过此值才启用长上下文倍率。 |
| `long_context.multipliers` | 依次配置三类 Token 的倍率。 |

以 UTF-8 保存。底栏默认每两秒检查一次，表内规则变动后，当前对话中所有可计价请求都会按新表重新估算。表缺失或格式错误时，费用显示 `—`，其余指标继续更新。修复后会自动恢复。费率来源链接仅供人工核对，程序不会自动下载价格。

## 数据与排查

- 每 2 秒检查活动会话的本地日志。默认目录为 `%USERPROFILE%\.codex\sessions` 和 `archived_sessions`，也支持 `CODEX_HOME`。不会修改聊天记录。通过本机调试接口向输入框传递当前会话标识和统计值。
- 每分钟通过桌面版附带的 Codex CLI 查询一次已登录账号的限额。这一步可能访问官方账号服务。请求失败时最多沿用 5 分钟内仍有效的额度。工具没有额外的遥测或第三方统计服务。
- 没有底栏时，检查是否已从原图标启动或仍有托盘进程，再检查 `%LOCALAPPDATA%\CodexMonitor\launcher.log`。出现端口归属冲突时停止连接，不要强行结束未知进程。诊断记录保存在本机，对外分享前请检查并脱敏。
- 查看该目录内与本次启动对应的 `composer-<端口号>.status`。`attached` 表示已显示，`waiting` 表示等待输入框，`reconnecting` 表示等待重新连接，`stopped` 表示后台进程已退出。页面结构、调试参数或日志格式发生变化时可能需要更新插件。
- 软件会按已安装的商店包查找当前版本，不会修改应用安装目录，也不会自动替换其他快捷方式。

## 更新和卸载

等任务结束并完全退出 ChatGPT 后，解压新版并再次双击 **Install.cmd**。安装器会检查已安装文件，遇到本地修改会停止并提示，避免覆盖修改。请先备份自己的改动。卸载时双击发布包或 `%LOCALAPPDATA%\CodexMonitor\bar` 里的 **Uninstall.cmd**，再视需要取消固定快捷方式。个人修改的文件、额外文件、诊断日志与 ChatGPT 数据会保留。

## English quick start

The hover panel estimates the conversation's USD cost at [OpenAI Standard API text rates](https://developers.openai.com/api/docs/pricing) for supported GPT-6 models. It prices uncached input, cached input, and output separately. It marks incomplete pricing as partial and excludes cache writes and separate tool fees. Codex account quotas are shown separately.

Windows 11 x64 with Microsoft Store ChatGPT installed and signed in. Extract the **windows-x64.zip** bundle, run **Install.cmd** and let active tasks finish. Quit ChatGPT fully, including its tray process. Launch and pin **ChatGPT · Status Bar** from Start. Hover or focus with Tab for full counts and local reset times. Esc dismisses the panel. A dash means data is unavailable. Speed is a per-turn estimate.

The shortcut requests a dynamic port on **127.0.0.1** and checks the app path, listener, and connected process. Other local programs may access or control the app. Use a trusted machine and never forward this port. The monitor reads local session logs and uses the signed-in Codex CLI to request quotas. The unsigned scripts set PowerShell execution policy for their process only. The bundled runtime needs no separate Python installation. Quit the app before reinstalling or running **Uninstall.cmd**. Existing app data and unrelated files are preserved.

For custom rates, copy the complete `pricing.json` outside the installation and set `CODEX_MONITOR_PRICING` to its absolute path before starting the monitor. Saving changes reprices the active conversation. A missing or invalid table disables only the cost estimate.

## 从源码构建

源码包需要 Python 3.10 或更新版本。可用本机 Python 的 `pythonw.exe` 直接安装，也可运行下面的命令构建包含运行时的离线发布包。构建时从 python.org 下载指定的 CPython 3.14.11 嵌入包并校验 SHA-256。离线构建可传入 `--python-zip 文件路径`。输出位于 `dist`。

```powershell
python scripts/build_windows.py
python -B -m unittest discover -s tests -p 'test_*composer*.py'
python -B -m unittest discover -s tests -p 'test_bar_runtime.py'
python -B -m unittest discover -s tests -p 'test_context_token_inspector.py'
$env:MONITOR_TEST_ZIP = (Resolve-Path 'dist/*-windows-x64.zip').Path
python -B -m unittest discover -s tests -p 'test_windows_install.py'
```

浏览器测试仅开发时需要 Node.js 20+、Playwright 和 Chromium，运行方法见[开发说明](development.md)。测试页面和预览图使用虚构数据。

本项目保留上游 MIT 许可。第三方组件及 Python 运行时许可见 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) 和 [LICENSE](../LICENSE)。Codex 帮助插件的安装见 [Codex 指南](codex-plugin.md)。
