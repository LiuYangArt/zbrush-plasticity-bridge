# ZPlugin-Based Implementation Spec

本文档是当前主方案，替代 `docs/goz-implementation-spec.md`。

## 1. 结论

主入口改为 ZBrush 2022 的 ZPlugin：

```text
C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64/PlasticityZBrushBridge.txt
```

GoZ 方案降级为参考和备用通道，不再作为主交互。

## 2. 为什么不用 GoZ 做主方案

GoZ 不适合当前需求：

- GoZ 只有一个全局按钮，不能明确区分 `ZBrush -> Plasticity` 和 `Plasticity -> ZBrush`。
- GoZ 缺少参数 UI，不能在 ZBrush 内选择导入质量、tri/ngon、导入为 Tool/SubTool 等。
- GoZ current app 是全局状态，容易和 Blender、其他 DCC 插件冲突。
- 本项目需要双向一次性传输和可控参数，ZPlugin 更符合用户操作模型。

## 3. 目标

在 ZBrush 里提供一个明确面板：

```text
ZPlugin:Plasticity Bridge
```

第一版按钮和参数：

- `Import From Plasticity`
- `Send To Plasticity`
- `Quality`：Low / Medium / High
- `Faces`：Tri / Ngon
- `Import As`：Tool / SubTool
- `Server`：默认 `localhost:8980`
- `Open Log`

不做 livelink / 实时同步。

## 4. 架构

ZScript 只负责 ZBrush UI 和本地文件导入导出。
Python helper 负责 Plasticity WebSocket、mesh 转换、metadata、日志。

```mermaid
flowchart LR
  ZB[ZBrush ZPlugin UI] -->|命令文件/启动 helper| PY[Python helper]
  PY -->|WebSocket| PL[Plasticity]
  PY -->|OBJ artifacts| FS[Bridge artifacts]
  ZB -->|Tool Import/Export OBJ| FS
```

## 5. 数据协议

主协议改回 OBJ，因为它更适合当前第一版：

```text
%PUBLIC%/Documents/PlasticityZBrushBridge/plasticity_to_zbrush.obj
%PUBLIC%/Documents/PlasticityZBrushBridge/zbrush_to_plasticity.obj
%PUBLIC%/Documents/PlasticityZBrushBridge/bridge_metadata.json
%PUBLIC%/Documents/PlasticityZBrushBridge/bridge.log
%PUBLIC%/Documents/PlasticityZBrushBridge/commands/
%PUBLIC%/Documents/PlasticityZBrushBridge/results/
```

GoZ `.GoZ` 读写保留为实验能力，但不用于主链路。

## 6. Import From Plasticity 流程

1. 用户在 ZBrush 插件点击 `Import From Plasticity`。
2. ZScript 根据 UI 参数调用 Python helper：
   - server
   - quality
   - tri/ngon
   - import_as tool/subtool
3. Python 从 Plasticity 拉取 visible mesh。
4. Python 写：
   - `plasticity_to_zbrush.obj`
   - `bridge_metadata.json`
   - `bridge.log`
5. ZScript 等待 result 状态为 OK。
6. ZScript 用 `FileNameSetNext` + `Tool:Import` 导入 OBJ。
7. 根据 `Import As` 决定导入为新 Tool 或 SubTool。
8. 执行 `Transform:Fit`。

## 7. Send To Plasticity 流程

1. 用户在 ZBrush 插件点击 `Send To Plasticity`。
2. ZScript 导出当前 Tool/SubTool 为：

```text
%PUBLIC%/Documents/PlasticityZBrushBridge/zbrush_to_plasticity.obj
```

3. ZScript 调 Python helper。
4. Python 读取 OBJ。
5. Python 读取 metadata，优先用 `plasticity_stable_id` 更新已有对象。
6. Python 调 `PUT_SOME_1` 上传 Plasticity。
7. Python 写 metadata 和 log。
8. ZScript 显示成功/失败 Note。

## 8. CLI 设计

保留现有命令，并新增/调整：

```powershell
plasticity-zbrush-bridge install-zplugin
plasticity-zbrush-bridge helper-import-from-plasticity --quality medium --tri-or-ngon tri --server localhost:8980
plasticity-zbrush-bridge helper-send-to-plasticity --server localhost:8980
plasticity-zbrush-bridge open-log
```

