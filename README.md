# Plasticity ZBrush Bridge

ZBrush 2022 插件脚手架：在 ZBrush 内提供两个按钮：

- `Import From Plasticity`：从 Plasticity 拉取 mesh，按精度选项 refacet 后导入 ZBrush。
- `Send To Plasticity`：从 ZBrush 导出当前 Tool OBJ，再通过 Plasticity WebSocket 上传。

## 架构

```text
ZBrush 2022 ZScript 按钮
        ↕ OBJ + JSON
Python bridge CLI
        ↕ WebSocket binary protocol
Plasticity
```

不做 livelink / 实时同步。

## 开发运行

```powershell
cd F:/CodeProjects/plasticity-zbrush-bridge
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -m plasticity_zbrush_bridge --help
```

## ZBrush 2022 安装

把 `zbrush/PlasticityZBrushBridge.txt` 复制到：

```text
ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt
```

重启 ZBrush 后在 `Zplugin > Plasticity Bridge` 使用。

## 给后续 coding agent 的实现文档

继续开发前先读：

```text
docs/agent-implementation-spec.md
```
## 当前状态

这是脚手架：

- ZScript 使用 ZBrush 2022 可用的 `IButton / ISlider / FileNameSetNext / IPress / ShellExecute`。
- Python 已预留 Plasticity WebSocket 协议、OBJ IO、metadata 映射。
- 下一步实现完整 `LIST/REFACET` 响应解析和 `PUT_SOME` 上传闭环。
