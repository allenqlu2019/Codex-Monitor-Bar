"""Build a Windows ZIP and a stand-alone source archive from a fixed allowlist."""
from __future__ import annotations

import argparse
import hashlib
import io
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "Codex-Monitor-Bar-1.3.0"
PYTHON = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
DIGEST = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
COMMON = (
    "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "README.zh-CN.md", "docs/windows.md",
    "docs/codex-plugin.md", "docs/development.md",
    "CHANGELOG.md", "Install.cmd", "Uninstall.cmd",
    "src/composer_metrics.py", "src/pricing.json", "src/composer_status.js", "src/context_token_injector.py",
    "src/context_token_inspector.py", "scripts/launch_composer_monitor.pyw",
    "scripts/install_windows.ps1", "scripts/composer_shortcut_icon.ps1", "scripts/shell_link.cs",
    "scripts/start_composer_monitor.ps1",
    "assets/composer-light.png", "assets/composer-dark.png",
)
SOURCE = (
    "package.json", "package-lock.json", "start-composer-monitor.cmd",
    "scripts/build_windows.py", "tests/composer_ui.cjs", "tests/test_bar_runtime.py",
    "tests/test_composer_metrics.py", "tests/test_context_token_inspector.py",
    "tests/test_windows_composer_launcher.py", "tests/test_windows_install.py", ".gitignore",
    ".gitattributes", ".github/workflows/windows.yml", ".agents/plugins/marketplace.json",
    "plugins/codex-monitor-bar/plugin.json", "plugins/codex-monitor-bar/LICENSE",
    "plugins/codex-monitor-bar/skills/status-bar-help/SKILL.md",
)


def runtime_files(path: Path | None):
    if path:
        archive = path.read_bytes()
    else:
        with urllib.request.urlopen(PYTHON, timeout=90) as response:
            archive = response.read(32 * 1024 * 1024)
    if hashlib.sha256(archive).hexdigest() != DIGEST:
        raise ValueError("The CPython archive does not match the published release checksum.")
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        return {"runtime/" + name: bundle.read(name) for name in bundle.namelist()}


def read_source(name):
    src = ROOT / name
    if src.is_symlink() or not src.resolve().is_relative_to(ROOT):
        raise ValueError(f"Invalid source path {name}")
    data = src.read_bytes()
    if not name.endswith(".png"):
        data = data.replace(b"\r\n", b"\n")
    if name.endswith(".cmd"):
        data = data.replace(b"\n", b"\r\n")
    if name.endswith(".ps1") and not data.isascii() and not data.startswith(b"\xef\xbb\xbf"):
        data = b"\xef\xbb\xbf" + data
    return data


def write_bundle(folder, label, files):
    archive = folder / f"{NAME}-{label}.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for name, content in sorted(files.items()):
            info = zipfile.ZipInfo(f"{NAME}/{name}", date_time=(2026, 12, 1, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 32
            bundle.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=7)
    with zipfile.ZipFile(archive) as bundle:
        if bundle.testzip() is not None:
            raise ValueError("Archive verification failed")
    return hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-zip", type=Path, help="Local copy of the official embedded Python ZIP")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    common = {name: read_source(name) for name in COMMON}
    source = {name: read_source(name) for name in SOURCE}
    runtime = runtime_files(args.python_zip)
    args.out.mkdir(parents=True, exist_ok=True)
    lines = [write_bundle(args.out, "windows-x64", common | runtime),
             write_bundle(args.out, "source", common | source)]
    (args.out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
