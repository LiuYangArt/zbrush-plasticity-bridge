# Postmortem: ZPlugin UI overlap



## Symptom



ZBrush 能加载 `ZPlugin:Plasticity Bridge`，但 `Import From Plasticity` 按钮后面和其它控件重叠；有时开关看起来像少控件或布局不稳定。



## Root cause



ZScript 控件的 `width` / `height` 参数不会自动保证 palette 内换行。窄 ZPlugin 面板里连续 `IButton` / `ISwitch` / `ISlider` 会被 ZBrush 排到同一行或挤压。部分 `ISwitch` / `ISlider` 回调留空也让语法和行为更难判断。



## Fix



- 给主要控件统一宽度 `260`。

- 每个顶层控件后添加 `[PD]` 强制换行。

- 增加 `noop` 变量，并用 `[VarSet,noop,0]` 作为 slider/switch 的显式 no-op 回调。

- 将 `IEnable` 放到控件定义末尾。

- 使用 ZScript reload `.txt` 源码迭代，不需要重启 ZBrush。



## Regression coverage



自动测试无法覆盖 ZBrush palette 渲染；防回归靠：



- `docs/zscript-ui-guidelines.md`

- `skills/zbrush-zscript-ui`

- 实机 reload `.txt` 后截图/人工确认控件不重叠。



## Verification



- `compileall` 通过。

- `unittest discover` 通过。

- 用户实机确认：导入成功，UI 不再重叠。

## 2026-06-18 Regression: Refacet controls

### Symptom

新增 Refacet 参数后，`Import From Plasticity` 与 `Facet Type` 重叠；多个 `ISwitch` 后接 `ISlider` 时也会贴得过近或覆盖。

### Root cause

`[PD]` 只把 pen 移到下一行，在 ZBrush 2022 窄 ZPlugin 面板里，对较高的 `IButton` / `ISwitch` 不一定留下足够垂直空间。

### Fix

在 Import 按钮后、以及 Refacet 区域的 `ISwitch` 后增加 `[PenMove,0,8]`，保留原有 `260` 固定宽度和 `[PD]`。

### Follow-up fix

实机截图确认上半段仍有重叠：`Quality -> Import`、`Import -> Facet Type`、以及连续 `ISlider` 之间仍不足。最终处理为：`Quality` 和 `Import` 后使用 `[PenMove,0,16]`，Refacet 参数区每个 `ISlider` 后使用 `[PenMove,0,8]`。

### Second follow-up fix

再次实机截图确认，只增加 `[PenMove]` 和显式高度仍不稳定。对照 Maxon command reference 与 `ZPluginExample.txt` 后确认：`ISlider` 参数顺序是 `CurValue, Resolution, MinValue, MaxValue`，Refacet 多个 slider 把 `MinValue/MaxValue/Resolution` 写错，部分控件出现 `resolution=0` 或 `min > max`，会导致 slider 渲染高度和布局异常。最终修正所有 Refacet slider 参数顺序，并保留 `[PD] + [PenMove,0,6]`。

### Third follow-up fix

继续对照 `ZPluginExample.txt` 后确认：示例里的 `IButton` / `ISlider` / `ISwitch` 都只传 `Disabled, Width`，没有尾部 `Height`。本项目之前给 Refacet 控件追加了 `,28`，并且部分 `IButton` 变成 `,0,260,,,28`，会让 ZBrush 2022 解析尾参数不稳定。最终移除这些 height 尾参数，只保留 `Disabled, Width` 和 `[PD] + [PenMove]`。

### Fourth follow-up fix

用户截图和 `ZPluginExample.txt` 继续确认：示例插件使用 `.5/.4/.3` 这类 palette 比例宽度，而不是 `260` 绝对像素。`260` 在窄 ZPlugin palette / 不同 Button Size 下仍会溢出，长 Refacet label 也会和数值区挤在一起。最终把控件宽度改为 `.9`，把 Refacet 参数移入 `ZPlugin:Plasticity Bridge:Refacet` 子面板，并缩短可见控件名。额外补上 Refacet `ISwitch` 的 `IEnable`。

### Fifth follow-up fix

用户再次截图确认 UI 几乎没变化。对比源码与安装目录后发现：`zbrush/PlasticityZBrushBridge.txt` 已经改成 Refacet 子面板和 `.9` 比例宽度，但 `C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64/PlasticityZBrushBridge.txt` 仍是旧版 `260` 固定宽度和长标签。修复方式是重新运行 `install-zplugin`，并用 `rg` 校验安装文件不再包含旧控件名和 `,0,260]`。

### 2026-06-18 Refacet Current ZScript error

#### Symptom

