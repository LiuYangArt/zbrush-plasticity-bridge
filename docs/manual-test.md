# Manual test

## 准备

1. 安装：`.\.venv\Scripts\python -m pip install -e .`
2. 安装 ZPlugin：`.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin`
3. 安装 GoZ app：`.\.venv\Scripts\python -m plasticity_zbrush_bridge install-goz-app`
4. 确认 Plasticity WebSocket server 已开启：`localhost:8980`
5. ZBrush reload：`C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`

## Plasticity To ZBrush

1. 在 Plasticity 打开一个可见模型。
2. ZBrush 打开 `Zplugin > Plasticity Bridge`。
3. 点击 `Import From Plasticity`。
4. 确认 `bridge.log` 出现 fetch 成功、GoZ 写入、object list 写入、ZBrush import script 启动。
5. 确认 `%PUBLIC%\Pixologic\GoZBrush\GoZ_ObjectList.txt` 指向最新 `PZB_*.GoZ`。
6. 确认 mesh 作为当前 Tool 的 SubTool 导入 ZBrush。

## Send To Plasticity

1. ZBrush 进入 `Transform:Edit`，选择当前 Tool。
2. 点击 `Send To Plasticity`。
3. 确认 Plasticity 出现/更新 mesh。
4. 再点一次，确认优先更新同一 object，而不是新建重复对象。

## 排查入口

- 日志：`C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\bridge.log`
- GoZ import result：`C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\results\import_from_plasticity_goz.json`
- OBJ send result：`C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\results\send_to_plasticity.json`
- metadata：`C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\bridge_metadata.json`
- GoZ object list：`C:\Users\Public\Pixologic\GoZBrush\GoZ_ObjectList.txt`
- GoZ artifacts：`C:\Users\Public\Pixologic\GoZProjects\Default\PZB_*.GoZ`
- 导出 OBJ：`C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\zbrush_to_plasticity.obj`
