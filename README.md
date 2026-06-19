# ZBrush Plasticity Bridge

ZBrush 2022 插件：在 ZBrush 内提供三个按钮：

- `Import From Plasticity`：启动 Python one-shot helper；helper 从 Plasticity 拉取可见 mesh，写 `PZB_*.GoZ`，再启动 ZBrush GoZ import script。
- `Send To Plasticity`：当前仍走 OBJ：从 ZBrush 导出当前 Tool/SubTool OBJ，再通过 Plasticity WebSocket 上传。
- `Open Log`：打开桥接日志。

## ZBrush 2022 安装

```powershell
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-goz-app
```

安装后插件源码位于：

```text
C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt
```

插件 DLL 位于：

```text
ZStartup\ZPlugs64\PlasticityZBrushBridge\PlasticityZBrushBridge.dll
```

桥接运行时目录位于：

```text
%PUBLIC%\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge
```

GoZ import script 会复制到桥接目录；若已有实机编译的 `zbrush/PlasticityZBrushBridge_Import.zsc`，安装会优先复制 `.zsc`，否则复制 `.txt` 源码用于实机编译/验证。

## ZBrush 2026 Python 旁路版

不覆盖 2022 ZScript 插件。ZBrush 2026 Python 插件按官方方式通过 `PYTHONPATH` 中的 `init.py` 自动加载：

```powershell
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin-2026-python
```

安装内容默认位于：

```text
%APPDATA%\Maxon\Maxon ZBrush 2026_*\ZStartup\PythonPlugins\PlasticityZBrushBridge2026\init.py
%APPDATA%\Maxon\Maxon ZBrush 2026_*\ZStartup\PythonPlugins\PlasticityZBrushBridge2026\plasticity_zbrush_bridge_2026.py
%APPDATA%\Maxon\Maxon ZBrush 2026_*\ZStartup\PythonPlugins\PlasticityZBrushBridge2026\plasticity_zbrush_bridge_2026_config.json
%APPDATA%\Maxon\Maxon ZBrush 2026_*\ZStartup\PythonPlugins\PlasticityZBrushBridge2026\PlasticityZBrushBridge\PlasticityZBrushBridge.dll
```

安装器会把该目录追加到用户环境变量 `PYTHONPATH`，并从 `ZBRUSH_PLUGIN_PATH` 移除旧入口；重启 ZBrush 后显示 `Plasticity Bridge 2026` 面板。
