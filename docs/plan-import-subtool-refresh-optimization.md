# 计划：优化 Plasticity → ZBrush 导入时的 SubTool 刷新

> Handoff 实施文档。执行者不需要理解全部历史背景，按本文档逐步实施即可。
> 代码实现请走 `codex-implement` skill（见仓库 `CLAUDE.md`）。fable 负责审 diff + 跑验收。

---

## 0. 一句话目标

从 Plasticity 更新（尤其是单个物体）到 ZBrush 时，**不再逐个 `SubToolSelect` 遍历全部 SubTool**（那会造成明显的闪屏/"刷一遍"），改为**按 SubTool ID 精确定位删除**；同时修复"复制 SubTool 后 ID 重复导致删不干净/删错"的隐患。

---

## 1. 背景：当前实现（只读，勿改思路前先看懂）

导入运行时的**生产路径是 Rust DLL + ZScript**（Python CLI 只是开发/回退路径，本次不动 Python）。

三个入口按钮都在 [zbrush/PlasticityZBrushBridge.txt](../zbrush/PlasticityZBrushBridge.txt)：
- **Import From Plasticity**（约 602 行）→ DLL `pzb_import_from_plasticity` / `..._auto_refacet`
- **Reimport Active**（约 661 行）→ DLL `pzb_reimport_active_from_plasticity` / `pzb_refacet_from_plasticity`

DLL 干完活后，ZScript 主脚本 `[ZScript:Load]` 加载 [zbrush/PlasticityZBrushBridge_Import.txt](../zbrush/PlasticityZBrushBridge_Import.txt) 执行真正的 SubTool 增删。

### 1.1 DLL 侧写下的"删除指令文件"

