# Development / 开发

```text
.agents/plugins/       Codex marketplace catalog
.github/workflows/    Windows build and tests
docs/                 Windows and Codex usage guides
plugins/              Codex help skill and manifest
scripts/              Windows install, launch and packaging
src/                  Python metrics, pricing.json and composer JavaScript
tests/                Unit, installer and browser tests
```

The repository is a Windows companion with a Python standard-library backend and an inline JavaScript renderer. Python 3.10+ is required to build. The Windows release includes the checksum-pinned CPython distribution.

## Run from source / 直接运行源码

For daily use from this checkout, run `start-composer-monitor.cmd` or point a shortcut to your local `pythonw.exe` with arguments `-B "<absolute checkout path>\scripts\launch_composer_monitor.pyw"`. Set the working directory to `scripts`. Keep the checkout in place. The launcher uses `src` directly. The installer copies those same files to its own managed directory for users of the standalone release.

日常调试和发布只维护 `Codex-Monitor-Bar\src`。使用本机 Python 直接启动时无需运行安装器。启动器先核验本地 ChatGPT 实例，再把核验过的进程号交给后台程序。直接手工调用 Python 且省略 `--owner-pid` 时，仅检查回环地址和目标页面，建议使用下列启动入口。

```powershell
.\start-composer-monitor.cmd
# Only attach to an already running monitored instance
.\scripts\start_composer_monitor.ps1 -AttachOnly
```

## Build and test / 构建与测试

```powershell
python -B scripts/build_windows.py
$env:MONITOR_TEST_ZIP = (Resolve-Path 'dist/*-windows-x64.zip').Path
python -B -m unittest discover -s tests -v
node --check src/composer_status.js
```

The browser regression test uses a synthetic composer with sample data. Run these commands with Node.js 20+ in the repository root. If Chromium is already installed, set `CHROME_PATH` to its executable and skip the browser installation.

```powershell
npm ci --ignore-scripts
npx --no-install playwright install chromium --only-shell
npm test
```

Run `npm run preview` to refresh both preview images. Browser dependencies are for development only. The Windows installer and the running bar do not need Node.js.

GitHub Actions builds the ZIPs, checks the JavaScript, runs the browser suite and tests the packaged installer on Windows. The workflow stores build artifacts for review. Public releases use the validated build outputs and `SHA256SUMS.txt`.

项目结构、构建和测试如上。离线构建时可通过 `--python-zip` 指定 CPython 嵌入包，构建脚本会核对 SHA-256。用户安装与排查见 [Windows 指南](windows.md)。
