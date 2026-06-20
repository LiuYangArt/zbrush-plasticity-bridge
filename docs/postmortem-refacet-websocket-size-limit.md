# Refacet WebSocket size-limit error postmortem

## 2026-06-20 Symptom

ZBrush 2022 Refacet / Auto Refacet 失败时，UI 仍提示类似 `could not connect to Plasticity server`，但 Plasticity 实际已开启且可普通导入。`bridge.log` 中真实错误为：

```text
Space limit exceeded: Message too long: 192162524 > 134217728
Space limit exceeded: Message too long: 860695612 > 134217728
```

用户会被错误引导去排查 Plasticity 是否启动，而不是排查 Refacet 输出过大。

## Root cause

Rust DLL 已能在 `bridge.log` 和 `results/*.json` 写入真实错误，但 ZScript 失败 Note 只按旧逻辑统一显示“无法连接 Plasticity”。同时 tungstenite WebSocket frame/message limit 仍偏低，Refacet 返回的大 mesh response 会被客户端限制拦截。

日志显示 Auto Refacet Import 等待约 77.1s 后收到 860MB response 并失败；单独 Refacet Active 等待约 14.8s 后收到 192MB response 并失败。等待时间主要来自 Plasticity 生成/发送大 response，到达客户端后才触发 size limit。

## Fix

- WebSocket frame/message limit 提升到 1GiB。
- Rust DLL 失败时额外写 `results/last_failure_message.txt`，第一行保留原始技术错误。
- ZScript 统一失败入口 `PZBShowBridgeFailure` 读取该文件并在 Note 中显示 `Technical: ...`。
- Import / Reimport / Refacet / Send 使用统一错误分类：connection、no mesh、Plasticity API / size limit、unknown。
- 项目规则补充：ZBrush 锁 DLL 时停止并要求用户关闭 ZBrush，不循环重试。

## Regression validation

```powershell
cargo fmt --manifest-path native/zbrush_bridge_dll/Cargo.toml
cargo test --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

## Future debugging entry

- Runtime log: `%PUBLIC%\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\bridge.log`
- User-visible failure detail: `%PUBLIC%\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\results\last_failure_message.txt`
- Refacet result JSON: `%PUBLIC%\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\results\refacet_from_plasticity_native.json`