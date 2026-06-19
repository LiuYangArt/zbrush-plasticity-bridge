# ZBrush 2026 Python Bridge Design

## 1. 结论

新增一个 **ZBrush 2026 Python 旁路版本**，不影响现有 ZBrush 2022 ZScript/Rust DLL 稳定版。

当前稳定入口保持不变：

```text
zbrush/PlasticityZBrushBridge.txt
zbrush/PlasticityZBrushBridge_Import.txt
native/zbrush_bridge_dll/
```

2026 版建议新增目录：

```text
zbrush2026_python/
  plasticity_zbrush_bridge_2026.py
  README.md
```

核心定位：**Python 做 ZBrush 2026 UI 和 SubTool 编排，Rust 继续做性能敏感工作。**

## 2. 为什么继续复用 Rust

Rust 现有部分应该直接复用，原因：

- Rust DLL 已经实现 Plasticity 通信、refacet、axis conversion、GoZ 写入、metadata/results/log。
- `[FileExecute]` 是同步调用，比 ZBrush 2022 的 `[ShellExecute]` 固定约 5 秒返回延迟更适合按钮操作。
- 大 mesh 的 GoZ binary 写入、OBJ 解析、WebSocket 二进制处理，Rust 性能和错误边界更好。
- Python 2026 API 仍不是完整 mesh API，不能直接写 ZBrush 顶点/面；重活迁到 Python 没收益。

现有可复用 DLL export：

```text
pzb_import_from_plasticity
pzb_reimport_active_from_plasticity
pzb_refacet_from_plasticity
pzb_send_to_plasticity
pzb_record_imported_subtool
pzb_trace
pzb_ensure_bridge_dir
```

2026 Python 版首选调用方式：

```text
Python UI -> 调 Rust DLL -> Rust 写 GoZ/ObjectList/actions/results -> Python 执行 ZBrush 导入/删除/选择
```

## 3. 目标

- 用 Python 替代 ZScript 中难维护的 SubTool 扫描、字符串解析、CRLF 读取、分支控制。
- 保留 Rust 的 Plasticity/GoZ/metadata 核心能力。
- 尝试在 Python button callback 内稳定完成多 GoZ 导入，不再依赖 `ZScript:Load` 跳板。
- 保持 one-shot 传输：不做 livelink，不做后台常驻连接。

非目标：

- 不替换 ZBrush 2022 版。
- 不把 Rust 重写成 Python。
- 不假设 Python 能直接替换 ZBrush mesh 顶点。

## 4. 官方 API 判断

ZBrush 2026 Python API 是浅层接口，主要映射 ZScript 命令。

官方文档确认：

- ZBrush 2026 内置 Python 3.11.9。
- `zbrush.commands` 暴露大量 ZScript 对应命令。
- Tools 只有很有限的读取能力。
- vertex positions / normals / uvs 当前不可直接访问。
- mesh 处理仍应通过导入/导出文件间接完成。

因此导入仍是：

```text
Rust 写 GoZ/OBJ -> zbc.set_next_filename(path) -> zbc.press("Tool:Import")
```

## 5. 需要使用的 ZBrush Python API

### 5.1 插件 UI

```python
from zbrush import commands as zbc

zbc.add_palette(...)
zbc.add_subpalette(...)
zbc.add_button(...)
zbc.add_slider(...)
zbc.message_ok(...)
```

用途：创建独立 `Plasticity Bridge 2026` 面板，不覆盖 2022 ZPlugin。

### 5.2 SubTool 查询和选择

```python
zbc.get_subtool_count(index=-1) -> int
zbc.get_active_subtool_index() -> int
zbc.get_subtool_id(index=-1, subToolIndex=-1) -> int
zbc.get_subtool_folder_name(index=-1) -> str
zbc.get_subtool_folder_index(index=-1) -> int
zbc.get_active_tool_path() -> str
zbc.locate_subtool(id) -> int
zbc.locate_subtool_by_name(name) -> int
zbc.select_subtool(index) -> int
zbc.get_subtool_status(index=-1) -> int
zbc.set_subtool_status(index=-1, value=0) -> None
```

用途：扫描 `PZB_<stable_id>_` SubTool、恢复 active SubTool、只替换 changed/deleted stable_id。

### 5.3 Mesh 查询

```python
zbc.query_mesh3d(property, index=None) -> list[float]
zbc.get_polymesh3d_area() -> float
zbc.get_polymesh3d_volume() -> float
zbc.is_polymesh3d_solid() -> bool
```

`query_mesh3d` 可查：

- `0` 点数
- `1` 面数
- `2` bbox `(-x, -y, -z, +x, +y, +z)`
- `3` UV bbox
- `4-8` UV tile / 面积相关信息

用途：导入后验证 mesh 非空，写 `results/import_from_plasticity_2026.json`。不能直接改 mesh。

### 5.4 文件导入/导出

```python
zbc.set_next_filename(path)
zbc.press("Tool:Import")
zbc.press("Tool:Export")
```

用途：导入 Rust 写好的 GoZ，或导出 active SubTool 给 Rust 发送到 Plasticity。

