# Postmortem: ZBrush FileExecute Rust DLL migration

## 症状

`Debug UI Ping` 很快，但任何通过 `[ShellExecute]` 启动 Python/cmd helper 的按钮都有约 5.3 秒固定等待；简单 mesh 发送也被这个固定成本拖慢。

## 证据

- 纯 ZScript tooltip 基本即时。
- Python/cmd helper 自身启动只需约 0.13 秒。
- `[ShellExecute]` 即使只启动后台 `cmd start /B`，ZBrush 仍约 5.3 秒后才返回。
- `[FileExecute]` 调 Rust DLL `pzb_ping`，实机约 `0.002s`。

## 根因

ZBrush 2022 的 `[ShellExecute]` 存在固定返回延迟；瓶颈不在 Python、cmd 或业务代码。Rust exe 仍会被 `[ShellExecute]` 拖慢，必须走 DLL + `[FileExecute]` 才能绕开。

## 修复

- 新增 Rust `cdylib`：`native/zbrush_bridge_dll`。
- 导出 ZBrush ABI：`extern "C" fn(...)-> c_float`。
- `Send To Plasticity` 保留 ZBrush OBJ 导出，但发送阶段改为：
  - `[FileExecute,rustDllPath,"pzb_send_to_plasticity",...]`
  - Rust 读 OBJ、做 OBJ 轴转换、通过 WebSocket 调 Plasticity `PUT_SOME_1`、写 metadata/result/log。
- DLL 安装到标准插件资源目录：
  `ZBRUSH_ZSTARTUP\ZPlugs64\PlasticityZBrushBridge\PlasticityZBrushBridge.dll`
- 运行时 artifacts 继续放：
  `%PUBLIC%/Documents/ZBrushData2022/ZPluginData/PlasticityZBrushBridge`

## 事故：旧 DLL 被锁

第一次把 DLL 放在 Public Documents。ZBrush 加载后会锁住 DLL，后续覆盖失败；插件仍指向旧 DLL，导致 `pzb_send_to_plasticity` 报“例程不存在”。

最终修复：按 ZBrush 插件惯例把 DLL 放进 `ZPlugs64/PlasticityZBrushBridge/`，使用正式文件名；开发时若 ZBrush 正在运行，先关闭/重载前确认 DLL 未被锁。

## 规则

- 不要用 Rust exe 替代 Python helper 来解决启动慢；只要还是 `[ShellExecute]`，固定延迟仍在。
- 性能敏感按钮优先评估 `[FileExecute]` DLL。
- DLL 只放插件资源目录；OBJ、metadata、log、results 放 `%PUBLIC%/Documents/ZBrushData2022/ZPluginData/PlasticityZBrushBridge`。
- 每个 DLL 导出必须有可机器验证的 ping/result/log。
- 安装后验证实际插件文本里的 `rustDllPath` 和 DLL export table。

## 事故：2022 编译 zsc 在 2026 找不到 DLL

症状：把 ZBrush 2022 编译的 `PlasticityZBrushBridge.zsc` 复制到 2026 新用户配置目录后，`[FileExecute,rustDllPath,...]` 报 `Specified execute-file could not be found`。

根因：脚本内曾写入 `ZBRUSH_ZSTARTUP\ZPlugs64\...` 或 Maxon profile 下的绝对 DLL 路径；`.zsc` 从 2022 迁移到 2026 后，运行期无法稳定解析到当前版本插件资源目录。

修复：`rustDllPath` 固定为插件资源目录相对路径 `PlasticityZBrushBridge\PlasticityZBrushBridge.dll`；安装器不再按 ZBrush 版本或 Maxon profile 写绝对 DLL 路径。

回归：`tests/test_zplugin_install.py` 断言主脚本和 import 脚本包含相对 DLL 路径，并禁止 `ZBRUSH_ZSTARTUP` / `ZPlugs64` 绝对 DLL 路径。

## 事故：import 子脚本相对 DLL 路径按 PluginData 解析

症状：ZBrush 2022 点击 import 后，`PlasticityZBrushBridge_Import.txt` 第一个 `[FileExecute,rustDllPath,"pzb_trace",...]` 报 `Specified execute-file could not be found`。

根因：主插件从 `ZPlugs64` 加载时，相对 DLL 路径能指向插件资源目录；但 import 子脚本从 `ZPluginData/PluginData` 加载，若它自己定义 `rustDllPath="PlasticityZBrushBridge\PlasticityZBrushBridge.dll"`，相对路径会按运行时数据目录解析，找不到 DLL。

修复：主插件加载时先用 `[FileNameResolvePath,"PlasticityZBrushBridge/PlasticityZBrushBridge.dll"]` 解析出当前 ZBrush 版本的 DLL 绝对路径，并保存到运行时目录 `rust_dll_path.zvr`；import 子脚本从该 `.zvr` 读取绝对 DLL 路径后再 `[FileExecute]`。

回归：安装测试断言 import 子脚本包含 `VarLoad,rustDllPath,rustDllPathFile` / `rust_dll_path.zvr` / `FileExecute,rustDllPath`，且不再包含 DLL 相对路径或 `ZBRUSH_ZSTARTUP`。

## 事故：2024 首次加载无法保存 rust_dll_path

症状：ZBrush 2024 首次加载插件时报 `Unable To Save File`，目标是 `ZBrushData2024/ZPluginData/PlasticityZBrushBridge/rust_dll_path.zvr`。

根因：只复制 `.zsc`/插件资源时，2024 的 `ZPluginData/PlasticityZBrushBridge` 目录可能尚未存在；ZScript `[VarSave]` 不会自动创建父目录。

修复：主插件解析当前版本 DLL 后，先调用 `[FileExecute,rustDllPath,"pzb_ensure_bridge_dir",bridgeDir,0]`，由 DLL 创建 `commands` / `results` / bridge 根目录，再保存 `rust_dll_path.zvr`。

回归：安装测试断言 `pzb_ensure_bridge_dir` 早于 `VarSave,rustDllPath,rustDllPathFile`。

## 事故：分发包首次运行找不到 import 子脚本

症状：只分发 `PlasticityZBrushBridge.zsc` 和 `ZPlugs64/PlasticityZBrushBridge/PlasticityZBrushBridge.dll` 时，删除 `ZPluginData/PlasticityZBrushBridge` 后点击 import，ZBrush 报 `Unable To Open File .../ZPluginData/PlasticityZBrushBridge/PlasticityZBrushBridge_Import`。

根因：主插件会创建 `ZPluginData/PlasticityZBrushBridge` 运行时目录，但 `PlasticityZBrushBridge_Import.txt` 之前由 Python 安装器写入该目录。最终用户手动复制分发包时不会运行安装器，所以 import 子脚本缺失。

修复：把必需的 import 子脚本当作插件资源，放到 `ZPlugs64/PlasticityZBrushBridge/` 随 DLL 一起分发；主插件优先从资源目录解析 `PlasticityZBrushBridge_Import.zsc`，开发安装时放 `.txt` 供 2022 reload/编译，运行时不再从 `ZPluginData` 加载。

回归：安装测试断言 import `.txt` 安装到插件资源目录，删除 stale `.zsc`/`.bak-*`，且运行时 data 目录不再预置 import 子脚本。
## 回归验证

```powershell
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

实机验证：reload `PlasticityZBrushBridge.txt`，点击 `Debug Rust DLL Ping` 和 `Send To Plasticity`。