点击 `Refacet:Current` 弹出 `ZScript Note: Insufficient inputs`，错误位置为 `[StrMerge,pzbCurrentStableID]`。

#### Root cause

`StrMerge` 至少需要两个输入；这里只是把当前 stable ID 写入 refacet ID 字符串，单参数 `StrMerge` 会在 ZScript 层直接报错，尚未进入 DLL。

#### Fix

把 `[VarSet,pzbRefacetIDs,[StrMerge,pzbCurrentStableID]]` 改为 `[VarSet,pzbRefacetIDs,pzbCurrentStableID]`。同时把 `Facet` 控件改名为 `Facet Type`，文案对齐 Plasticity Blender gamedev 插件的 `Tri / Quad / Ngon`。

#### Regression coverage

新增 Rust 单测 `parse_refacet_input_matches_blender_gamedev_order`，锁定 ZScript 传入 DLL 的 refacet 参数顺序与 gamedev 插件一致：`max_sides, relative_to_bbox, curve_chord_tolerance, curve_chord_angle, surface_plane_tolerance, surface_plane_angle, match_topology, plane_angle, min_width, max_width, curve_chord_max, shape`。

### 2026-06-18 Refacet parameter order alignment

#### Change

Refacet UI order now follows Plasticity Blender gamedev: `Facet Type`, `Density`, `Tolerance`, `Angle`, then advanced values: `Min Width`, `Max Width`, `Edge Chord Tolerance`, `Edge Angle Tolerance`, `Face Plane Tolerance`, `Face Angle Tolerance`, `Plane Angle`, `Relative to BBox`, `Match Topology`, `Optimize + Weld`, `Curve Max Length`.

#### Note

ZScript has no native Blender-style enum buttons here, so `Facet Type` is a 1/2 slider: `1 Tri`, `2 Quad`.

### 2026-06-18 Refacet long control path lookup

#### Symptom

`Refacet Current` 仍在 ZScript 层报错，错误点落在 `[IGet,"ZPlugin:Plasticity Bridge:Refacet:Edge ... Tolerance"]`。

#### Root cause

把内部控件路径改成长名后，ZBrush 2022 对 `IGet` 的长路径 lookup 不稳定。之前短路径 `Edge Chord / Edge Angle / Face Plane / Face Angle` 可以稳定读取。

#### Fix

内部控件路径恢复短名：`Edge Chord`、`Edge Angle`、`Face Plane`、`Face Angle`。tooltip/顺序继续按 Plasticity Blender gamedev 的命名展示为 Tolerance 参数。

### 2026-06-18 Refacet custom control IGet failure

#### Symptom

`Refacet Current` 继续在 ZScript 层报错：`Incorrect type of variable input/output`，错误点为 `[IGet,"ZPlugin:Plasticity Bridge:Refacet:Edge Angle"]`。`bridge.log` 没有 Refacet 记录，说明失败发生在 DLL 调用前。

#### Root cause

ZBrush 2022 对插件子面板里的自定义 Refacet `ISlider` 在按钮执行路径中 `IGet` 不稳定；缩短控件路径只能改变失败位置，不能解决按钮构造参数时直接读取自定义控件的问题。

#### Fix

为全部 Refacet 参数增加 `VarDef` 状态变量，slider/switch 回调负责更新变量；`PZBBuildRefacetArgs` 只读取变量，不再 `IGet` Refacet 自定义控件。

### 2026-06-18 Refacet StrMerge argument limit

#### Symptom

`Refacet Current` 仍在 ZScript 层报错：`Incorrect type of variable input/output`，错误点落在构造 Refacet 参数的 `[StrMerge,...]`，尚未进入 DLL。

#### Root cause

ZScript `StrMerge` 最多只支持 12 个字符串输入；Refacet 参数一次性拼接了 bridge dir、server、stable IDs 和全部 mesh 参数，超过命令输入上限。

#### Fix

把 Refacet 参数构造拆成多次 bounded `StrMerge` append，每次输入数不超过 ZScript 2022 命令限制。实机报错截图还显示安装目录仍是旧版，因此修复后必须重新运行 `install-zplugin` 并 reload 安装目录的 `.txt`。

### 2026-06-18 Refacet UI state reset after import script reload

#### Symptom

第一次 Refacet 成功；再次用界面上看似相同参数点击 `Current` 或 `All PZB SubTools` 时，结果回到原始 import/默认参数。日志显示最后一次 DLL 实际收到 `max_sides=3`，而不是前一次 quad 的 `max_sides=4`。

#### Root cause

Refacet 参数依赖 ZScript 变量缓存。Refacet 成功后会 `[IPress,"ZScript:Load"]` 加载 import 脚本，插件变量可能回到默认值；按钮再次执行时只读取缓存变量，导致按默认 Tri 参数发给 DLL。

