# ZBrush Plasticity Bridge

ZBrush 2022 插件：在 ZBrush 内提供两个按钮：

- `Import From Plasticity`：从 Plasticity 拉取 mesh，按精度选项 refacet 后导入 ZBrush。
- `Send To Plasticity`：从 ZBrush 导出当前 Tool OBJ，再通过 Plasticity WebSocket 上传。

## ZBrush 2022 安装

```powershell
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

安装后源码位于：

```text
C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt
```

开发迭代时在 ZBrush 的 ZScript palette reload 这个 `.txt` 即可；不需要重启 ZBrush。
