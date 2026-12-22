# Plasticity ZBrush Bridge

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

https://www.artstation.com/marketplace/p/XoBgl/plasticity-zbrush-bridge-plugin

---

A simple one-shot mesh bridge between **Plasticity** and **ZBrush**.

Use it to quickly move meshes between both apps without setting up live sync.

## Features

- **Import From Plasticity** — bring visible Plasticity meshes into ZBrush.
- **Send To Plasticity** — send the current ZBrush mesh back to Plasticity.
- **Open Log** — quickly check bridge logs if something goes wrong.
- Built for manual, reliable mesh transfer between Plasticity and ZBrush.

## Compatibility

- **ZBrush 2022**
- **ZBrush 2026**
- Windows only

## Installation

1. Download the ZIP file.
2. Close ZBrush.
3. Extract the ZIP.
4. Copy the extracted contents into your ZBrush plugin folder:

```text
ZBrush\ZStartup\ZPlugs64
```

For example:

```text
C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64
```

5. Restart ZBrush.
6. Open the **ZPlugin** menu and find **Plasticity ZBrush Bridge**.

## Notes

Plasticity must be running before using the import/export buttons. In Plasticity, go to **Preferences -> Server**, enable the **WebSocket Server**, and keep the default port set to **8980**.

This is a one-shot bridge, not a live-link system.

## License

This project is licensed under the **MIT + NO CLAUDE License (`MITNC-1.0`)** (`LicenseRef-MITNC-1.0`). See [`LICENSE`](LICENSE) for full terms.

---

# 中文说明

**Plasticity ZBrush Bridge** 是一个用于 **Plasticity** 和 **ZBrush** 之间传输 mesh 的一次性桥接插件。

它适合快速把模型在两个软件之间来回发送，不做实时同步，也不是 live-link 系统。

## 功能

- **Import From Plasticity**：把 Plasticity 中可见的 mesh 导入 ZBrush。
- **Send To Plasticity**：把当前 ZBrush mesh 发送回 Plasticity。
- **Open Log**：打开日志，方便排查连接或导入导出问题。
- 面向手动、稳定的一次性模型传输流程。

## 兼容性

- **ZBrush 2022**
- **ZBrush 2026**
- 仅支持 Windows

## 安装

1. 下载 ZIP 文件。
2. 关闭 ZBrush。
3. 解压 ZIP。
4. 把解压后的内容复制到 ZBrush 插件目录：

```text
ZBrush\ZStartup\ZPlugs64
```

例如：

```text
C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64
```

5. 重启 ZBrush。
6. 打开 **ZPlugin** 菜单，找到 **Plasticity ZBrush Bridge**。

## 使用说明

使用导入/导出按钮前，Plasticity 必须已经启动。

在 Plasticity 中进入 **Preferences -> Server**，启用 **WebSocket Server**，端口保持默认 **8980**。

本插件只做一次性传输，不做实时同步。

## 许可证

本项目采用 **MIT + NO CLAUDE License（`MITNC-1.0`）**（SPDX：`LicenseRef-MITNC-1.0`），完整条款见 [`LICENSE`](LICENSE)。