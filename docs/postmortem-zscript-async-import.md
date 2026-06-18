# Postmortem: ZScript async import flow

## 症状

点击 `Import From Plasticity` 后，Python helper 已经能成功从 Plasticity 写出 `plasticity_to_zbrush.obj`，但 ZBrush 显示 `Import OBJ not found yet` 或没有导入。

## 根因

ZBrush 2022 的 `[ShellExecute]` 启动 Python helper 后不会为后续 ZScript 命令提供可靠同步点。原单按钮流程在 `[ShellExecute]` 后立即执行 `[FileExists]` 和 `Tool:Import`，会早于 Python 写完 OBJ。`[Loop]` 只是快速执行循环，不是等待机制，不能解决异步进程完成问题。

## 修复

把 Plasticity -> ZBrush 拆成两个明确步骤：

1. `Fetch From Plasticity`：启动 helper，从 Plasticity 拉取 mesh，写 `plasticity_to_zbrush.obj`，成功后写 `import_ready.txt`。
2. `Import Fetched OBJ`：ZScript 只在 `import_ready.txt` 和 OBJ 同时存在时导入。导入完成后删除 `import_ready.txt` 和 `plasticity_to_zbrush.obj`。

Python helper 不再在 fetch 前删除 OBJ，只在开始时删除旧 ready 标记。这样 helper 失败时不会误导 ZBrush 导入旧 OBJ，因为 Import 按钮要求 ready 标记存在。

## 回归入口

- `tests/test_bridge_axis_hooks.py` 验证 ready 标记、失败清 ready、轴转换。
- `docs/manual-test.md` 记录两步手工验证流程。
- ZScript 中不要恢复为单按钮 fetch+import，除非找到 ZBrush 2022 官方可阻塞等待外部进程的命令并实机验证。

## 2026-06-18 GoZ one-shot refactor

症状：`Import From Plasticity` 依赖 ZScript 在 `[ShellExecute]` 后立即检查 OBJ，Python 尚未写完时会误报或导入旧文件。

根因：ZBrush 2022 ZScript `[ShellExecute]` 没有可靠等待语义；把等待和导入放在 ZScript 侧不可控。

修复：`Import From Plasticity` 改为只启动 `helper-import-from-plasticity-goz`。Python 完成 fetch、axis/scale、`PZB_*.GoZ`、`.ztn`、`GoZ_ObjectList.txt` 原子写入后，再启动 `PlasticityZBrushBridge_Import`。

回归验证：`.\.venv\Scripts\python -m unittest discover -s tests -v`，以及实机检查 `bridge.log` 中 fetch、GoZ 写入、object list 写入、ZBrush import script 启动四个日志点。

## 2026-06-18 axis orientation correction

症状：GoZ one-shot 导入后，模型已能进入 ZBrush，但上下方向仍然反了；用户用 Plasticity 测试模型确认 `Plasticity` 是 Z-up，`ZBrush` 是 Y-up。

根因：第一次修复按字面坐标系把 `Plasticity +Z` 映射到 `ZBrush +Y`：`(x, y, z) -> (x, z, -y)`。实机显示中，ZBrush 的可视向上方向需要使用 `-Y`，所以该映射会让模型上下颠倒。不能只根据 “Y-up” 推断符号，必须用实机视觉结果或已知非对称测试模型校准。

修复：轴转换改为保持 handedness 的旋转，但把 Plasticity 竖直正方向映射到 ZBrush 负 Y：

```text
Plasticity -> ZBrush: (x, y, z) -> (x, -z, y)
ZBrush -> Plasticity: (x, y, z) -> (x, z, -y)
```

回归入口：`tests/test_axis_conversion.py`、`tests/test_bridge_axis_hooks.py`、`tests/test_goz_import_helper.py`。以后改 GoZ/OBJ 坐标时，必须用带明显上下结构的模型做实机验证，并检查 `bridge.log` 中的 `axis=plasticity_z_up_to_zbrush_minus_y`。
