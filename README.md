# Codex Monitor Bar

[简体中文](README.zh-CN.md) · [Download](https://github.com/allenqlu2019/Codex-Monitor-Bar/releases/latest) · [Windows guide](docs/windows.md) · [Codex help plugin](docs/codex-plugin.md) · [Changelog](CHANGELOG.md)

[![Windows CI](https://github.com/allenqlu2019/Codex-Monitor-Bar/actions/workflows/windows.yml/badge.svg)](https://github.com/allenqlu2019/Codex-Monitor-Bar/actions/workflows/windows.yml) [![Latest release](https://img.shields.io/github/v/release/allenqlu2019/Codex-Monitor-Bar)](https://github.com/allenqlu2019/Codex-Monitor-Bar/releases/latest) [![MIT License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

See your Codex quota and conversation usage in the ChatGPT desktop composer on Windows. The inline bar shows 5-hour and weekly quota remaining, estimated token throughput, conversation token total, cache hit rate, and context usage.

| Light mode | Dark mode |
| :---: | :---: |
| ![Status bar and quota details in light mode using sample data](assets/composer-light.png) | ![Status bar and quota details in dark mode using sample data](assets/composer-dark.png) |

## Install and use

1. On the [Releases page](https://github.com/allenqlu2019/Codex-Monitor-Bar/releases/latest), download the ZIP ending in `-windows-x64.zip` under **Assets**. Extract the entire ZIP to a folder.
2. Run `Install.cmd`. The package includes Python and installs for the current Windows user. Administrator access is unnecessary.
3. Let active tasks finish, then quit ChatGPT completely, including the system tray process. Open **ChatGPT · Status Bar** from the Start menu and enter a Codex conversation. Use this shortcut for future launches. You can pin it to the taskbar.
4. Hover over the bar or focus it with **Tab** to see reset times, full token counts, and the estimated API cost in USD. Press **Esc** to dismiss the card. A dash marks unavailable data.

**Requirements** — Windows 11 x64, Windows PowerShell 5.1, and the Microsoft Store edition of ChatGPT with an active sign-in. Tested with package `OpenAI.Codex` version `26.1218.6710.0`. Browser and portable editions are outside the tested scope.

## What the numbers mean

| Metric | How to read it |
| --- | --- |
| 5h and Week | The account's remaining percentages for the 5-hour and weekly Codex windows. Hover for local reset times. |
| tok/s | An estimate for the current turn based on output token counts and recorded generation timing. |
| tok | The cumulative token count recorded for the current conversation. |
| Est. API cost (USD) | The conversation's estimated cost at Standard API text rates, shown in the hover panel. |
| Cache | The percentage of recorded conversation input tokens that came from cache. |
| Ctx | Latest request input tokens as a percentage of the recorded model context window. |

## Upgrade, uninstall, and troubleshoot

- **Upgrade.** Quit ChatGPT completely after active tasks finish and run the new package's `Install.cmd`.
- **Uninstall.** Run `Uninstall.cmd` from the extracted bundle or `%LOCALAPPDATA%\CodexMonitor\bar`. Unpin the shortcut if you pinned it. Chats and app settings are retained.
- **Bar missing.** Check that you started from **ChatGPT · Status Bar** after a full exit. Store updates may reopen ChatGPT through its original shortcut. Fully quit and open the status-bar shortcut again. The log is at `%LOCALAPPDATA%\CodexMonitor\launcher.log`.
- **Values missing.** A new conversation can lack session metrics. Quotas depend on the signed-in Codex account and may take a few seconds to appear.

## Local access and data

The shortcut enables Electron's debugging endpoint at `127.0.0.1:9222`. Other software on the same machine can use that endpoint to access the application. Use it on a trusted machine and keep the port local. To run without the endpoint, fully quit and open the original ChatGPT shortcut.

The monitor reads local Codex session logs and asks the bundled Codex CLI for your signed-in account's quota. It does not add telemetry. The Windows bundle contains unsigned scripts. Verify its SHA-256 against `SHA256SUMS.txt` in the same release before running it.

## Source and credits

The [development guide](docs/development.md) covers the directory structure, builds, and tests. The optional [Codex help plugin](docs/codex-plugin.md) provides installation and troubleshooting guidance. Its skill is distributed through the repository marketplace. The visual bar uses the Windows installer above.

This community edition is based on [Kevin Ke's Codex Monitor](https://github.com/KevinKE93/Codex-Monitor). See the [MIT license](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).
