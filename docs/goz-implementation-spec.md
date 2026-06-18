> **Current reference**: GoZ import 已重新成为 `Import From Plasticity` 主链路；当前入口和收敛状态见 `docs/zplugin-implementation-spec.md`。

# GoB-Based GoZ Implementation Spec

本文档替代 `docs/agent-implementation-spec.md`。旧方案依赖 ZScript 插件按钮，实测在 ZBrush 2022 中不可可靠加载；新方案参考可用插件：

```text
D:/SF_ArtVault/ArtPresets/Blender/BlenderConfig/extensions/user_default/gob
```

目标：按 GoB 的 GoZ 文件夹、配置文件、`.GoZ` 二进制和 ZScript 启动方式，实现 Plasticity 与 ZBrush 2022 的一次性 mesh 传输。

## 1. 目标

实现两个方向：

- Plasticity -> ZBrush：Python 从 Plasticity WebSocket 拉取 mesh，写 `.GoZ`，启动 ZBrush 导入脚本。
- ZBrush -> Plasticity：ZBrush 通过 GoZ 导出当前 Tool，Python 解析 `.GoZ`，上传到 Plasticity。

不做实时同步，不做 livelink。

## 2. GoB 关键机制

GoB 不是普通 `Zplugin` `.txt` 插件。它使用 GoZ 约定目录：

```text
%PUBLIC%/Pixologic/GoZApps/Blender/
%PUBLIC%/Pixologic/GoZBrush/
%PUBLIC%/Pixologic/GoZProjects/Default/
```

关键文件：

```text
GoZApps/<AppName>/GoZ_Info.txt
GoZApps/<AppName>/GoZ_Config.txt
GoZApps/<AppName>/GoZBrush.xpm
GoZBrush/GoZ_Application.txt
GoZBrush/GoZ_ProjectPath.txt
GoZBrush/GoZ_ObjectList.txt
GoZBrush/GoZ_Config.txt
GoZProjects/Default/<object>.GoZ
GoZProjects/Default/<object>.ztn
```

GoB 启动 ZBrush 的方式：

```python
Popen([zbrush.exe, GoB_Import.zsc], shell=True)
```

参考文件：

```text
gob/paths.py
gob/gob_export.py
gob/gob_import.py
gob/ZScripts/GoB_Import.txt
gob/ZScripts/GoB_Import.zsc
gob/Blender/GoZ_Info.txt
```

## 3. 新目录结构

项目内新增：

```text
src/plasticity_zbrush_bridge/goz_paths.py
src/plasticity_zbrush_bridge/goz_binary.py
src/plasticity_zbrush_bridge/goz_install.py
zbrush/PlasticityZBrushBridge_Import.txt
zbrush/PlasticityZBrushBridge_Import.zsc   # 后续由 ZBrush 编译或手工生成
zbrush/GoZApp/GoZ_Info.txt
zbrush/GoZApp/GoZ_Config.txt
zbrush/GoZApp/GoZBrush.xpm
```

保留现有 Plasticity WebSocket 协议代码：

```text
src/plasticity_zbrush_bridge/plasticity_protocol.py
```

## 4. CLI 设计

新增或调整命令：

```powershell
plasticity-zbrush-bridge install-goz-app
plasticity-zbrush-bridge import-from-plasticity-goz
plasticity-zbrush-bridge import-goz-to-plasticity
plasticity-zbrush-bridge parse-goz --path <file.GoZ>
```

`install-goz-app`：

1. 创建 `%PUBLIC%/Pixologic/GoZApps/PlasticityZBrushBridge/`。
2. 写 `GoZ_Info.txt`。
3. 写 `GoZ_Config.txt`，`PATH` 指向本项目 CLI 或 helper exe。
4. 写 `GoZBrush.xpm`，可先复用 GoB 的图标或放占位。
5. 写 `GoZBrush/GoZ_Application.txt` 为 `PlasticityZBrushBridge`。
6. 写 `GoZBrush/GoZ_ProjectPath.txt` 为 `%PUBLIC%/Pixologic/GoZProjects/Default/`。

`import-from-plasticity-goz`：

1. 从 Plasticity 拉取 visible mesh。
2. 写 `%PUBLIC%/Pixologic/GoZProjects/Default/<name>.GoZ`。
3. 写 `<name>.ztn`。
4. 写 `GoZBrush/GoZ_ObjectList.txt`，每行是不带扩展名的 object base path。
5. 启动：`ZBrush.exe zbrush/PlasticityZBrushBridge_Import.zsc`。

`import-goz-to-plasticity`：

1. 读取 `GoZBrush/GoZ_ObjectList.txt`。
2. 对每个路径补 `.GoZ`。
3. 解析 `.GoZ` mesh。
4. 调 `PUT_SOME_1` 上传 Plasticity。
5. 写 metadata 和日志。