DLL 把要删除的目标写进
`%PUBLIC%\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\results\import_subtool_actions.txt`
文件第一行是 **mode**，后续每行一个 ID。写入函数：`write_import_subtool_actions`（[native/zbrush_bridge_dll/src/lib.rs:2061](../native/zbrush_bridge_dll/src/lib.rs#L2061)）。

现有 4 种 mode：

| mode | 谁写 | 后续行内容 | ZScript 删除实现 | 是否全量扫描 |
|---|---|---|---|---|
| `delete_old_plasticity` | 全量刷新分支（切换 Plasticity 文件时） | 无 | 遍历所有 SubTool，逐个 `SubToolSelect` 删掉所有 `PZB_` | **是** |
| `delete_stable_ids` | 增量导入 | Plasticity **stable_id** 列表 | 遍历所有 SubTool，逐个 `SubToolSelect` 读名字解析 stable_id 匹配 | **是** |
| `delete_subtool_ids` | Reimport Active / 单体 refacet | ZBrush **SubTool ID** 列表 | `SubToolLocate(id)` 直接定位删除（**只删第一个匹配**） | 否 |
| `none` | 无需删除 | 无 | 不删 | 否 |

### 1.2 关键数据：DLL 已持久化 stable_id → SubTool ID 映射

`bridge_metadata.json` 的 `import_objects[]`（结构体 `ImportedObjectMetadata`，[lib.rs:81](../native/zbrush_bridge_dll/src/lib.rs#L81)）每项含：
- `stable_id: u32`（Plasticity 物体身份）
- `zbrush_subtool_id: u64`（ZBrush 里的 SubTool ID，导入后由 ZScript 调 `pzb_record_imported_subtool` 回填，见 [lib.rs:2106](../native/zbrush_bridge_dll/src/lib.rs#L2106)）

**即：DLL 完全知道"每个 Plasticity 物体对应哪个 ZBrush SubTool ID"**。这正是本次优化的基础——删除不需要靠 ZScript 全量扫名字，DLL 直接给出 SubTool ID 列表即可。

### 1.3 增量计划与 force-replace

`import_from_plasticity_with_options`（[lib.rs:762](../native/zbrush_bridge_dll/src/lib.rs#L762)）：
- `plasticity_file_changed`（[lib.rs:799](../native/zbrush_bridge_dll/src/lib.rs#L799)）= 场景里已有 PZB SubTool **且** 当前 Plasticity 文件名与上次不同。
- `force_replace_all_existing_plasticity`（[lib.rs:897](../native/zbrush_bridge_dll/src/lib.rs#L897)）= `has_zbrush_plasticity_subtools && plasticity_file_changed` → 走 `delete_old_plasticity`（全删重导）。
- 否则走增量：`delete_stable_ids` = `changed + deleted` 的 stable_id（[lib.rs:921-939](../native/zbrush_bridge_dll/src/lib.rs#L921-L939)）。

---

## 2. 根因（为什么会"刷一遍"）

单个物体更新（同一 Plasticity 文件内编辑一个物体）时：
1. `plasticity_file_changed = false` → 走增量 → mode `delete_stable_ids`。
2. ZScript `PZBDeleteSubToolsByStableIDSet`（[Import.txt:185](../zbrush/PlasticityZBrushBridge_Import.txt#L185)）**遍历全部 SubTool、逐个 `SubToolSelect`** 去找那一个要删的 → 每次 `SubToolSelect` 触发重绘 → N 个 SubTool 就闪 N 次。
3. 切换 Plasticity 文件时更糟，走 `delete_old_plasticity`（[Import.txt:139](../zbrush/PlasticityZBrushBridge_Import.txt#L139)）同样全量扫。

此外还有一处**独立的**全量扫描：主脚本 `PZBCollectStableIDs`（[PlasticityZBrushBridge.txt:245](../zbrush/PlasticityZBrushBridge.txt#L245)）在调用 DLL **之前**也逐个 `SubToolSelect` 收集场景里的 stable_id。本次**不改它**（DLL 需要这份"当前场景有哪些 Plasticity 物体"的信息来算增量），但要知道它的存在——优化后仍会有这一趟扫描，只是删除阶段的那趟消失了。

---

## 3. 已知正确性隐患：SubTool ID 可重复

官方命令参考明确：`SubToolGetID` / `ToolGetSubToolID` 返回的 ID **"duplicates of meshes have the same ID"**——ID 是按 **mesh 身份**走的，不是按槽位。**用户在 ZBrush 里 Duplicate/Clone 一个 PZB SubTool，副本会带完全相同的 ID**，而 `SubToolLocate(id)` **只返回第一个匹配**。

后果：
- 现有 `delete_subtool_ids`（Reimport Active）只 `SubToolLocate` 一次删一个 → 若存在副本，删掉一个、重导一个，**另一个副本变孤儿残留**，反复操作会累积、甚至删错。**这是当前已存在的 bug。**
- 本次要新增的"增量按 SubTool ID 删除"若照搬单次 locate，会把旧的 `delete_stable_ids`"删除所有同名副本"语义悄悄退化成"只删第一个"——必须避免。

**统一对策：所有按 SubTool ID 的删除都用"locate 循环"——反复 `SubToolLocate(id)` 直到返回 -1，逐个删除。** 这样：
- 消除全量 `SubToolSelect` 扫描（性能/闪屏）；
- 保持"同一物体的所有副本一起被替换"的既有语义（正确性）；
- 顺带修掉 Reimport Active 的孤儿残留 bug。

---

## 4. 实施方案（三项优化，围绕同一个统一设计）

> 统一设计：**让 DLL 始终以"要删除的 ZBrush SubTool ID 列表"下达删除指令（mode `delete_subtool_ids`），ZScript 用 locate 循环执行**。原来的 `delete_stable_ids` / `delete_old_plasticity` 全量扫描路径退居为"映射缺失时的安全回退"。

### ✅ 优化 1（P0，核心）：增量删除改为按 SubTool ID + locate 循环

**DLL 改动** —— `import_from_plasticity_with_options`，非 force-replace 分支（[lib.rs:921-939](../native/zbrush_bridge_dll/src/lib.rs#L921-L939)）：

当前逻辑（伪代码）：
```
delete_stable_ids = changed.chain(deleted)          // stable_id 列表
action_mode = force ? "delete_old_plasticity"
            : delete_stable_ids.is_empty() ? "none"
            : "delete_stable_ids"
write_import_subtool_actions(action_mode, delete_stable_ids)
```

改为：
```
// 收集要删除的 stable_id（changed + deleted）
targets_stable = changed.chain(deleted).collect()

if targets_stable.is_empty() {
    write_import_subtool_actions("none", &[] as &[u64])
} else {
    // 用 previous_import_objects（本文件 1.3 提到，已按场景 stable_id 过滤）
    // 把每个 stable_id 映射成 zbrush_subtool_id
    subtool_ids = targets_stable
        .map(|sid| previous_import_objects.find(sid).map(|o| o.zbrush_subtool_id))
    if subtool_ids 全部存在且都 > 0 {
        write_import_subtool_actions("delete_subtool_ids", &subtool_ids)   // 快路径
    } else {
        // 有任一映射缺失（如旧 metadata / 首次升级）→ 回退到旧全量扫描，保证不漏删
        write_import_subtool_actions("delete_stable_ids", &targets_stable)
    }
}
```

要点：
- `previous_import_objects` 已在 [lib.rs:802-829](../native/zbrush_bridge_dll/src/lib.rs#L802-L829) 计算好（可能是按场景 stable_id 过滤后的切片）。用它查映射。
- **回退分支必须保留**：任一 stable_id 找不到 `zbrush_subtool_id`（或为 0）就整批回退到 `delete_stable_ids`。宁可慢一次也不能漏删。
- 日志（`append_log`）记录走了哪条路径及 subtool_id 列表，便于排查。

**ZScript 改动** —— `PZBDeleteSubToolByID`（[Import.txt:270-292](../zbrush/PlasticityZBrushBridge_Import.txt#L270-L292)）改成 locate 循环：

当前是单次 `SubToolLocate` + 删一个。改为：
```
[RoutineDef,PZBDeleteSubToolByID,
    [VarSet,pzbDeleteSubToolResult,0]
    [If,[IGet,"Transform:Edit"] == 1,
        [Loop, maxObjects,                                   // 上限护栏，避免死循环
            [VarSet,idx,[SubToolLocate,pzbDeleteSubToolID]]
            [If,idx == -1,[LoopExit]]                        // 没有更多匹配 → 结束
            [SubToolSelect,idx]
            [VarSet,before,[SubToolGetCount]]
            [IKeyPress,'3',[IPress,"Tool:SubTool:Delete"]]   // '3' = 跳过确认弹窗（沿用现有写法）
            [Delay,0.15]
            [VarSet,after,[SubToolGetCount]]
            [If,after < before,
                [VarSet,pzbDeleteSubToolResult,[Val,pzbDeleteSubToolResult + 1]]
            ,
                [LoopExit]                                   // 计数没降 = 删除失败，止损退出，勿死循环
            ]
        ]
    ]
,pzbDeleteSubToolID,pzbDeleteSubToolResult]
```
- 保留原有的 trace 日志调用风格（`FileExecute rustDllPath "pzb_trace" ...`）。
- `mode 3`（`delete_subtool_ids`）的调度循环 `PZBApplyImportDeleteActions`（[Import.txt:305-328](../zbrush/PlasticityZBrushBridge_Import.txt#L305-L328)）**无需改**，它已按行读 ID 调 `PZBDeleteSubToolByID`；改进后每个 ID 会删掉所有副本。

### ✅ 优化 2（P1）：force-replace（切换 Plasticity 文件）也走 ID 删除，不再全量扫名字

**目的**：切换文件时全删重导本身是**必要且安全**的（旧文件的 stable_id 不可跨文件信任），所以**不放宽触发条件**；但"删除动作"仍可从"遍历全部 SubTool 删所有 `PZB_`"升级为"按已记录的 SubTool ID 精确删除"，消除这一路径的全量扫描。

**DLL 改动** —— force-replace 分支（[lib.rs:897-914 + 932-939](../native/zbrush_bridge_dll/src/lib.rs#L897-L939)）：

force-replace 时要删除的是**上次导入的全部 PZB SubTool**。它们的 SubTool ID 就是 `previous_metadata.import_objects[*].zbrush_subtool_id`（注意：这里用**未按当前场景过滤的完整** `previous_metadata.import_objects`，因为要删掉旧文件遗留的全部）。逻辑：
```
if force_replace_all_existing_plasticity {
    all_old_ids = previous_metadata.import_objects
                    .map(|o| o.zbrush_subtool_id)
                    .filter(|id| *id > 0)
    if all_old_ids 非空 且 覆盖了全部 import_objects（无缺失映射） {
        write_import_subtool_actions("delete_subtool_ids", &all_old_ids)
    } else {
        write_import_subtool_actions("delete_old_plasticity", &[] as &[u64])  // 回退：老的全量按前缀删
    }
}
```
- 同样**保留 `delete_old_plasticity` 作为回退**：只要有任一旧 SubTool 缺 `zbrush_subtool_id`，就退回按 `PZB_` 前缀全量删，确保旧文件残留不会漏删。
- `delete_old_plasticity` 的 ZScript 实现（`PZBDeleteExistingPlasticitySubTools`）**保留不动**，仅作回退。

> 说明：本项**不改** `force_replace` 的判定条件（不放宽）。曾考虑放宽到"版本级"，但跨文件复用 stable_id 有碰撞风险，放宽不安全，故不做。

### ✅ 优化 3（P2）：文件夹归位只处理"确实在 Plasticity 文件夹外"的 SubTool

**现状**：`PZBMoveImportedSubToolsIntoFolder`（[Import.txt:371-391](../zbrush/PlasticityZBrushBridge_Import.txt#L371-L391)）只遍历 `PZBImportedSubToolIDs`（本次导入的，通常很少），且每个都先经 `PZBNeedsPlasticityFolder` 判断——**已经是有护栏的、非全量的**。因此这里**收益有限**，属于锦上添花。

**唯一要做的小改**：确认 `PZBNeedsPlasticityFolder`（[Import.txt:332-342](../zbrush/PlasticityZBrushBridge_Import.txt#L332-L342)）对"删旧+重导"产生的新 SubTool 判定正确——新导入的 SubTool 落在工具末尾、不在 Plasticity 文件夹内，`PZBNeedsPlasticityFolder` 应返回 1 并归位。**只需人工验证行为正确，无代码改动**；若验证发现新 SubTool 未被正确归位，才在此路由补修（把问题记录到 [docs/postmortem-zplugin-ui-layout.md](postmortem-zplugin-ui-layout.md) 或本文件末尾）。

> 若实施时间有限，优化 3 可跳过，不影响 1、2 的价值。

---

## 5. 约束与注意事项（务必遵守）

- **ZBrush 2022 兼容**：只用 [docs/zbrush-examples/ZScriptCommandsList.txt](zbrush-examples/ZScriptCommandsList.txt) 里存在的命令，勿用新版命令。
- **不写死绝对路径**：ZScript 里 bridge 目录一律用 `PZBResolveBridgePaths` 解析出的 `bridgeDir`；DLL 里用传入的 `bridge_dir`。
- **不吞异常**：Rust 侧 `?` 传播 + `append_log` 补上下文；ZScript 侧保留 `pzb_trace` 日志。
- **删除弹窗**：沿用现有 `[IKeyPress,'3',[IPress,"Tool:SubTool:Delete"]]` 跳过确认的写法。
- **死循环护栏**：locate 循环必须有退出条件（`SubToolLocate == -1` 或 `SubToolGetCount` 未下降即 `LoopExit`），并受 `maxObjects`（128）上限约束。
- **文件格式向后兼容**：`import_subtool_actions.txt` 首行 mode + 每行一个数字的格式不变，只是复用已有的 `delete_subtool_ids` mode，无需改文件解析器。
- **回退优先于快路径**：优化 1、2 的映射缺失回退分支不可省——保证正确性永远高于性能。
- **改完 ZScript 必须重编译/重载**：修改 `.txt` 后需在 ZBrush 2022 里重新生成 `.zsc`，并在回复中提示用户：
  需要 reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`
- **DLL 若被占用**：若复制/编译 DLL 时报 WinError 32 / file is being used，**立即停止**并让用户关闭 ZBrush，勿反复重试。

---

## 6. 涉及文件清单

| 文件 | 改动 | 对应优化 |
|---|---|---|
| [native/zbrush_bridge_dll/src/lib.rs](../native/zbrush_bridge_dll/src/lib.rs) | 增量分支写 `delete_subtool_ids`（映射查表 + 回退）；force-replace 分支写 `delete_subtool_ids`（回退 `delete_old_plasticity`）；加日志 | 1、2 |
| [zbrush/PlasticityZBrushBridge_Import.txt](../zbrush/PlasticityZBrushBridge_Import.txt) | `PZBDeleteSubToolByID` 改 locate 循环 | 1、2、（3 验证） |
| `PlasticityZBrushBridge_Import.zsc` | 由上面 `.txt` 在 ZBrush 2022 重新编译生成 | — |

> Python (`src/plasticity_zbrush_bridge/`) 本次**不改**。

---

## 7. 验收标准（fable 审查时逐条核对）

### 7.1 Rust 单元测试（`cargo test`）
现有测试在 [lib.rs 约 2800+ 行](../native/zbrush_bridge_dll/src/lib.rs#L3037)（`write_import_subtool_actions` 相关）。**新增/调整**：
1. **增量映射命中 → 写 `delete_subtool_ids`**：构造 `previous_import_objects` 含 `stable_id→zbrush_subtool_id` 映射，changed 集合有值，断言 `import_subtool_actions.txt` 首行 = `delete_subtool_ids`，后续行 = 对应的 subtool_id（**不是** stable_id）。
2. **增量映射缺失 → 回退 `delete_stable_ids`**：某 changed 的 stable_id 无 `zbrush_subtool_id`（或为 0），断言首行回退为 `delete_stable_ids`，后续行 = stable_id。
3. **force-replace 映射齐全 → `delete_subtool_ids`**：断言写入全部旧 subtool_id。
4. **force-replace 映射缺失 → 回退 `delete_old_plasticity`**。
5. 保留并跑通现有的 `import_actions_can_explicitly_skip_delete_when_no_ids_exist` 等测试。

运行：
```powershell
cd native\zbrush_bridge_dll
cargo test
```
全绿。

### 7.2 ZBrush 端人工/半自动验收（关键）
在 ZBrush 2022 + Plasticity 实测，通过 `bridge.log` / `pzb_trace` 日志核对：

1. **单物体更新不闪全场**：场景已有 ≥5 个 PZB SubTool，在 Plasticity 编辑其中 1 个后 Import From Plasticity。
   - 预期日志：`delete_actions mode=delete_subtool_ids`，`delete_subtool_id match ...` 只出现该物体。
   - 预期现象：不再逐个 SubTool 闪过；只有目标 SubTool 被替换，其余不动。
2. **副本一起替换（正确性）**：导入一个 PZB SubTool 后，在 ZBrush 里 Duplicate 它（得到同 ID 副本），再 Reimport Active / 更新该物体。
   - 预期：**两个副本都被删除**并替换为新网格，**无孤儿残留**（`SubToolGetCount` 前后一致或按预期减少，日志无 `..._failed_no_count_change` 反复出现）。
3. **切换 Plasticity 文件仍全量替换且正确**：打开另一个 Plasticity 文件后 Import。
   - 预期日志：`delete_subtool_ids`（映射齐全）或回退 `delete_old_plasticity`；旧文件的 PZB SubTool 全部清除，新文件物体正确导入。
4. **首次升级/无映射回退**：删除或清空 `bridge_metadata.json` 的 `zbrush_subtool_id` 后触发增量导入。
   - 预期：日志显示回退 `delete_stable_ids`，功能正确（不漏删）。
5. **新导入 SubTool 正确归入 Plasticity 文件夹**（对应优化 3 的验证点）。

### 7.3 回归
- Reimport Active、Auto Refacet、send-to-plasticity 行为不变。
- `Import From Plasticity` 在"无变化"时仍提示 `No changed Plasticity meshes`。

---

## 8. 实施顺序建议
1. 先做 **DLL 优化 1**（含单测 7.1.1 / 7.1.2）→ `cargo test` 绿。
2. 再做 **ZScript `PZBDeleteSubToolByID` locate 循环** → 重编 `.zsc`。
3. ZBrush 实测 7.2.1 / 7.2.2。
4. 做 **DLL 优化 2**（含单测 7.1.3 / 7.1.4）→ 实测 7.2.3 / 7.2.4。
5. **优化 3** 仅做行为验证（7.2.5），必要时才补代码。
6. 全量回归 7.3；提示用户 reload ZScript。

---

## 9. 风险与回退
- 若快路径出现漏删/删错，**第一手段是确认回退分支是否被正确触发**（查日志 mode），而非直接改判定。
- `.zsc` 编译后若行为异常，可临时让主脚本加载 `.txt` 版本对比（[PlasticityZBrushBridge.txt:68-72](../zbrush/PlasticityZBrushBridge.txt#L68-L72) 已有 `.txt` 回退逻辑）。
- 保留所有旧 mode 的 ZScript 实现作为回退，不要删除 `PZBDeleteSubToolsByStableIDSet` / `PZBDeleteExistingPlasticitySubTools`。

---

## 附录：优化 4（P0 修复）—— 统一「细分签名」，只在设置真变时才全刷

### 问题（实测日志确认，两个独立强制全刷开关）
「Plasticity 只改一个物体，ZB 却全删全导」由两个**共享同一设计**的开关造成，二者都跳过了本来正确的按 version_id 增量比对（日志证实未编辑物体的 version_id 跨次稳定，增量比对本身准确）：

1. **Auto Refacet 开**：`force_refacet_refresh = auto_refacet && has_zbrush_plasticity_subtools`（native/zbrush_bridge_dll/src/lib.rs 约 846 行）无条件把全部标 changed。日志 `import forcing refresh because Auto Refacet uses current tessellation parameters`。
2. **Auto 关但从 Auto 切来**：`should_force_import_for_quality`（约 1994 行）只要 `quality` 字符串与上次不同就全刷。Auto 运行时把 `last_import_quality` 存成字面量 `"auto_refacet"`，故切回手动档（如 `"high"`）后**首次导入** `"auto_refacet" != "high"` → 全刷。

根因相同：「细分设置变了就重导所有物体」——但当前用**代理量**（auto 布尔、quality 字符串）判断「设置是否变」，把「Auto 开着」「Auto↔手动切换」误判成设置变化。

### 目标语义（用户已确认）
**细分设置（实际 RefacetOptions）未变且 Plasticity 文件未变 → 只更新 version_id 变化的物体（增量）；细分设置任一字段变化 → 全量重刷。** 对 Auto 开/关一视同仁。

### 实施（只改 native/zbrush_bridge_dll/src/lib.rs）

1. **给 RefacetOptions 加签名方法**：`impl RefacetOptions { fn signature(&self) -> String { ... } }`，把所有字段（relative_to_bbox, curve_chord_tolerance, curve_chord_angle, surface_plane_tolerance, surface_plane_angle, match_topology, max_sides, plane_angle, min_width, max_width, curve_chord_max, shape）按固定顺序拼成稳定字符串（f32 用固定精度如 `{:.6}`，bool/u32 直接输出，逗号分隔）。同参数同字符串、任一字段不同则不同。

2. **BridgeMetadata 加字段**：`#[serde(default)] last_refacet_signature: String`（放 last_import_quality 附近）。旧 metadata 无此字段 → 空串。

3. **用签名统一替代两个强制全刷判定**。抽一个纯函数便于测试：
   ```
   fn should_force_full_refresh(
       has_zbrush_plasticity_subtools: bool,
       previous_is_empty: bool,
       previous_signature: &str,
       current_signature: &str,
   ) -> bool {
       has_zbrush_plasticity_subtools
           && !previous_is_empty
           && previous_signature.trim() != current_signature.trim()
   }
   ```
   - 在 `import_from_plasticity_with_options` 里：
     ```
     let current_refacet_signature = options.signature();
     let signature_changed = should_force_full_refresh(
         has_zbrush_plasticity_subtools,
         previous_import_objects.is_empty(),
         &previous_metadata.last_refacet_signature,
         &current_refacet_signature,
     );
     ```
   - **移除 `force_refacet_refresh`（auto 布尔驱动）**，改由 `signature_changed` 决定是否把 incremental_plan 覆盖为「全部 added/changed」。
   - **移除 / 停用 `should_force_import_for_quality` 的 quality 字符串比较**：其职责由签名接管（quality 档位不同 → options 不同 → 签名不同 → 自然全刷）。若该函数别处仍被引用，改为委托签名逻辑或直接删调用；不要保留「quality 字符串比较」这条会把 auto↔手动误判的旧路径。
   - **首次/空签名**（`previous_signature` 为空，如升级后首次）：按上面纯函数会得到 false（因为要求 prev 非空且不等）——但为安全，若 `previous_import_objects` 非空却签名为空（老 metadata 有物体但无签名字段），应视为「设置未知」→ 全刷一次以建立基准。可在纯函数外补一条：`previous_signature.trim().is_empty() && !previous_import_objects.is_empty()` → 也触发全刷。请在实现里明确处理这一分支并注释。
   - append_log：全刷记 `forcing full refresh because refacet signature changed prev=<..> cur=<..>`；增量记 `refacet signature unchanged, using incremental plan`。

4. **写回签名**：保存 metadata 处（约 1047 行 `metadata.last_import_quality = quality.clone();` 附近）加 `metadata.last_refacet_signature = current_refacet_signature.clone();`（auto 开关都写，保证下次有基准）。注意 options 可能已被 move——提前把 `current_refacet_signature` 算成局部变量复用。

### 禁止事项
- 不改 force-replace（文件切换 `plasticity_file_changed`）分支、不改优化 1/2 的删除逻辑、不改 ZScript / Python。
- 不改 version_id 增量比对本身（`build_import_incremental_plan`）。
- 不要保留任何「用 auto 布尔或 quality 字符串直接判定全刷」的旧路径。

### 单元测试（新增，native/zbrush_bridge_dll cargo test）
- `refacet_signature_stable_and_sensitive`：同参数两次 signature 相等；逐一改每个字段则不等。
- `should_force_full_refresh_*`：签名相同 → false；签名不同 → true；previous 为空 → false；无子物体 → false。
- 若能低成本构造：签名相等时 incremental_plan 只含 version_id 变化项（changed=1），签名不同时全部 changed。构造成本高则至少覆盖上面纯函数与 signature 方法。

### 验收
- `cargo test` 全绿。
- 实测（Auto 开）：只改一个物体 → bridge.log 出现 `refacet signature unchanged, using incremental plan` 且 `incremental plan ... changed=1`，ZB 只替换该物体。
- 实测（Auto 关）：从 Auto 切到手动档后只改一个物体导入 → 同样只 `changed=1`，不再因 quality 字符串变化而全刷。**需捕获一条 `auto_refacet=false` 的日志确认。**
- 实测：真正改动 Refacet 参数 / 切换 quality 档 → `signature changed` 且全部重刷。

---

## 附录：优化 5（P1）—— 消除收集阶段的全量 SubToolSelect 闪屏

### 问题
增量删除已按 SubTool ID 一步定位，但每次 Import From Plasticity 前，主脚本 `PZBCollectStableIDs`（zbrush/PlasticityZBrushBridge.txt 约 245-276）仍**逐个 `SubToolSelect`** 遍历全部 SubTool——因为它靠读每个 SubTool 的名字（`PZB_<id>_...`）解析 stable_id，而 ZBrush 2022 读名字必须先把该 SubTool 设为 active。用户可见「每次先把所有 SubTool 切换一遍」。

### 目标
收集阶段不再逐个选中。改用 `[SubToolGetID,index]` 按索引直接取每个 SubTool 的 ZBrush ID（**不改变 active SubTool**），把「场景 SubTool ID 列表」传给 DLL；DLL 用 metadata 的 `zbrush_subtool_id → stable_id` 映射翻译回 stable_id，并自行判定 `has_zbrush_plasticity_subtools`。

### 载荷假设（必须在实测中确认）
`[SubToolGetID,index]` 取 ID 时不选中该 SubTool、不触发重绘。若实测仍闪，说明该 getter 会隐式选中——届时回退保留旧收集逻辑即可（见「回退」）。

### 实施

#### A. ZScript（zbrush/PlasticityZBrushBridge.txt）
1. **新增无选中枚举例程** `PZBCollectSceneSubToolIDs`（可替换 `PZBCollectStableIDs` 或与其并存）：
   ```
   [RoutineDef,PZBCollectSceneSubToolIDs,
       [VarSet,pzbSceneSubToolIDs,""]
       [If,[IGet,"Transform:Edit"] == 1,
           [VarSet,pzbSceneCount,[SubToolGetCount]]
           [Loop,pzbSceneCount,
               [VarSet,pzbSceneID,[SubToolGetID,pzbSceneIndex]]   // 按索引取 ID，不 SubToolSelect
               [If,pzbSceneID > 0,
                   [If,[StrLength,pzbSceneSubToolIDs] > 0,
                       [VarSet,pzbSceneSubToolIDs,[StrMerge,pzbSceneSubToolIDs,",",pzbSceneID]]
                   ,
                       [VarSet,pzbSceneSubToolIDs,pzbSceneID]
                   ]
               ]
           ,pzbSceneIndex]
       ]
   ,pzbSceneSubToolIDs]
   ```
   注意：不做任何 `SubToolSelect`，因此无需保存/恢复 active。

2. **Import From Plasticity 按钮**（约 602-628）：
   - 调用新例程得到 `pzbSceneSubToolIDs`。
   - 仍保留原有 `hasPlasticitySubTools` / `zbrushStableIDs` 的传参**位置**（向后兼容），但其值不再需要靠 flicker 扫描获得——可传占位：`zbrushStableIDs` 传空串、`hasPlasticitySubTools` 传 `1`（哨兵）。**移除对 `PZBCollectStableIDs` 的调用**（这是闪屏源）。
   - 在 DLL 调用参数末尾**追加一个新字段** `pzbSceneSubToolIDs`：
     - 非 auto：`[StrMerge,bridgeDir,"|",server,"|",quality,"|",hasPlasticitySubTools,"|",zbrushStableIDs,"|",pzbSceneSubToolIDs]`
     - auto：在现有 `pzbRefacetArgs,"|",hasPlasticitySubTools` 之后再 `,"|",pzbSceneSubToolIDs`（即 refacet args 末尾新增一段）。
   - **不要改** `PZBBuildRefacetArgs` 内部（它被 Reimport Active 单体 refacet 共用）；场景 ID 列表只在 import-auto 的调用点追加。

#### B. DLL（native/zbrush_bridge_dll/src/lib.rs）
3. **解析新的可选末尾字段「场景 SubTool ID 列表」**：
   - `parse_import_input`：读取 `parts.get(5)`（非 auto import 的新字段）为逗号分隔的 u64 列表 `scene_subtool_ids: Option<Vec<u64>>`。
   - `parse_import_auto_refacet_input` / `parse_refacet_input`：读取 auto 路径新追加的末尾字段（在现有 hasPlasticity 字段之后，index 17）为同样的 `scene_subtool_ids`。
   - 字段缺失（旧 .zsc）→ `None`。

4. **当 scene_subtool_ids 存在时，用它覆盖 has_zbrush 与 zbrush_stable_ids**：
   - 构造 metadata 的 `zbrush_subtool_id → stable_id` 反查表（来自 `previous_metadata.import_objects`）。
   - `matched_stable_ids` = 对每个 scene subtool id 查表得到的 stable_id 集合。
   - `has_zbrush_plasticity_subtools = !matched_stable_ids.is_empty()`。
   - `zbrush_stable_ids = Some(matched_stable_ids)`。
   - 若 `scene_subtool_ids` 为 `None`（旧 .zsc / 回退）→ 保持现有字段 3/4 的旧行为不变。
   - append_log 记录：`scene subtool ids count=N matched_stable_ids={..} has_zbrush=..`，便于排查。

5. 把上面逻辑放在 `import_from_plasticity_with_options` 计算 `previous_import_objects` 之前（因为 has_zbrush / zbrush_stable_ids 会影响后续过滤与增量计划）。保持 `ImportFromPlasticityRequest` 结构可承载 scene_subtool_ids（或在进入 with_options 前就换算好 has_zbrush / zbrush_stable_ids 再塞入 request 现有字段——二选一，优先后者以少改结构）。

### 禁止事项
- 不改增量删除（优化 1/2）、签名逻辑（优化 4）、`build_import_incremental_plan`、force-replace 分支、Reimport Active / 单体 refacet 路径、Python。
- 不删除旧的 `PZBCollectStableIDs`（保留作回退，只是主 import 按钮不再调用它）。
- ZScript 只用 ZBrush 2022 已有命令；`SubToolGetID` 带 index 取 ID，不得引入 `SubToolSelect`。

### 单元测试（native/zbrush_bridge_dll cargo test）
- `scene_subtool_ids_translate_to_stable_ids`：给定 metadata 映射与一组 scene subtool id，断言得到正确的 matched_stable_ids 与 has_zbrush=true。
- `scene_subtool_ids_absent_falls_back`：无新字段时沿用旧字段 3/4。
- `scene_subtool_ids_none_matched_sets_has_zbrush_false`：scene id 都不在 metadata → has_zbrush=false。

### 验收
- `cargo test` 全绿。
- 实测：Import From Plasticity 时**不再逐个切换 active SubTool**（无闪屏）；bridge.log 出现 `scene subtool ids count=.. matched_stable_ids=..`；增量结果与优化 4 一致（改一个 → changed=1）。
- 若仍闪：确认 `[SubToolGetID,index]` 是否隐式选中；如是，回退 import 按钮改回调用 `PZBCollectStableIDs`（DLL 侧 scene_subtool_ids=None 分支已兼容）。

### 回退
DLL 对「无 scene_subtool_ids 字段」完全兼容旧行为；只需把 import 按钮的 ZScript 调用改回 `PZBCollectStableIDs` 并不追加新字段，即恢复原状。
