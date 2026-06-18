# ZBrush 2022 ZScript notes

本项目只使用 ZBrush 2022 常见 ZScript 命令：

- `IConfig`
- `ISubPalette`
- `IButton`
- `ISlider`
- `ISwitch`
- `IGet`
- `IGetMin`
- `ISet`
- `IExists`
- `IEnable`
- `IPress`
- `IKeyPress`
- `FileNameSetNext`
- `FileExists`
- `ShellExecute`
- `Note`
- `PD`

避免使用新版 GoZ 内部接口或未公开 API。

## UI 经验

- 顶层控件后加 `[PD]`，否则窄 ZPlugin palette 可能把按钮/开关排到同一行导致重叠。
- `ISlider` / `ISwitch` 不留空回调；使用 `[VarSet,noop,0]` 作为显式 no-op。
- `IEnable` 放在控件定义末尾。
- 迭代 UI 时 reload `PlasticityZBrushBridge.txt` 源码即可，不需要重启 ZBrush。
- `.zsc` 不在本项目内手写预编译；由 ZBrush 从 `.txt` 源码生成。