## 5. GoZ 二进制范围

第一版只支持 mesh 基础字段，参考 GoB `gob_export.py` / `gob_import.py`。

必须写入：

```text
header: "GoZb 1.0 ZBrush GoZ Binary"
object name tag
vertices tag
faces tag
footer padding
```

必须解析：

```text
object name
vertices
faces
```

暂不做：

```text
UV
polypaint
mask
polygroups
textures
displacement
normal map
subdivision detail
```

面数据保持 GoB 格式：每面 4 个 uint32。三角面第 4 个值按 GoB/ZBrush 规则写三角标记；实现前必须用 GoB 代码和样例文件验证。

## 6. ZBrush 导入脚本

`PlasticityZBrushBridge_Import.txt` 参考 `GoB_Import.txt`，但只保留最小流程：

1. 定位 `%PUBLIC%/Pixologic/GoZBrush/GoZ_ObjectList.txt`。
2. 逐行读取 object base path。
3. 拼 `.GoZ` 路径。
4. 调 ZBrush GoZ 导入逻辑或使用 GoB 已验证的 `Tool:Import` GoZ 路径。
5. 导入完成后 `Transform:Fit`。

注意：ZBrush 可直接执行 `.zsc` 最稳定。`.txt` 只作为源码，最终需要生成/维护 `.zsc`。

## 7. ZBrush -> Plasticity

这部分有两种候选实现：

方案 A：复用 ZBrush 原生 GoZ 导出。

- 在 ZBrush 里把当前 GoZ application 设为 `PlasticityZBrushBridge`。
- 用户点 ZBrush 自带 `GoZ`。
- ZBrush 写 `.GoZ` 和 `GoZ_ObjectList.txt`。
- `GoZApps/PlasticityZBrushBridge/GoZ_Config.txt` 的 `PATH` 指向本项目 receiver/helper。
- helper 解析 `.GoZ` 并上传 Plasticity。

方案 B：自定义 ZScript 导出。

- ZScript 调 ZBrush 导出 GoZ 或 OBJ。
- Python 转换并上传。

优先做方案 A，因为这才接近用户期望的 GoZ 入口。

## 8. Metadata

继续使用：

```text
%PUBLIC%/Documents/PlasticityZBrushBridge/bridge_metadata.json
%PUBLIC%/Documents/PlasticityZBrushBridge/bridge.log
```

新增记录：

```json
{
  "goz_application": "PlasticityZBrushBridge",
  "goz_project_path": "C:/Users/Public/Pixologic/GoZProjects/Default/",
  "last_goz_object": ""
}
```

`plasticity_stable_id` 继续用于第二次发送时更新已有 Plasticity object。

## 9. 验证路径

最小验证：

```powershell
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-goz-app
```

文件验证：

```text
%PUBLIC%/Pixologic/GoZApps/PlasticityZBrushBridge/GoZ_Info.txt
%PUBLIC%/Pixologic/GoZApps/PlasticityZBrushBridge/GoZ_Config.txt
%PUBLIC%/Pixologic/GoZBrush/GoZ_Application.txt
%PUBLIC%/Pixologic/GoZBrush/GoZ_ProjectPath.txt
```

实机验证：

1. Plasticity 打开可见模型。
2. 运行 `import-from-plasticity-goz`。
3. ZBrush 自动打开或响应脚本。
4. ZBrush 出现 Plasticity mesh。
5. ZBrush 里点击 GoZ，当前应用选择 `PlasticityZBrushBridge`。
6. Python receiver/helper 收到 `.GoZ` 并上传 Plasticity。
7. 第二次发送更新同一 Plasticity object。

## 10. 风险

- `.GoZ` 是事实上的二进制协议，需要严格参考 GoB，不能凭空猜字段。
- `.zsc` 生成流程需要实机确认；如果不能自动编译，先直接复用 `.txt` 调试，再手工生成 `.zsc`。
- ZBrush 当前 GoZ app 注册可能依赖 `GoZ_Info.txt` 内容、图标和 installer 状态。
- Plasticity 端仍然只接收 tessellated mesh，不保留 CAD history。

## 11. 第一阶段任务清单

1. 实现 `goz_paths.py`：统一 GoZ 路径。
2. 实现 `install-goz-app`。
3. 从 GoB 抽取最小 `.GoZ` writer/reader 到 `goz_binary.py`。
4. 增加 `.GoZ` writer/reader 单元测试。
5. 写 `PlasticityZBrushBridge_Import.txt` 最小导入脚本。
6. 实机验证 `ZBrush.exe script` 启动方式。
7. 实现 `import-from-plasticity-goz`。
8. 再实现 ZBrush 原生 GoZ -> Plasticity receiver。