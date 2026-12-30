---
name: status-bar-help
description: Help users install the Codex Monitor Bar for Windows, understand its metrics, or troubleshoot a missing composer bar.
---

Use the project's [release page](https://github.com/allenqlu2019/Codex-Monitor-Bar/releases/latest) and the [English](https://github.com/allenqlu2019/Codex-Monitor-Bar/blob/main/README.md) or [Chinese](https://github.com/allenqlu2019/Codex-Monitor-Bar/blob/main/README.zh-CN.md) guide, matching the user's language.

- To install the bar on Windows 11 x64 with Microsoft Store ChatGPT, direct the user to the Windows x64 ZIP. Explain how to verify its checksum, extract it, and run `Install.cmd`. The installer creates **ChatGPT · Status Bar** in Start. The user can finish their active tasks, quit ChatGPT fully including its tray process, and open that shortcut.
- For a missing bar, first check which shortcut started the app and whether a tray process remained open. With the user's permission, inspect the last few lines of `%LOCALAPPDATA%\CodexMonitor\launcher.log` or the matching `composer-<port>.status` in the same directory. New launches use a dynamic loopback port. Summarize the diagnostic state without including local paths. Avoid reading conversation logs or credentials for troubleshooting.
- Explain that the quota percentages are remaining amounts. Throughput is an estimate from the current turn. Token total and cache hit rate cover the conversation, and context usage reflects the most recent logged request.
- The bar runs through a separate Windows installer and shortcut. This skill provides guidance only. It does not start, close, or change the host application. Explain that the shortcut uses a loopback debug port and other local processes may access it.