旧 GoZ 命令保留但标记 experimental：

```powershell
plasticity-zbrush-bridge install-goz-app
plasticity-zbrush-bridge import-from-plasticity-goz
plasticity-zbrush-bridge import-goz-to-plasticity
plasticity-zbrush-bridge parse-goz
```

## 9. 新目录结构

```text
src/plasticity_zbrush_bridge/zplugin_install.py
src/plasticity_zbrush_bridge/helper_commands.py
zbrush/PlasticityZBrushBridge.txt
```

`zbrush/PlasticityZBrushBridge.txt` 是源码，也是开发/安装入口。
`.zsc` 不手写预编译；需要时由 ZBrush 从 `.txt` 源码生成。

## 10. ZPlugin 安装

`install-zplugin`：

1. 检查 ZBrush 路径：

```text
C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64
```

2. 复制源码：

```text
zbrush/PlasticityZBrushBridge.txt
```

到：

```text
C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64/PlasticityZBrushBridge.txt
```

3. 归档旧的错误 `.zsc` / 旧命名 `.txt`，避免 ZBrush 启动加载冲突。

4. 写入 helper 配置：

```text
%PUBLIC%/Documents/PlasticityZBrushBridge/plugin_config.json
```

5. 在 ZBrush 的 ZScript palette reload `PlasticityZBrushBridge.txt`；开发迭代不需要重启 ZBrush。

## 11. ZScript 实现要求

必须兼容 ZBrush 2022。

ZScript 负责：

- 创建 ZPlugin 子面板和按钮。
- 记录 UI 参数。
- 导入 OBJ：`FileNameSetNext` + `Tool:Import`。
- 导出 OBJ：`FileNameSetNext` + ZBrush 导出按钮。
- 启动 Python helper。
- 读取 result 文件并显示成功/失败。
- UI 布局遵守 `docs/zscript-ui-guidelines.md`。

不要在 ZScript 中实现 WebSocket 或复杂二进制协议。

## 12. Helper/result 文件约定

命令结果写 JSON，方便 ZScript 和 agent 排查：

```json
{
  "ok": true,
  "operation": "import_from_plasticity",
  "obj_path": "C:/Users/Public/Documents/PlasticityZBrushBridge/plasticity_to_zbrush.obj",
  "message": "Imported 1 mesh from Plasticity"
}
```

失败时：

```json
{
  "ok": false,
  "operation": "send_to_plasticity",
  "error": "Plasticity returned no visible mesh",
  "log_path": "C:/Users/Public/Documents/PlasticityZBrushBridge/bridge.log"
}
```

Python 不吞异常；写 result 前必须把完整 traceback 写入 `bridge.log`。

## 13. Metadata

继续使用：

```json
{
  "plasticity_filename": "",
  "plasticity_stable_id": 0,
  "plasticity_version_id": 0,
  "zbrush_tool_name": "",
  "last_operation": "",
  "last_obj_path": ""
}
```

`plasticity_stable_id` 用于第二次发送时更新同一个 Plasticity object。

## 14. 验证

最小验证：

```powershell
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

实机验证：

1. 在 ZBrush reload `PlasticityZBrushBridge.txt`。
2. 打开 `ZPlugin:Plasticity Bridge`，确认控件不重叠。
3. Plasticity 打开可见模型。
4. 点击 `Import From Plasticity`。
5. ZBrush 出现 mesh。
6. 修改 ZBrush mesh。
7. 点击 `Send To Plasticity`。
8. Plasticity 中对象被创建或更新。
9. 检查 `bridge.log` 和 result JSON。

## 15. 第一阶段任务

1. 实现 `install-zplugin`。
2. 写最小 ZPlugin：两个按钮 + 三个参数。
3. 实现 helper result JSON。
4. 实现 `helper-import-from-plasticity`。
5. 实现 ZScript 导入 OBJ。
6. 实现 ZScript 导出 OBJ。
7. 实现 `helper-send-to-plasticity`。
8. 实机验证 ZBrush 2022 加载和双向 OBJ 闭环。
9. 再决定是否删除或保留 GoZ experimental 代码。
