# ZScript UI guidelines



用于修改 `zbrush/PlasticityZBrushBridge.txt` 或排查 ZBrush 2022 ZPlugin UI。



## 必查资料



- 官方命令参考：<https://help.maxon.net/zbr/en-us/Content/html/user-guide/customizing-zbrush/zscripting/command-reference/command-reference.html>

- 本项目笔记：`docs/zbrush-2022-notes.md`

- 相关 postmortem：`docs/postmortem-zplugin-ui-layout.md`



## 规则



1. ZScript UI 修复前先查官方文档，不按网页/JS UI 习惯猜。

2. 控件宽度优先使用示例插件同类的 palette 比例值（当前建议 `.9`），避免绝对像素宽度在窄 ZPlugin palette 里溢出。

3. 每个顶层控件后加 `[PD]`，强制换行，避免按钮/开关重叠。

4. `ISlider` / `ISwitch` 的可选回调不要留空，使用明确 no-op：`[VarSet,noop,0]`。

5. `ISwitch` 的 `IEnable` 放在 UI 定义末尾，等控件存在后再启用。

6. 判断 UI 状态优先用 `IGet` 的数值，不做脆弱字符串比较。

7. 开发阶段安装/加载 `.txt` 源码；在 ZBrush 的 ZScript palette reload `.txt` 即可迭代，不需要重启 ZBrush。

8. 不手写或假装预编译 `.zsc`；`.zsc` 应由 ZBrush 从源码生成。



## 最小验证



```powershell

.\.venv\Scripts\python -m compileall -q src

.\.venv\Scripts\python -m unittest discover -s tests -v

.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin

```



实机验证：ZBrush reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`，确认 `Import From Plasticity`、`Send To Plasticity`、Refacet 子面板和参数控件均不重叠。

