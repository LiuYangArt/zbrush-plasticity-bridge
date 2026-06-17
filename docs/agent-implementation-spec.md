# Plasticity ZBrush Bridge Implementation Spec

本文档给后续 coding agent 使用，目标是完成 `F:/CodeProjects/zbrush-plasticy-bridge` 中的 ZBrush 2022 插件与 Python bridge。

## 1. 目标

实现 ZBrush 2022 内两个手动按钮：

- `Import From Plasticity`：从 Plasticity 当前/可见模型导入 mesh 到 ZBrush。
- `Send To Plasticity`：把 ZBrush 当前 Tool 导出并发送到 Plasticity。

不做 livelink，不做实时同步，不逆向官方 GoZ 协议。

## 2. 当前项目位置

```text
F:/CodeProjects/plasticity-zbrush-bridge
```

关键文件：

```text
README.md
AGENTS.md
pyproject.toml
zbrush/PlasticityZBrushBridge.txt
src/plasticity_zbrush_bridge/cli.py
src/plasticity_zbrush_bridge/plasticity_protocol.py
src/plasticity_zbrush_bridge/obj_io.py
src/plasticity_zbrush_bridge/metadata.py
src/plasticity_zbrush_bridge/paths.py
```

## 3. 参考实现

Plasticity Blender 插件：

```text
D:/ArtPresets/Blender/BlenderConfig/scripts/addons/plasticity-blender-addon-main/client.py
D:/ArtPresets/Blender/BlenderConfig/scripts/addons/plasticity-blender-addon-main/handler.py
D:/ArtPresets/Blender/BlenderConfig/scripts/addons/plasticity-blender-addon-main/ui.py
```

ZBrush OBJ bridge 参考：

```text
D:/ArtPresets/Blender/BlenderConfig/scripts/addons/BlenderZbrushBridge/BlenderBridge.txt
D:/ArtPresets/Blender/BlenderConfig/scripts/addons/BlenderZbrushBridge/import_export_bridge.py
```

官方 ZScript 2022 参考：

- https://help.maxon.net/zbr/en-us/Content/Resources/Uploads/ZScript-Command-Reference-2022.pdf
- https://help.maxon.net/zbr/en-us/Content/html/user-guide/customizing-zbrush/zscripting/command-reference/command-reference.html

## 4. ZBrush 2022 约束

ZScript 必须兼容 ZBrush 2022。优先只使用官方 2022 command reference 明确存在的命令：

```text
IConfig
ISubPalette
IButton
ISlider
ISwitch
IGet
IPress
FileNameSetNext
FileExists
ShellExecute
Note
VarDef
VarSet
If
```

不要依赖新版 ZBrush 命令，不调用 GoZ 私有接口。

ZScript 只做三件事：

1. 调 Python CLI。
2. 导入 `plasticity_to_zbrush.obj`。
3. 导出当前 Tool 到 `zbrush_to_plasticity.obj`。

复杂逻辑全部放 Python。

## 5. Bridge artifacts 约定

默认目录：

```text
C:/Users/Public/Documents/PlasticityZBrushBridge
```

固定文件：

```text
plasticity_to_zbrush.obj
zbrush_to_plasticity.obj
bridge_metadata.json
bridge.log
```

`bridge_metadata.json` 至少保存：

```json
{
  "plasticity_filename": "",
  "plasticity_stable_id": 0,
  "plasticity_version_id": 0,
  "zbrush_tool_name": ""
}
```

用途：再次 `Send To Plasticity` 时用 `existing_stable_id` 更新已有 Plasticity 对象，而不是每次新建。

## 6. Plasticity 协议范围

参考 Blender 插件 `client.py`。

必须实现：

- `HANDSHAKE_1 = 100`
- `LIST_VISIBLE_1 = 22` 或 `LIST_ALL_1 = 20`
- `REFACET_SOME_1 = 26`
- `PUT_SOME_1 = 31`

暂不实现：

- `SUBSCRIBE_*`
- `TRANSACTION_1` livelink
- DELETE / UPDATE realtime

## 7. Import From Plasticity 流程

ZBrush 按钮：

```text
ShellExecute bridge import-from-plasticity --quality <low|medium|high> --tri-or-ngon <tri|ngon>
FileNameSetNext plasticity_to_zbrush.obj
IPress Tool:Import
```

Python 流程：

1. 连接 `ws://127.0.0.1:8989`，server 可用 CLI 参数覆盖。
2. 发送 handshake，记录 supported messages。
3. 发送 `LIST_VISIBLE_1`，无可见对象时可回退 `LIST_ALL_1`，但必须记录日志。
4. 解析返回 transaction，收集可 refacet 的 mesh object id。
5. 如果多个对象：第一版可导出全部对象为一个 OBJ，或先取第一个；选择必须写入日志。
6. 按 UI 选项发送 `REFACET_SOME_1`。
7. 解码返回的 positions / indices / faces / groups / face_ids。
8. 写 `plasticity_to_zbrush.obj`。
9. 写 `bridge_metadata.json`。

