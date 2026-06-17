# AGENTS.md

## 项目目标
这是一个zbrush 插件项目
实现 ZBrush 2022 与 Plasticity 的一次性双向 mesh 传输：

- ZBrush: Import From Plasticity
- ZBrush: Send To Plasticity
- 不做 livelink / 实时同步

## 环境

- Windows
- ZBrush 版本：2022
- Python：3.11+ 推荐
- 工作目录：`F:/CodeProjects/zbrush-plasticity-bridge`

## 常用命令

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -m plasticity_zbrush_bridge --help
.\.venv\Scripts\python -m plasticity_zbrush_bridge import-from-plasticity --help
.\.venv\Scripts\python -m plasticity_zbrush_bridge send-to-plasticity --help
```

## Artifacts

默认桥接目录：

```text
%PUBLIC%\Documents\ZBrushPlasticityBridge
```

约定文件：

- `plasticity_to_zbrush.obj`
- `zbrush_to_plasticity.obj`
- `bridge_metadata.json`
- `bridge.log`

## 规则

- 不吞异常；catch 必须补上下文后 rethrow。
- 优先保留 agent 可读日志和 artifacts 路径。
- 修改协议前先参考 Plasticity Blender 插件里的 `client.py`。
- ZScript 必须兼容 ZBrush 2022，避免使用新版本未知命令。

## 参考项目
blender goz 插件
D:\ArtPresets\Blender\BlenderConfig\scripts\addons\BlenderZbrushBridge
plasticity blender bridge 插件
D:\ArtPresets\Blender\BlenderConfig\scripts\addons\plasticity-blender-addon-main

Zbrush 安装路径
C:\Program Files\Pixologic\ZBrush 2022