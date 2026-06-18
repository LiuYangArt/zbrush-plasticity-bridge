# ZPlugin / GoZ One-Shot Implementation Spec

本文档是当前主方案。旧 OBJ import 方案已被 GoZ one-shot import 替代；`docs/goz-implementation-spec.md` 重新作为 GoZ 实现参考。

## 1. 结论

主入口仍是 ZBrush 2022 的 ZPlugin：

```text
C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64/PlasticityZBrushBridge.txt
```

`Import From Plasticity` 改为 GoB-style GoZ one-shot：ZScript 只启动 Python helper，helper 完成 fetch/write 后再启动 ZBrush import script。ZScript 不等待、不轮询、不导入 OBJ。

`Send To Plasticity` 暂保留 OBJ 路线；只有实测原生 GoZ 能稳定导出 active subtool 后，才切到 GoZ receiver。

## 2. 目标

在 ZBrush 里提供明确面板：

```text
ZPlugin:Plasticity Bridge
```

按钮和参数：

- `Import From Plasticity`
- `Send To Plasticity`
- `Quality`：Low / Medium / High
- `Open Log`

ZBrush 侧固定 `IMPORT_AS_SUBTOOL = TRUE`；不再提供 Tool/SubTool 或 n-gon import UI。

## 3. Import From Plasticity 流程

```text
ZBrush ZPlugin button
  -> ShellExecute helper-import-from-plasticity-goz
  -> ZScript 结束
  -> Python fetch Plasticity visible mesh
  -> Python axis + scale 转换
  -> Python 写 PZB_*.GoZ / PZB_*.ztn / GoB_variables.zvr
  -> Python 原子替换 GoZ_ObjectList.txt
  -> Python 启动 ZBrush.exe PlasticityZBrushBridge_Import.zsc/.txt
  -> import script 同步导入 .GoZ 为 SubTool
```

约束：

- helper 用独占 lock 防止重复点击互相覆盖。
- 只清理 `PZB_*.GoZ`、`PZB_*.ztn` 和本插件临时文件；不清空 GoZ project 目录。
- 写 artifacts 先写 `.tmp`，最后原子替换 `GoZ_ObjectList.txt`。
- helper 启动 ZBrush 前确认 `.GoZ`、`.ztn`、`GoZ_ObjectList.txt` 均存在且非空。
- 所有失败写 `bridge.log` 和 `results/import_from_plasticity_goz.json`。

## 4. GoZ 文件

使用官方目录：

```text
%PUBLIC%/Pixologic/GoZApps/PlasticityZBrushBridge/
%PUBLIC%/Pixologic/GoZBrush/
%PUBLIC%/Pixologic/GoZProjects/Default/
```

`GoZBrush/GoZ_Config.txt` 固定：

```text
PATH = "C:/Program Files/Pixologic/ZBrush 2022/ZBrush.exe"
IMPORT_AS_SUBTOOL = TRUE
SHOW_HELP_WINDOW = FALSE
```

每次写 GoZ global state 前记录旧值到 `bridge.log`。

命名规则：

- SubTool 显示名只用于人读，不作为 identity。
- Plasticity 原名先做 ZBrush-safe sanitize：`.`、路径非法字符、控制字符替换为 `_`，首尾空格/点/下划线裁掉，空名变为 `mesh`。
- ZBrush 会把 GoZ 文件 stem 显示到 SubTool UI；由于同目录 `.GoZ` 文件不能重名，当前稳定方案保留 `PZB_<stable_id>_<sanitized display name>`。
- `bridge_metadata.json.import_objects[]` 保存 `stable_id`、`version_id`、显示名、Plasticity 原名、GoZ path；后续增量更新只能按 metadata/ID 做，不按 SubTool 显示名做。精确保留重名需后续验证 ZScript post-import rename。

## 5. Script 策略

项目维护源码：

```text
zbrush/PlasticityZBrushBridge_Import.txt
```

`.zsc` 不手写、不由 Python 假装生成。若项目内存在实机生成的 `PlasticityZBrushBridge_Import.zsc`，`install-zplugin` 优先复制 `.zsc`；否则复制 `.txt`，由实机 ZBrush 编译/验证。

## 6. Send To Plasticity

当前保持 OBJ：ZScript `Tool:Export` 当前 Tool/SubTool 到 `zbrush_to_plasticity.obj`，Python 解析 OBJ 后上传 Plasticity。

GoZ receiver 已保留为 `import-goz-to-plasticity`，但切换前必须实测：

- ZBrush 原生 GoZ 是否只导出 active subtool。
- 自定义 ZPlugin 按钮是否能可靠触发原生 GoZ export。
- receiver stale guard 是否能拒绝旧 `GoZ_ObjectList.txt`。

## 7. CLI

```powershell
plasticity-zbrush-bridge install-zplugin
plasticity-zbrush-bridge install-goz-app
plasticity-zbrush-bridge helper-import-from-plasticity-goz --quality medium --server localhost:8980
plasticity-zbrush-bridge helper-send-to-plasticity --server localhost:8980
plasticity-zbrush-bridge import-goz-to-plasticity
plasticity-zbrush-bridge parse-goz --path <file.GoZ>
```

旧 `helper-import-from-plasticity` / `import-from-plasticity` 保留为 OBJ 路线，供回归排查，不再是插件 import 主链路。

## 8. 验证

自动验证：

```powershell
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-goz-app
```

实机验证：

1. ZBrush reload `PlasticityZBrushBridge.txt`。
2. Plasticity 打开可见模型。
3. 点击 `Import From Plasticity`。
4. `bridge.log` 出现 fetch 成功、GoZ 写入、object list 写入、ZBrush import script 启动。
5. `GoZ_ObjectList.txt` 指向最新 `PZB_*.GoZ`。
6. ZBrush 中导入为当前 Tool 的 SubTool。
7. 点击 `Send To Plasticity`，确认 OBJ 路线仍能上传当前 mesh。
