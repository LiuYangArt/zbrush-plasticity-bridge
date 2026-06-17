# Postmortem: ZPlugin load failure

## Symptom
ZBrush startup showed: `ZScript skipped due to error in its content: PlasticityZBrushBridge`.

## Root cause
`install-zplugin` copied plain ZScript text to `PlasticityZBrushBridge.zsc`. ZBrush expects `.zsc` in `ZStartup/ZPlugs64` to be compiled plugin content, not raw text.

## Fix
`install-zplugin` now installs `PlasticityZBrushBridge.txt` source and archives invalid `PlasticityZBrushBridge.zsc` files. The source can be loaded from ZBrush's ZScript palette to let ZBrush generate a real `.zsc`.

## Regression coverage
`tests/test_zplugin_install.py` verifies legacy `.txt` and invalid `.zsc` files are archived and the source `.txt` is installed.

## Verification
- `.\.venv\Scripts\python -m compileall -q src`
- `.\.venv\Scripts\python -m unittest discover -s tests -v`
- `.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin`
