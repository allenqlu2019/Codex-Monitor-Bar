# Development / 开发

```text
.agents/plugins/       Codex marketplace catalog
.github/workflows/    Windows build and tests
docs/                 Windows and Codex usage guides
plugins/              Codex help skill and manifest
scripts/              Windows install, launch and packaging
src/                  Python metrics and composer JavaScript
tests/                Unit, installer and browser tests
```

The repository is a Windows companion with a Python standard-library backend and an inline JavaScript renderer. Python 3.10+ is required to build. The Windows release includes the checksum-pinned CPython distribution.

```powershell
python -B scripts/build_windows.py
$env:MONITOR_TEST_ZIP = (Resolve-Path 'dist/*-windows-x64.zip').Path
python -B -m unittest discover -s tests -v
node --check src/composer_status.js
```

The browser regression test uses Playwright and a synthetic composer. With Playwright and Chromium available, run `node tests/composer_ui.cjs`. Set `CHROME_PATH` to an installed Chromium browser if needed.

GitHub Actions builds the ZIPs, checks the JavaScript, and runs the Python suite against the packaged installer on Windows. The workflow stores build artifacts for review. Public releases use the validated build outputs and `SHA256SUMS.txt`.

项目结构、构建和测试如上。离线构建时可通过 `--python-zip` 指定 CPython 嵌入包，构建脚本会核对 SHA-256。用户安装与排查见 [Windows 指南](windows.md)。
