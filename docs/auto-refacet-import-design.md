# Auto Refacet Import 设计

## 目标

给 ZScript 版本增加 `Auto Refacet` 开关。

开启后：

- `Import From Plasticity` 使用 Refacet 面板当前参数导入，而不是使用 `Quality` 预设。
- `Reimport Active` 也使用 Refacet 面板当前参数。
- 更新已有 Plasticity 对象时，仍走现有删除旧 SubTool 再导入新 GoZ 的流程，避免重复堆模型。

关闭后：

- 保持当前行为不变。
- `Import From Plasticity` / `Reimport Active` 继续使用 `Quality` 预设。

## 非目标

- 不做 live link。
- 不改变 GoZ import script 的基本导入方式。
- 不新增独立 auto-refacet 状态文件。
- 不保留旧 refacet state 的兼容迁移逻辑；版本不匹配就删除/重建。

## 当前基础

现有流程已经具备大部分能力：

- ZScript 已有 Refacet 参数 UI 和 `PZBBuildRefacetArgs`。
- Rust DLL 已有 `pzb_refacet_from_plasticity`，能按 Refacet 参数请求 Plasticity 并写 GoZ artifacts。
- 普通导入已有增量计划、删除旧 SubTool、写 `GoZ_ObjectList.txt`、加载 `PlasticityZBrushBridge_Import.txt` 的流程。
- `Reimport Active` 已能定位 active PZB SubTool 的 stable ID 和 ZBrush SubTool ID。

## 推荐实现

### 1. 状态合并

把 `Auto Refacet` 放进现有 `PZBRefacetState`。

建议升级：

- `PZBRefacetState` 从 20 扩到 21。
- `PZBRefacetStateVersion` 从 `2` 升到 `3`。
- 新增字段：
  - `PZBRefacetState(20) = pzbAutoRefacet`

加载规则：

- version == 3：正常加载。
- version != 3：直接清掉旧 state，重建默认值。
- 不做旧版本字段补齐。

默认值：

- `pzbAutoRefacet = 0`

### 2. ZScript UI

在主面板或 Refacet 子面板增加：

- `Auto Refacet` switch

放在主面板 `Reimport Active` 下方，避免挤占 `Refacet` 子面板参数布局。

规则：

- 每个控件后保留 `[PD]`。
- switch callback 只更新 `pzbAutoRefacet` 并调用 `PZBSaveRefacetState`。
- 初始化后 `PZBApplyRefacetStateToUI` 里同步 `ISet`。
- 末尾加 `IEnable`。

### 3. Import From Plasticity 分支

按钮逻辑：

```text
if Auto Refacet off:
    调 pzb_import_from_plasticity(...quality...)
else:
    收集当前 ZBrush PZB stable IDs
    构造 refacet 参数
    调新的 refacet import 入口
    加载 import script
```

推荐新增 Rust DLL 入口：

- `pzb_import_from_plasticity_auto_refacet`

输入建议：

```text
bridge_dir|server|zbrushStableIDs|refacet options...|hasPlasticitySubTools
```

不要复用 `quality` 字段，避免参数语义混乱。

### 4. Reimport Active 分支

按钮逻辑：

```text
if Auto Refacet off:
    调 pzb_reimport_active_from_plasticity(...quality...)
else:
    获取 active stable ID + active SubTool ID
    构造 refacet 参数，target ids 只传当前 stable ID
    调 pzb_refacet_from_plasticity 或新 active 专用入口
    加载 import script
```

这里可以直接复用现有 `pzb_refacet_from_plasticity`，因为它已经支持 `active_subtool_id`，成功后会写 `delete_subtool_ids`。

### 5. Rust 侧

最小改法：

- 新增 `pzb_import_from_plasticity_auto_refacet`。
- 内部复用普通 import 的增量逻辑。
- mesh 获取改为使用传入的 `RefacetOptions`，而不是 `quality_refacet_options(quality)`。

注意：

- 不能破坏 `pzb_import_from_plasticity` 原行为。
- result 文件可继续写 `import_from_plasticity_native.json`，但建议增加字段：
  - `auto_refacet: true`
  - `refacet_options: ...`

## 验证

最小验证：

```powershell
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

实机验证：

1. Reload：`C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`
2. Auto Refacet 关闭：普通 import 行为不变。
3. Auto Refacet 开启：修改 Refacet 参数后 import，导入 mesh 随参数变化。
4. 修改 Plasticity 已有对象后 import，只替换对应旧 SubTool，不重复堆叠。
5. Reimport Active 开启 Auto Refacet 后只替换 active SubTool。

## 风险

- ZBrush 2022 UI 容易控件重叠，新增 switch 必须遵守 `[PD]` 和 `.9` 宽度规则。
- Refacet 参数过密可能导致 Plasticity websocket 或 ZBrush 导入慢；失败信息必须继续写 `bridge.log` 和 `results/*.json`。
- State version 升级会重置用户旧 Refacet 参数，这是预期行为。