## 6. 如何查 API

优先查官方 2026.1 文档：

```text
https://developers.maxon.net/docs/zbrush/py/2026_1_0/index.html
https://developers.maxon.net/docs/zbrush/py/2026_1_0/api/zbr_cmds_modeling.html
https://developers.maxon.net/docs/zbrush/py/2026_1_0/api/zbr_cmds_gui.html
https://developers.maxon.net/docs/zbrush/py/2026_1_0/api/zbr_cmds_system.html
```

站内搜索直接替换关键词：

```text
https://developers.maxon.net/docs/zbrush/py/2026_1_0/search.html?q=subtool&s=5.7.63.63
https://developers.maxon.net/docs/zbrush/py/2026_1_0/search.html?q=mesh&s=5.7.63.63
https://developers.maxon.net/docs/zbrush/py/2026_1_0/search.html?q=import&s=5.7.63.63
```

如果搜索页不好读，直接查 Sphinx 索引：

```text
https://developers.maxon.net/docs/zbrush/py/2026_1_0/searchindex.js
https://developers.maxon.net/docs/zbrush/py/2026_1_0/objects.inv
```

本地查法：

```powershell
@"
import urllib.request, re, json
url = "https://developers.maxon.net/docs/zbrush/py/2026_1_0/searchindex.js"
html = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})).read().decode("utf-8")
idx = json.loads(re.match(r"Search\.setIndex\((.*)\)$", html, re.S).group(1))
for term, docs in idx["terms"].items():
    if "subtool" in term or "mesh" in term:
        print(term, docs)
"@ | python -
```

## 7. 架构方案

### 7.1 Import From Plasticity

```text
Python button
  -> 扫描当前 ZBrush PZB stable_id 列表
  -> 调 pzb_import_from_plasticity(bridge_dir|server|quality|has_pzb|stable_ids)
  -> Rust 写 GoZ_ObjectList.txt、import_subtool_actions.txt、metadata、results
  -> Python 读取 action 文件，删除 changed/deleted 的旧 SubTool
  -> Python 循环读取 GoZ_ObjectList.txt 并 Tool:Import
  -> Python 记录 imported stable_id -> SubTool ID
  -> Python 用 query_mesh3d 写导入验证结果
```

### 7.2 Reimport Active

```text
Python button
  -> 读取 active SubTool 名称中的 PZB stable_id
  -> 调 pzb_reimport_active_from_plasticity
  -> 删除旧 active 或同 stable_id SubTool
  -> 导入 Rust 写的新 GoZ
```

### 7.3 Send To Plasticity

```text
Python button
  -> zbc.set_next_filename(zbrush_to_plasticity.obj)
  -> zbc.press("Tool:Export")
  -> 调 pzb_send_to_plasticity(bridge_dir|server)
```

保留 Rust 解析 OBJ 和上传 Plasticity。

## 8. 与现有版本隔离

必须新增独立安装命令：

```text
install-zplugin-2026-python
```

不得修改：

```text
C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64/PlasticityZBrushBridge.txt
```

不得改变现有默认命令行为：

```powershell
python -m plasticity_zbrush_bridge install-zplugin
```

2026 Python 插件必须使用独立面板名、独立安装目标、独立验证结果文件，例如：

```text
results/import_from_plasticity_2026.json
results/send_to_plasticity_2026.json
```

## 9. 待实机验证

1. Python `add_button` callback 内连续 `Tool:Import` 多个 GoZ 是否稳定。
2. `Tool:Import` 是否总是新建 SubTool，还是能替换 active SubTool。
3. Python 是否能可靠触发 `Tool:SubTool:Delete` 和确认。
4. `get_subtool_id()` 在导入、删除、folder 移动后是否稳定。
5. `locate_subtool_by_name()` 对重复名如何处理。
6. Python plugin 自动加载路径：`PYTHONPATH/init.py` 还是 `ZBRUSH_PLUGIN_PATH/*.py` 更适合发布。

## 10. 验证标准

自动验证：

```powershell
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src zbrush2026_python
.\.venv\Scripts\python -m unittest discover -s tests -v
```

实机验证：

1. 不安装/不覆盖 2022 ZScript 插件。
2. ZBrush 2026 加载 Python 插件后出现独立面板。
3. 多个 Plasticity visible mesh 点击 import 后全部成为 SubTool。
4. 第二次 import 只处理 changed/deleted/missing stable_id。
5. `results/import_from_plasticity_2026.json` 记录 stable_id、SubTool index、点数、面数、bbox。
6. 现有 ZBrush 2022 插件 reload 后仍正常工作。

## 11. 风险

- Python API 仍 GUI-centric，不是完整 DCC mesh API。
- 原位替换 mesh 未确认，可能仍只能删除旧 SubTool 再导入新 SubTool。
- 如果 Python callback 内多 GoZ import 仍不稳定，需要保留独立 import script/分步 import。
- Rust DLL 在 ZBrush 2026 下的 `[FileExecute]` 兼容性需要实机验证。
