# Manual test

## 准备

1. 安装：`\.venv\Scripts\python -m pip install -e .`
2. 确认 Plasticity WebSocket server 已开启：`127.0.0.1:8989`
3. 把 `zbrush/ZBrushPlasticityBridge.txt` 复制到：`C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\`
4. 重启 ZBrush 2022。

## Import From Plasticity

1. 在 Plasticity 打开一个可见模型。
2. ZBrush 打开 `Zplugin > Plasticity Bridge`。
3. 点击 `Fetch From Plasticity`。
4. 确认生成：`C:\Users\Public\Documents\PlasticityZBrushBridge\plasticity_to_zbrush.obj`
5. 点击 `Import Fetched OBJ`，确认 mesh 出现在 ZBrush。

## Send To Plasticity

1. ZBrush 进入 `Transform:Edit`，选择当前 Tool。
2. 点击 `Send To Plasticity`。
3. 确认 Plasticity 出现/更新 mesh。
4. 再点一次，确认优先更新同一 object，而不是新建重复对象。

## 排查入口

- 日志：`C:\Users\Public\Documents\PlasticityZBrushBridge\bridge.log`
- metadata：`C:\Users\Public\Documents\PlasticityZBrushBridge\bridge_metadata.json`
- 导入 OBJ：`plasticity_to_zbrush.obj`
- 导出 OBJ：`zbrush_to_plasticity.obj`
