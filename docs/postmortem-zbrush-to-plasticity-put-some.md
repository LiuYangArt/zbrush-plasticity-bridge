# ZBrush to Plasticity PUT_SOME failure postmortem

## 症状

点击 `Send To Plasticity` 后，ZBrush 能导出 `zbrush_to_plasticity.obj`，helper 能连上 Plasticity，但 Plasticity 不出现新对象。

## 证据

- OBJ 已写出：`C:\Users\Public\Documents\PlasticityZBrushBridge\zbrush_to_plasticity.obj`。
- OBJ 有有效 mesh 数据：约 `10968` vertices / `11066` faces。
- Plasticity handshake 成功，支持 `PUT_SOME_1 = 31`。
- `PUT_SOME_1` 返回：`[('zbrush-current-tool', 0, 0)]`。
- 用普通 mesh `options=0` 调用 `PUT_SOME_1` 返回 `0,0`。
- Blender 插件只有给对象加 SubD modifier 后才能正确发送到 Plasticity。
- 按 Blender SubD 默认发送选项 `KIND_SUBD | merge_patches = 513` 发送 ZBrush OBJ 后，Plasticity 返回真实 ID：`stable_id=14 version_id=36`。

## 根因判断

Plasticity 对 `PUT_SOME_1` 普通 mesh `options=0` 返回成功码但不给有效对象 ID；当前可工作的路径是按 SubD 对象发送。旧代码只检查 response code `200`，没有校验 `stable_id/version_id`，导致把无效返回 `0,0` 误判为成功。

## 已修复

- `PUT_SOME_1` 默认使用 SubD 选项 `513`，对齐 Blender 加 SubD modifier 后的发送路径。
- `PUT_SOME_1` 返回 `stable_id == 0` 或 `version_id == 0` 时直接抛错。
- 增加 PUT payload 诊断日志：filename、mesh name、existing stable id、options、vertex/face/index 数、payload bytes。
- 增加单元测试覆盖 `0,0` 无效返回。

## 回归验证

```powershell
.\.venv\Scripts\python -m unittest tests.test_protocol tests.test_helper_commands -v
```

## 后续排查入口

1. 实机从 ZBrush 按钮再次发送，确认 ZPlugin 调用路径也得到非零 ID。
2. 若遇到三角面/非 quad 模型失败，再增加发送前 mesh 约束检查或改走 OBJ 文件导入路线。

## 2026-06-18 OBJ export orientation correction

症状：ZBrush `Send To Plasticity` 已能创建 SubD 对象，但模型上下颠倒。

根因：按钮走 `Tool:Export` OBJ 路线；ZBrush OBJ export 的可视竖直符号与 GoZ/display-space 校准不一致。复用 GoZ 的 `zbrush_to_plasticity_mesh()` 会把上下翻反。

修复：新增 `zbrush_obj_export_to_plasticity_mesh()`，只用于 OBJ send 路线：

```text
ZBrush OBJ -> Plasticity: (x, y, z) -> (x, -z, y)
```

Import/GoZ 映射保持不变。

## 2026-06-18 Base subdivision export guard

症状：带高 subdivision 的 ZBrush SubTool 点击 `Send To Plasticity` 时，`Tool:Export` 会按当前 SDiv 写出超高面 OBJ，ZBrush 长时间卡住，helper 还没机会记录后续日志。

根因：发送按钮直接调用 `Tool:Export`，没有先切换到最低 subdivision。Plasticity 端现在按 SubD options 接收，因此应该发送控制网格，而不是当前高细分结果。

修复：ZScript 发送前保存 `Tool:Geometry:SDiv`，临时设为 `[IGetMin,"Tool:Geometry:SDiv"]` 导出 OBJ，导出完成后恢复原 SDiv，再调用 helper 上传。
