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
