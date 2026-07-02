# Plasticity ZBrush Bridge

A simple one-shot mesh bridge between **Plasticity** and **ZBrush**.

Use it to quickly move meshes between both apps without setting up live sync.

## Features

- **Import From Plasticity** — bring visible Plasticity meshes into ZBrush.
- **Send To Plasticity** — send the current ZBrush mesh back to Plasticity.
- **Open Log** — quickly check bridge logs if something goes wrong.
- Built for manual, reliable mesh transfer between Plasticity and ZBrush.

## Compatibility

- **ZBrush 2022**
- **ZBrush 2026**
- Windows only

## Installation

1. Download the ZIP file.
2. Close ZBrush.
3. Extract the ZIP.
4. Copy the extracted contents into your ZBrush plugin folder:

```text
ZBrush\ZStartup\ZPlugs64
```

For example:

```text
C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64
```

5. Restart ZBrush.
6. Open the **ZPlugin** menu and find **Plasticity ZBrush Bridge**.

## Notes

Plasticity must be running before using the import/export buttons. In Plasticity, go to **Preferences → Server**, enable the **WebSocket Server**, and keep the default port set to **8980**.

This is a one-shot bridge, not a live-link system.
