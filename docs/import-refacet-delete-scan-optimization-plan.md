# Import / Refacet SubTool 删除扫描优化方案

## 背景

当前 ZBrush 2022 侧导入替换流程可用，但在 Plasticity 对象较多时会明显刷新 SubTool UI。
原因主要是 `delete_stable_ids` 删除路径会对每个 stable id 单独全量扫描 SubTool。

## 现状

### 普通 Import From Plasticity

1. 主插件调用 `PZBCollectStableIDs`。
2. ZScript 逐个 `SubToolSelect` 扫描当前所有 SubTool，收集 `PZB_<stable_id>_`。
3. Rust 根据 Plasticity 当前结果和 ZBrush stable id 列表生成增量计划。
4. Rust 写：
   - `results/import_incremental_plan.json`
   - `results/import_subtool_actions.txt`
   - `GoZ_ObjectList.txt`
5. 独立 import 脚本先删除旧 SubTool，再导入新的 GoZ。

### 当前性能问题

`delete_stable_ids` 模式下，import 脚本会对每个 stable id 调用一次 `PZBDeleteSubToolsByStableID`：

```text
changed id A -> 扫一遍全部 SubTool
changed id B -> 再扫一遍全部 SubTool
changed id C -> 再扫一遍全部 SubTool
```

N 个当前 SubTool、M 个 changed/deleted/refacet target 时，删除扫描接近 `O(M × N)`。
历史重复残留会让扫描次数更多。

### Refacet 路径说明

Refacet 复用 import replacement path，但 action mode 不完全相同：

- `Refacet Active` 在只替换当前 SubTool 时，可能写 `delete_subtool_ids`，继续走现有 ID 删除路径。
- `Refacet All` 或按 stable id 替换时，写 `delete_stable_ids`，应纳入本次优化。

因此本方案第一阶段只优化 `delete_stable_ids` 和 `delete_old_plasticity`，不改变 `delete_subtool_ids` 语义。

## 目标

把“按 stable id 多次扫全量 SubTool”改为：

```text
读取 delete target stable id 集合
单次扫描当前 SubTool
  当前 SubTool 名称是 PZB_<id>_ 且 id 在目标集合中 -> 记录 index
按 index 倒序统一删除
导入 changed/refacet 的新 GoZ
```

目标复杂度：`O(N) 扫描 + O(K) 倒序删除`。

## 适用范围

必须覆盖：

- 普通增量 import：Plasticity 中修改了部分模型。
- delete-only import：Plasticity 中删除了部分模型。
- quality 变更后的整体刷新。
- Auto Refacet import。
- `Refacet All`。
- 使用 `delete_stable_ids` 的 refacet/import 路径。

保留但不作为本轮重点：

- `delete_subtool_ids`：例如部分 `Refacet Active` 场景。

## 非目标

- 不改 Plasticity 协议。
- 不改 GoZ 文件格式。
- 不依赖 ZBrush 2022 未验证的新命令。
- 不按 folder 名无脑删除非 PZB 用户内容。
- 不改变 `delete_subtool_ids` 的现有行为。

## 推荐方案

### 1. 保留 Rust 增量计划

Rust 继续负责判断：

- `added`
- `changed`
- `unchanged`
- `deleted`
- `import_count`

并继续写现有文件：

```text
results/import_incremental_plan.json
results/import_subtool_actions.txt
GoZ_ObjectList.txt
```

`import_subtool_actions.txt` 格式不变：

```text
delete_stable_ids
12
34
56
```

### 2. 新增 stable id set 单次扫描删除路径

新增或替换当前 per-id 删除逻辑，建议命名：

```text
PZBDeleteSubToolsByStableIDSet
```

行为：

1. 读取 `results/import_subtool_actions.txt`。
2. 若 mode 是 `delete_stable_ids`，读取后续 stable id。
3. 组装匹配字符串：

```text
,12,34,56,
```

