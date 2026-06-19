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

## 回归验证

```powershell
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

实机验证：reload `PlasticityZBrushBridge.txt`，点击 `Debug Rust DLL Ping` 和 `Send To Plasticity`。
