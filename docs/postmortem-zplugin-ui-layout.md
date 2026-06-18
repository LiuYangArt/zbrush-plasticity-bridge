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

