# Third-party notices

## Codex Monitor

Derived from [Kevin Ke's Codex Monitor](https://github.com/KevinKE93/Codex-Monitor).
Copyright (c) 2026 Kevin Ke. See [LICENSE](LICENSE) for the MIT license, retained in both archives.

This community Windows fork adds an inline composer bar, account quota polling, incremental session metrics, a local launcher, installer, tests and release tooling. Windows changes are distributed under the same MIT license. This package is independent of OpenAI and the upstream maintainers.

## Python in the Windows x64 bundle

The Windows release contains the unmodified files from the [CPython 3.14.11 embeddable Windows x64 distribution](https://www.python.org/downloads/release/python-31411/). The embedded interpreter and bundled components have their own licenses and notices in `runtime/LICENSE.txt`, including the PSF license and the section concerning Microsoft Distributable Code. These terms apply to those components. Retain those notices and observe the distribution conditions if redistributing the binary bundle. The source archive contains the build script only, without Python binaries.

## Desktop application

The user supplies the installed desktop application and its account. The installer reads the icon from that local installation for a shortcut. No OpenAI application executable, icon file, session data, credentials, custom taskbar settings or Microsoft Store package is supplied in the distribution. ChatGPT and Codex are used to identify the compatible application.