4. 单次扫描当前所有 SubTool。
5. 对每个 SubTool：
   - 获取当前 SubTool 名称。
   - 只处理名称以 `PZB_` 开头的 SubTool。
   - 从 `PZB_<stable_id>_...` 解析 stable id。
   - 用 `,<stable_id>,` 判断是否在 target set 内。
   - 命中则记录当前 index。
6. 扫描结束后，按 index 倒序删除所有命中项。

### 3. 删除顺序

主方案：**记录 index，倒序删除**。

原因：

- 项目复盘已记录：`SubToolGetID` / `SubToolLocate` 作为删除 key 在 GoZ/folder 操作后不可靠。
- 倒序删除能避免 index 位移导致漏删。
- 不在扫描阶段边扫边删，减少刷新和漏删风险。

`SubToolGetID + SubToolLocate` 不作为优先方案，只保留给现有 `delete_subtool_ids` 路径。

### 4. 优化 full refresh 删除

`delete_old_plasticity` 仍保留，用于：

- Plasticity 文件切换。
- metadata 明显不可信。
- 后续强制全量刷新按钮。

但 full refresh 删除条件必须改为：

```text
只删除名称以 PZB_ 开头的 SubTool
```

不要因为 SubTool 位于 `Plasticity` folder 就删除，避免误删用户手动内容。

### 5. Quality / Auto Refacet 特化

quality 或 refacet 参数变更时，通常所有已有 PZB 对象都会变成 changed。

第一阶段先优化 import 脚本删除扫描，风险最低。
第二阶段再考虑减少主按钮 `PZBCollectStableIDs` 扫描，但需要继续保证能发现 ZBrush 场景缺失对象。

## 风险点

### 1. ZScript 字符串集合匹配

必须使用 `,id,` 包裹，避免 `12` 误匹配 `112`。

```text
target_ids = ",12,34,56,"
needle = ",34,"
```

### 2. stable id 解析

只接受名称前缀：

```text
PZB_<stable_id>_
```

不能用 folder 作为删除依据。

### 3. 重复残留

如果历史 bug 留下多个相同 `PZB_<stable_id>_`，单次扫描必须全部记录并删除。

### 4. delete_subtool_ids 不要误改

`delete_subtool_ids` 仍使用现有 ID 删除逻辑。
本轮不要把它混入 stable-id set 删除，否则可能影响 `Refacet Active`。

## 验证

自动验证：

```powershell
cargo fmt --manifest-path native/zbrush_bridge_dll/Cargo.toml --check
cargo test --manifest-path native/zbrush_bridge_dll/Cargo.toml
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

手动验证：

1. Plasticity 中准备 6 个 visible mesh，导入到 ZBrush。
2. 修改其中 2-3 个对象，点击 `Import From Plasticity`，确认 changed 被替换、unchanged 保留。
3. 删除 Plasticity 中 1 个对象，再 import，确认旧 SubTool 被删除且不报空 GoZ。
4. 改 quality，整体 import，确认全部 PZB 被替换。
5. 执行使用 `delete_stable_ids` 的 refacet/import 路径，确认批量删除正常。
6. 执行 `Refacet Active`，确认 `delete_subtool_ids` 路径未退化。
7. 在 `Plasticity` folder 下放一个非 `PZB_` 用户 SubTool，确认 full refresh 不删除它。
8. 制造重复 `PZB_<same_id>_`，确认一次扫描全部删除。
9. 查看 `bridge.log`，确认删除阶段日志体现 single-pass scan，而不是每个 stable id 单独全量扫描。

建议新增日志：

```text
delete_stable_set_start target_count=<M> subtool_count=<N>
delete_stable_set_match id=<id> index=<index> name=<name>
delete_stable_set_done matched=<K> deleted=<D>
```

## 预期收益

当前：

```text
O(M × N) SubToolSelect 扫描
```

优化后：

```text
O(N) 扫描 + O(K) 倒序删除
```

6+ 个 Plasticity SubTool 执行整体 reimport / refacet all 时，SubTool UI 刷新次数应明显减少。
