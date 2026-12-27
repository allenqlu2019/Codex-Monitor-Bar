# Codex plugin / Codex 插件

The GitHub marketplace includes **Codex Monitor Bar Help**. It adds a skill for setup, understanding metrics, and diagnosing a missing bar. The Windows installer and its Start shortcut are what enable the visual bar in ChatGPT.

GitHub 市场提供 **Codex Monitor Bar Help**。这个 Skill 能协助安装、解释指标和排查底栏。输入框底栏由 Windows 安装包和对应快捷方式加载。

## Add the marketplace / 添加市场

In a current Codex CLI with plugin support, run these commands. 在支持插件的新版 Codex CLI 中运行以下命令。

```shell
codex plugin marketplace add allenqlu2019/Codex-Monitor-Bar --ref v1.1.0
codex plugin add codex-monitor-bar-help@codex-monitor-bar
```

In the ChatGPT desktop plugin browser, look for **Codex Monitor Bar** among local sources after adding the marketplace. Open a new Codex conversation and ask for help with the status bar, or invoke `$status-bar-help` where the client supports named skills.

添加市场后，也可以在 ChatGPT 桌面端的插件浏览器中查找本地来源 **Codex Monitor Bar**。在新的 Codex 对话中询问底栏问题，支持按名称调用 Skill 的客户端也可使用 `$status-bar-help`。

For the visual bar, follow the [English quick start](../README.md#install-and-use) or [中文安装指南](../README.zh-CN.md#安装和使用). The project is distributed on GitHub. The general OpenAI Plugins Directory has a separate submission and review process. [OpenAI packaging guide](https://developers.openai.com/plugins/build/plugins)
