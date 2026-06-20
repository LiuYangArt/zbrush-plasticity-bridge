# AGENTS.md

## 项目目标
这是一个zbrush 插件项目
实现 ZBrush 2022 与 Plasticity 的一次性双向 mesh 传输：

- ZBrush: Import From Plasticity
- ZBrush: Send To Plasticity
- 不做 livelink / 实时同步

## 环境

- Windows
- ZBrush 版本：2022
- Python：3.11+ 推荐
- 工作目录：`F:/CodeProjects/zbrush-plasticity-bridge`

## 常用命令

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -m plasticity_zbrush_bridge --help
.\.venv\Scripts\python -m plasticity_zbrush_bridge import-from-plasticity --help
.\.venv\Scripts\python -m plasticity_zbrush_bridge send-to-plasticity --help
```

## Artifacts

默认桥接目录：

```text
%PUBLIC%\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge
```

约定文件：

- `plasticity_to_zbrush.obj`
- `zbrush_to_plasticity.obj`
- `bridge_metadata.json`
- `bridge.log`

## 规则

- 不吞异常；catch 必须补上下文后 rethrow。
- 优先保留 agent 可读日志和 artifacts 路径。
- 修改协议前先参考 Plasticity Blender 插件里的 `client.py`。
- ZScript 必须兼容 ZBrush 2022，避免使用新版本未知命令。
- 开发ZScript版本时每次改完东西，需要在回复中带上: 需要reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`
- 修改 ZBrush/ZScript/ZPlugin UI 前必须使用项目 skill：`skills/zbrush-zscript-ui`，并阅读 `docs/zscript-ui-guidelines.md`。
- 修改 ZBrush Rust DLL / `[FileExecute]` 路线前必须使用项目 skill：`skills/zbrush-rust-dll`。
- 打 release 包必须使用项目 skill：`skills/zbrush-release-package`；release 包从 ZBrush 2022 已编译的 `.zsc` 和插件资源目录生成，不分发 `.txt` 源码。
- 分发必需文件必须全部位于 `ZBRUSH_ZSTARTUP\ZPlugs64` 下：主插件放 `ZPlugs64\PlasticityZBrushBridge.zsc`，DLL/import 子脚本/其它必需资源放 `ZPlugs64\PlasticityZBrushBridge\`。禁止把插件启动、import、refacet、send 必需文件放到外部 `ZPluginData` / data folder 后再依赖用户已有目录，否则 release 包会缺文件。
- ZBrush 插件 DLL 放在 `ZBRUSH_ZSTARTUP\ZPlugs64\PlasticityZBrushBridge\PlasticityZBrushBridge.dll` 对应的插件资源目录；不要在 ZScript 里写死 `C:/Program Files/...` 绝对路径。
- 如果安装/复制 DLL 时发现 ZBrush 正在运行并锁住 PlasticityZBrushBridge.dll（如 WinError 32 / file is being used / copy PermissionError），不要反复重试；立即停止安装步骤并让用户关闭 ZBrush 后再继续。
- 运行时 artifacts 只能放在 `%PUBLIC%\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge`：OBJ、metadata、log、results、临时状态/cache。这里的文件必须可由插件首次运行自行创建，不能作为 release 分发必需文件。
- 性能敏感按钮不要用 Rust exe 替代 Python helper；只要走 `[ShellExecute]`，ZBrush 2022 仍有约 5 秒固定返回延迟。
- UI 重叠/布局问题记录在 `docs/postmortem-zplugin-ui-layout.md`。
- zScript command list: @docs\zbrush-examples\ZScriptCommandsList.txt
- zPluginExample: @docs\zbrush-examples\ZPluginExample.txt
- 官方文档： https://help.maxon.net/zbr/en-us/Content/html/user-guide/customizing-zbrush/zscripting/command-reference/command-reference.html

## 参考项目
- plasticity blender bridge
D:\SF_ArtVault\ArtPresets\Blender\BlenderConfig\scripts\addons\plasticity-blender-addon-main
- plasticity blender bridge gamedev version
D:\SF_ArtVault\ArtPresets\Blender\BlenderConfig\scripts\addons\plasticity-blender-addon-gamedev

https://github.com/User129863/plasticity-blender-addon-gamedev

- blender goz 插件
D:\SF_ArtVault\ArtPresets\Blender\BlenderConfig\extensions\user_default\gob

- Zbrush 安装路径
C:\Program Files\Pixologic\ZBrush 2022

- ZBrush Plugin 开发参考
https://crudo.dev/docs/zbrush/zbrush-plugin-development/
https://help.maxon.net/zbr/en-us/Content/html/user-guide/customizing-zbrush/zscripting/interfaces/zplugin-interface/zplugin-interface.html
