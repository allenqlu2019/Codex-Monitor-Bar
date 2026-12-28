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

**使用前须知**　状态栏使用 Electron 的本地调试端口 `127.0.0.1:9222`。同一台电脑上的其他进程可能通过这个端口查看或操作应用。请只在可信、个人使用的环境启用，不要将端口转发到网络。退出应用后端口随应用关闭。需要停用时完全退出应用，再从原版入口启动。

本工具没有代码签名。仅运行来自可信来源并校验过的文件。安装和启动脚本在独立的 Windows PowerShell 进程中运行，使用进程级 `-ExecutionPolicy Bypass`，不写入系统执行策略。受管理设备上的组织策略可能阻止运行。

## 看懂数字

| 项目 | 计算方式 |
|---|---|
| 5h、周 | Codex 账号 300 分钟和 10,080 分钟窗口的剩余额度。已用百分比向上取整后从 100 扣除。剩余不超过 20% 时以橙色提醒。 |
| tok/s | 本轮累计输出增量除以消息和推理计时区间的并集。包含模型输出的推理或工具参数，工具执行耗时不单独计入。这是估算值，无法等同于瞬时流式速度。 |
| tok | 当前对话日志累计 Token，包含重复输入和缓存输入。悬停可看完整数字。它与计费金额、上下文长度的含义不同。 |
| API 预估费用（USD） | 悬停查看。按日志中每次可计价请求的模型和 [OpenAI API 标准文本费率](https://developers.openai.com/api/docs/pricing)，分别计算未缓存输入、缓存输入和输出。超过 272,000 输入 Token 的请求使用长上下文费率。缺少模型价格或请求明细时标记为「部分」，没有可计价记录时显示 `—`。 |
| 缓存 | 当前对话累计缓存输入 Token 占累计输入 Token 的比例。 |
| 上下文 | 最近请求的输入 Token 占记录的模型上下文窗口的比例。 |

悬停约 0.2 秒或用 Tab 聚焦可查看详情和本地时区的重置时间。按 Esc 收起。空间不足时会逐步缩短标签、保留额度或缩为图标，完整数据仍在提示卡片内。缺少数据时显示 `—`。新会话、未完成首轮输出或不提供额度的账号都可能暂时缺少部分数值。

美元金额是 API 文本用量估算，适用于内置费率覆盖的 GPT-6 模型。估算采用标准速度，未计入缓存写入、工具调用等附加费用。订阅用量以 Codex 额度显示为准。

## 数据与排查

- 每 2 秒检查活动会话的本地日志。默认目录为 `%USERPROFILE%\.codex\sessions` 和 `archived_sessions`，也支持 `CODEX_HOME`。不会修改聊天记录。通过本机调试接口向输入框传递当前会话标识和统计值。
- 每分钟通过桌面版附带的 Codex CLI 查询一次已登录账号的限额。这一步可能访问官方账号服务。请求失败时最多沿用 5 分钟内仍有效的额度。工具没有额外的遥测或第三方统计服务。
- 没有底栏时，检查是否已从原图标启动或仍有托盘进程，再检查 `%LOCALAPPDATA%\CodexMonitor\launcher.log`。出现端口归属冲突时停止连接，不要强行结束未知进程。诊断记录保存在本机，对外分享前请检查并脱敏。
- 同目录的 `composer-9222.status` 记录进程号和显示状态。`attached` 表示已显示，`waiting` 表示等待输入框，`stopped` 表示后台进程已退出。页面结构、调试参数或日志格式发生变化时可能需要更新插件。
- 软件会按已安装的商店包查找当前版本，不会修改应用安装目录，也不会自动替换其他快捷方式。

## 更新和卸载

等任务结束并完全退出 ChatGPT 后，解压新版并再次双击 **Install.cmd**。安装器会检查已安装文件，遇到本地修改会停止并提示，避免覆盖修改。请先备份自己的改动。卸载时双击发布包或 `%LOCALAPPDATA%\CodexMonitor\bar` 里的 **Uninstall.cmd**，再视需要取消固定快捷方式。个人修改的文件、额外文件、诊断日志与 ChatGPT 数据会保留。

## English quick start

The hover panel estimates the conversation's USD cost at [OpenAI Standard API text rates](https://developers.openai.com/api/docs/pricing) for supported GPT-6 models. It prices uncached input, cached input, and output separately. It marks incomplete pricing as partial and excludes cache writes and separate tool fees. Codex account quotas are shown separately.

Windows 11 x64 with Microsoft Store ChatGPT installed and signed in. Extract the **windows-x64.zip** bundle, run **Install.cmd** and let active tasks finish. Quit ChatGPT fully, including its tray process. Launch and pin **ChatGPT · Status Bar** from Start. Hover or focus with Tab for full counts and local reset times. Esc dismisses the panel. A dash means data is unavailable. Speed is a per-turn estimate.

This independent community tool enables local debugging on **127.0.0.1:9222**. Other local programs may access or control the app. Use a trusted machine and never forward this port. The monitor reads local session logs and uses the signed-in Codex CLI to request quotas. The unsigned scripts set PowerShell execution policy for their process only. The bundled runtime needs no separate Python installation. Quit the app before reinstalling or running **Uninstall.cmd**. Existing app data and unrelated files are preserved.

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

浏览器测试仅开发时需要 Node.js、Playwright 和 Chromium。在已安装 Playwright 的环境运行 `node tests/composer_ui.cjs`。如使用现有 Chrome，可用 `CHROME_PATH` 指向可执行文件。测试页面使用虚构数据。

本项目保留上游 MIT 许可。第三方组件及 Python 运行时许可见 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) 和 [LICENSE](../LICENSE)。Codex 帮助插件的安装见 [Codex 指南](codex-plugin.md)。
