# GoZ Import/Export Refactor Plan

## 背景

当前 `Import From Plasticity` 失败的根因不是 OBJ 本身，而是 ZScript 的 `[ShellExecute]` 没有可靠等待语义。ZBrush 按钮启动 Python 后，后续 ZScript 会立刻继续执行，容易在 OBJ 尚未写完时导入。

重构目标：把导入改成 GoB-style GoZ one-shot 流程，让 Python 完成 fetch/write 后再启动 ZBrush import script；ZScript 按钮只负责启动 helper，不再等待或轮询。

> 本计划会重新启用之前标记为 experimental/fallback 的 GoZ 路线。实施时必须同步更新 `docs/zplugin-implementation-spec.md` 的方案状态，避免两个 spec 冲突。

## 设计原则

- ZScript 不负责等待、不负责导入、不负责清理临时文件。
- Python helper 是 one-shot proxy，不做常驻 server。
- GoZ import 首版只支持 tri/quad mesh；Plasticity -> ZBrush 强制三角化或四边面，不支持 n-gon。
- ZBrush 侧固定 `IMPORT_AS_SUBTOOL = TRUE`，不再提供 Tool/SubTool UI option。
- 所有失败必须写 `bridge.log` 并抛错；禁止 silent fallback。
- 写 GoZ artifacts 时先写 `.tmp`/临时文件，最后原子替换 `GoZ_ObjectList.txt`，避免 ZBrush 读到半成品。

## Plasticity -> ZBrush 流程

```text
ZBrush 插件按钮
  -> ShellExecute 启动 Python helper-import-from-plasticity-goz
  -> ZScript 立刻结束
  -> Python 从 Plasticity fetch mesh
  -> Python 执行 axis + scale 转换
  -> Python 写 GoZ artifacts
  -> Python 最后写 GoZ_ObjectList.txt
  -> Python 启动 ZBrush.exe PlasticityZBrushBridge_Import.zsc/.txt
  -> import script 从 GoZ_ObjectList.txt 同步导入 .GoZ
```

关键约束：

- helper 启动 ZBrush script 前必须确认 `.GoZ/.ztn/GoZ_ObjectList.txt` 都存在且非空。
- 只清理本插件拥有的 GoZ 文件，文件名统一加前缀，例如 `PZB_<sanitized-name>`；禁止清空 `%PUBLIC%/Pixologic/GoZProjects/Default/`。
- 清理范围限定为 `PZB_*.GoZ`、`PZB_*.ztn`、本次写入的 `GoZ_ObjectList.txt`；不能删除 Blender/其他 GoZ app 的文件。
- 重复点击时用 run id 或独占 lock 避免两个 helper 互相覆盖。

## GoZ 文件与配置

使用官方 GoZ 目录：

```text
%PUBLIC%/Pixologic/GoZApps/PlasticityZBrushBridge/
%PUBLIC%/Pixologic/GoZBrush/
%PUBLIC%/Pixologic/GoZProjects/Default/
```

必须写入/维护：

- `GoZApps/PlasticityZBrushBridge/GoZ_Info.txt`
- `GoZApps/PlasticityZBrushBridge/GoZ_Config.txt`：用于 ZBrush -> Plasticity receiver
- `GoZBrush/GoZ_Application.txt`
- `GoZBrush/GoZ_ProjectPath.txt`
- `GoZBrush/GoZ_ObjectList.txt`
- `GoZBrush/GoZ_Config.txt`：用于 Python -> ZBrush import
- `GoZProjects/Default/PZB_<name>.GoZ`
- `GoZProjects/Default/PZB_<name>.ztn`
- `GoZProjects/Default/GoB_variables.zvr` 或本插件等价变量文件

`GoZBrush/GoZ_Config.txt` 固定写：

```text
PATH = "C:/Program Files/Pixologic/ZBrush 2022/ZBrush.exe"
IMPORT_AS_SUBTOOL = TRUE
SHOW_HELP_WINDOW = FALSE
```

注意：`GoZBrush/*` 是全局状态，会影响其它 DCC。每次写入必须记录旧值到日志；如发现当前 app 不是本插件，只覆盖必要文件，不做无关清理。

## Import script 与 `.zsc` 风险

项目内维护源码：

```text
zbrush/PlasticityZBrushBridge_Import.txt
```

`.zsc` 不手写、不假装预编译；应由 ZBrush 从 `.txt` 生成。实现时按优先级处理：

1. 若已存在实机生成的 `PlasticityZBrushBridge_Import.zsc`，Python 启动 `.zsc`。
2. 若无 `.zsc`，允许用 `--script` 显式传入实机可执行脚本路径。
3. 若两者都没有，helper 失败并提示用户先在 ZBrush 内编译/生成 import script。

不要把“生成 `.zsc`”写成普通 Python 自动步骤，除非已被 ZBrush 2022 实机验证。

## Axis

Plasticity 是 Z-up，ZBrush/GoZ 工作流按 Y-up 处理。不要依赖 GoZ 全局 flip/switch 状态。

- Plasticity -> ZBrush：写 `.GoZ` 前在 Python 中执行 `plasticity_to_zbrush_mesh()`。
- ZBrush -> Plasticity：解析 `.GoZ` 后执行 `zbrush_to_plasticity_mesh()`。
- GoZ app config 里的 `IMPORT_SWITCH_YZ` / `EXPORT_SWITCH_YZ` 不作为主方案，只能作为实机对照项。

## Scale / Unit

GoZ SDK 未发现明确的 unit/scale metadata 字段；GoB 也是直接缩放顶点坐标。

配置项：