#### Fix

新增 `refacet_state.zvr` 持久化：每个 Refacet 控件 callback 更新变量后立即 `VarSave`；`PZBBuildRefacetArgs` 开始时 `VarLoad` 恢复状态，再拼接 DLL 参数。按钮路径不直接 `IGet` 自定义控件，避免复发之前的 ZBrush 2022 自定义控件 lookup 问题。并在调用前写入 `zscript_trace refacet_args ...`，以后可直接从 `bridge.log` 确认按钮实际发送的参数。

### 2026-06-19 Refacet partial state overwrite

#### Symptom

Refacet 后再改 `Density` 或 `Facet Type`，`Use Max W` 视觉上回到未激活；再次点亮 `Use Max W` 后，Refacet 仍可能不用 Max W，直到改动 `Max W` 数值。

#### Root cause

Refacet 成功后 import script load 会让插件变量回到默认值。任意 Refacet 控件 callback 调用 `PZBSaveRefacetState` 时会保存全部 18 个字段，因此只改 `Density` / `Facet Type` 也会把当前默认的 `pzbRefacetUseMaxWidth=0` 写回 `refacet_state.zvr`，覆盖之前的 Max W 开关状态。

#### Fix

所有 Refacet 控件 callback 保存前先 `PZBLoadRefacetState`，再只改当前控件负责的字段并 `PZBSaveRefacetState`。这样单个控件更新不会覆盖其它 persisted 参数。

#### Regression coverage

`test_zplugin_install.py` 检查每个会调用 `PZBSaveRefacetState` 的 Refacet 控件行都先调用 `PZBLoadRefacetState`。
### 2026-06-19 Refacet ZBrush cleanup defaults

#### Change

Refacet `Facet Type` 默认改为 `2 Quad`，UI 去掉 `3 Ngon` / `Convex Ngons`。新增 `Optimize + Weld` 开关，默认开启；仅 Refacet 重导入后触发 `Tool:Geometry:Optimize Points Order` 和 `Tool:Geometry:WeldPoints`，普通 Import 会清空请求。

### 2026-06-19 Runtime directory and Refacet state schema

#### Symptom

旧 `refacet_state.zvr` 与新 `PZBRefacetState(20)` 数组长度不一致，ZBrush 在 `[VarLoad]` 直接报 `Inputs are not of the same size`，用户无法判断如何恢复。

#### Fix

运行时目录迁到 ZBrush 官方 Public plugin data：`ZPUBLIC_ZPluginData/PlasticityZBrushBridge/`，安装器按 ZBrush 版本写入 `ZBrushData{version}/ZPluginData`。Refacet 状态改为 `refacet_state_v2.zvr` + `refacet_state_version.zvr`，只有 version 匹配才加载；缺失或旧版本时重建默认参数并用 `Note` 提示参数已 reset。

### 2026-06-20 Refacet width label reload and slider clipping

#### Symptom

`Use Min W` / `Use Max W` 改名后，用户 reload 安装目录 `.txt` 仍看到旧 UI；同步安装目录后，`Max Width` slider 的滑条区域又在窄 ZPlugin palette 中不可见。

#### Root cause

第一次只修改了仓库源码 `zbrush/PlasticityZBrushBridge.txt`，没有同步到 `C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64/PlasticityZBrushBridge.txt`。随后把 `ISlider` 控件名也从短名 `Min W` / `Max W` 改成长名 `Min Width` / `Max Width`，ZBrush 2022 窄面板会让 slider 标题挤占滑条/数值区域；`Curve Len` 可见是因为 slider 控件名更短。

#### Fix

运行 `install-zplugin` 同步安装目录。仅把 `ISwitch` 控件名改为 `Use Min Width` / `Use Max Width`；对应数值 `ISlider` 继续使用短控件名 `Min W` / `Max W`，tooltip 保持 `Min Width value` / `Max Width value`。

#### Regression coverage

修改 ZScript UI 后必须检查仓库源码和安装目录两份 `.txt` 的命中文案；长标签只放在开关或 tooltip，slider 控件名保持短，避免挤掉滑条。

### 2026-06-23 Refacet action button half-width

#### Symptom

`Refacet Active` / `Refacet All` intended to be half-width on one row, but user screenshot showed both buttons became taller while width stayed full.

#### Root cause

The previous tail args `,,1,,,.45]` put `.45` in the wrong argument slot for ZBrush 2022 `IButton`, so it affected height/parsing instead of palette-width ratio.

#### Fix

Use `,,.5,,,.18]` for both buttons: `.5` width, Import-matching `.18` height. Remove the `[PD]` between them, and keep `[PD]` only after the second button.