质量选项建议映射：

```text
low:    tolerance 0.05, max_sides 3
medium: tolerance 0.01, max_sides 3
high:   tolerance 0.002, max_sides 3
ngon:   max_sides 128, plane_angle pi/4
```

高级选项以后再做：

```text
curve_chord_tolerance
curve_chord_angle
surface_plane_tolerance
surface_plane_angle
min_width
max_width
shape CUT / CONVEX / ANY
```

## 8. Send To Plasticity 流程

ZBrush 按钮：

```text
FileNameSetNext zbrush_to_plasticity.obj
IPress Tool:Export
ShellExecute bridge send-to-plasticity
```

Python 流程：

1. 读取 `zbrush_to_plasticity.obj`。
2. 解析 v / f；支持三角面和 n-gon。
3. 读取 `bridge_metadata.json`。
4. 使用 `PUT_SOME_1` 上传 mesh。
5. `existing_stable_id` 使用 metadata 中的 `plasticity_stable_id`。
6. 解析 PUT response，写回 stable id / version id。
7. 失败时写 `bridge.log`，并返回非 0 exit code。

## 9. OBJ 处理要求

必须支持：

```text
v x y z
f a b c
f a/b/c b/b/c c/b/c
f a//n b//n c//n
f a b c d ...
o object_name
```

可以暂不支持：

```text
mtl
uv
normal import
smoothing groups
multiple material slots
```

注意：OBJ index 从 1 开始，Plasticity PUT 使用 0-based vertex index。

## 10. 坐标与单位

第一版保持 OBJ 原始坐标，不做自动缩放。

后续如发现轴向不一致，再加 CLI 参数：

```text
--scale 1.0
--axis z-up|y-up
--flip-x
```

不要在无验证前硬编码轴向转换。

## 11. 错误处理规则

开发阶段 let it crash。

要求：

- Python catch 后必须补上下文并 rethrow，或 `logging.exception` 后 `raise SystemExit(1)`。
- 不允许 silent fallback。
- 所有失败写入 `bridge.log`。
- CLI 非正常失败必须返回非 0。

示例：

```python
try:
    mesh = read_obj(path)
except Exception as error:
    logging.exception("Failed to read ZBrush exported OBJ: %s", path)
    raise
```

## 12. 必做任务清单

1. 完善 `PlasticityClient.import_first_visible_mesh()`。
2. 完善 `LIST_VISIBLE_1 / LIST_ALL_1` 响应解析。
3. 完善 `REFACET_SOME_1` 请求与响应解析。
4. 完善 `PUT_SOME_1` response 解码，返回真实 stable id / version id。
5. 给 `cli.py` 增加结构化日志和 exit code。
6. 修正并实机验证 `zbrush/PlasticityZBrushBridge.txt` 的 `ShellExecute` 写法。
7. 如 ZBrush 无法等待 CLI 完成，则改为两步按钮：`Fetch From Plasticity` 和 `Import Fetched OBJ`。
8. 增加最小单元测试：OBJ parse/write、PUT message pack、metadata read/write。
9. 写 `docs/manual-test.md`：ZBrush 2022 手工验证步骤。

## 13. 验收标准

最小验收：

```powershell
cd F:/CodeProjects/plasticity-zbrush-bridge
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m plasticity_zbrush_bridge --help
```

功能验收：

1. Plasticity 开启 WebSocket server。
2. ZBrush 2022 加载 `PlasticityZBrushBridge.txt` 无报错。
3. 点击 `Import From Plasticity` 后，ZBrush 出现导入 mesh。
4. 点击 `Send To Plasticity` 后，Plasticity 出现来自 ZBrush 的 mesh。
5. 第二次发送同一个 Tool，优先更新已有 object，而不是新建重复对象。
6. `bridge.log` 能看到每次操作的输入、输出、错误栈和 artifact 路径。

## 14. 已知风险

- ZBrush `ShellExecute` 可能不会阻塞等待 Python 完成。若发生，使用两步按钮或让 Python 先写 status file，ZScript 检查文件存在后导入。
- ZBrush 导出的 OBJ 可能包含 SubTool 命名、group 或路径差异，需要实机观察。
- Plasticity WebSocket server 地址和开启方式需要用户确认。
- Plasticity mesh 回传只保留 tessellated mesh，不保留 CAD history / NURBS 参数。

## 15. 不做事项

- 不做实时同步。
- 不逆向 GoZ 二进制协议。
- 不做官方 GoZ 菜单集成。
- 不处理材质、贴图、UV 完整往返。
- 不保证 ZBrush sculpt detail 能还原成 Plasticity CAD 曲面。