- `plasticity_to_zbrush_scale`，默认 `1.0`
- `zbrush_to_plasticity_scale`，默认 `1.0`

规则：

- Plasticity -> ZBrush：axis 转换后乘 `plasticity_to_zbrush_scale`。
- ZBrush -> Plasticity：读取 `.GoZ` 后先 axis 转换，再乘 `zbrush_to_plasticity_scale`。
- 首版不做自动单位推断。
- 日志必须记录 scale、axis、bbox、vertex count、face count。

待实机确认：ZBrush `Tool:Export:Scale`、`XYZ Size` 对 GoZ import/export 的影响。

## ZBrush -> Plasticity 流程

目标：发送当前 active subtool 到 Plasticity。

优先验证原生 GoZ：

```text
ZBrush Send To Plasticity 按钮
  -> 确保 GoZ current app 指向 PlasticityZBrushBridge
  -> 调用 ZBrush 原生 GoZ/export 当前 active subtool
  -> GoZ_Config PATH 启动本项目 receiver
  -> receiver 读取 GoZ_ObjectList.txt
  -> receiver 校验文件 mtime / app / object 前缀，避免读旧文件
  -> 解析第一个或当前 .GoZ
  -> axis + scale 转换
  -> put mesh 到 Plasticity
```

验证门：

- 必须实测原生 GoZ 是否只导出 active subtool。
- 必须实测自定义 ZPlugin 按钮是否能可靠触发原生 GoZ export。
- 未通过前，`Send To Plasticity` 保持现有 OBJ 路线或标记 experimental。

如果原生 GoZ 无法稳定只导出 active subtool，再退回 OBJ：ZScript `Tool:Export` 当前 subtool 为 OBJ，Python 解析 OBJ 后 put 到 Plasticity。

## Plasticity Blender 插件参考

本地 `plasticity-blender-addon-gamedev` 的发送逻辑：

- 使用 `Outbox` collection 收集要发送的对象。
- `get_outbox_data()` 遍历 Outbox 内 mesh。
- 对每个对象读取 evaluated mesh 和 `matrix_world` 后发送顶点/面。
- 如果对象有可见 `SUBSURF` modifier，会把 `options` 标为 `KIND_SUBD`，并在导出 cage mesh 前临时关闭该 subsurf 及之后 modifier。

对 ZBrush 的判断：

- ZBrush active subtool 已经是 mesh/subtool，不存在 Blender modifier stack。
- 首版不模拟 Blender 的 Subdivision Surface modifier。
- 若后续要把 ZBrush subdivision level 映射成 Plasticity subd，需要单独研究，不放进本次修复。

## 分阶段任务

### Phase 1：只修复 Plasticity -> ZBrush import

1. 新增/修正 `helper-import-from-plasticity-goz`，旧 `helper-import-from-plasticity` 保留为 OBJ 路线或 wrapper。
2. 改 `Import From Plasticity` 按钮：只启动 GoZ helper，不再导入 OBJ。
3. GoZ writer 加入 axis + scale 转换，强制 tri/quad。
4. 写入 `PZB_` 前缀 artifacts，并只清理本插件拥有的旧文件。
5. 固定 `IMPORT_AS_SUBTOOL = TRUE`、`SHOW_HELP_WINDOW = FALSE`。
6. 增加日志：fetch 成功、GoZ 路径、object list、vertex/face count、bbox、scale、axis、script path。
7. 实机生成/确认 `PlasticityZBrushBridge_Import.zsc`；未生成时 helper 明确失败。

### Phase 2：验证 ZBrush -> Plasticity GoZ

1. 安装 GoZ app receiver：`GoZApps/PlasticityZBrushBridge/GoZ_Config.txt` 指向 receiver cmd。
2. 实测 ZBrush 原生 GoZ active subtool 行为。
3. receiver 加 stale guard：拒绝过旧或 app 不匹配的 `GoZ_ObjectList.txt`。
4. 通过后再把 `Send To Plasticity` 切到 GoZ；不通过则保留 OBJ fallback。

### Phase 3：文档与旧方案收敛

1. 更新 `docs/zplugin-implementation-spec.md`，声明 GoZ import 已成为主方案。
2. 更新 `README.md`、`docs/manual-test.md`。
3. 记录一次 postmortem：症状、根因、修复、回归验证入口。

## 验证清单

自动验证：

```powershell
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-goz-app
```

实机验证：

- 点击 `Import From Plasticity` 后，ZBrush 插件 UI 不需要第二步。
- `bridge.log` 出现 fetch 成功、GoZ 写入、object list 写入、ZBrush import script 启动。
- `GoZ_ObjectList.txt` 指向最新 `PZB_*.GoZ`，不引用旧模型。
- ZBrush 中导入为当前 Tool 的 SubTool。
- Plasticity 改模型后再次 import，ZBrush 更新为新 mesh。
- 已知尺寸 cube 在 Plasticity -> ZBrush -> Plasticity 后尺寸误差可解释。
- `Send To Plasticity` 通过验证门后，能发送当前 active subtool，而不是整个 Tool 或旧 GoZ 文件。

## 参考

- Maxon GoZ SDK: https://developers.maxon.net/docs/zbrush/goz_sdk.pdf
- ZBrush ZScript command reference: https://help.maxon.net/zbr/en-us/Content/html/user-guide/customizing-zbrush/zscripting/command-reference/command-reference.html
- 本地 GoB: `D:/SF_ArtVault/ArtPresets/Blender/BlenderConfig/extensions/user_default/gob`
- 本地 Plasticity Blender addon: `D:/SF_ArtVault/ArtPresets/Blender/BlenderConfig/scripts/addons/plasticity-blender-addon-gamedev`