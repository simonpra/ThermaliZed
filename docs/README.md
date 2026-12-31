# ThermaliZed Documentation Index

Welcome to the ThermaliZed developer documentation. This directory contains in-depth references and tutorials for extending the application through plugins and custom visualizations.

---

## Plugin Development

- **[Plugin Developer Guide](./PLUGIN.md)**: The "Quickstart" guide. Start here if you want to start quickly.

---

## Core Architecture

Understanding the "Micro-Core" architecture is essential for building robust plugins.

- **[Application Context](app_context.md)**: The central brain of the app. Manages state, services, and the 30 FPS main loop.
- **[Event Bus & Pipelines](events.md)**: The communication hub. Explains Pub/Sub broadcasting and sequential data processing pipelines.

---

## Built-in Components

- **[Calibration System](CALIBRATION.md)**: Spatial gradient & flat-field (uniform capture) calibration workflows, practical tips, `.npz` auto-load persistence, and `CALIBRATION_PIPELINE` internals.
- **[Recorder & Playback](RECORDER.md)**: Recording the raw stream to `.trv`, timelapse, the file format, playback engine, Python API and the `read_trv.py` tool.
- **[Keybindings & Shortcuts](KEYBINDINGS.md)**: Complete reference for global menu shortcuts, playback/view keys, dialogs, and canvas mouse interactions.

---

## The HUD Engine

The HUD Engine is a high-level drawing wrapper designed specifically for thermal imaging overlays.

- **[HUD Engine Developer Guide](HUD_ENGINE.md)**: A technical reference for coordinate mapping, the layer system, and high-performance redraw patterns.

---

## HUD Masterclass (Tutorial Series)

A step-by-step guide to building advanced interactive thermal overlays.

1.  **[Introduction to the HUD](HUD/01-introduction.md)**: Core concepts and the rendering lifecycle.
2.  **[Plugin Setup](HUD/02-plugin-setup.md)**: Integrating the engine into your plugin boilerplate.
3.  **[Drawing Basics](HUD/03-drawing-basics.md)**: Working with text, boxes, and crosshairs.
4.  **[Layers & Clearing](HUD/04-layers-and-clearing.md)**: Managing visual depth and Z-ordering.
5.  **[Async Interaction](HUD/05-interaction-with-tickengine.md)**: Using the `TickEngine` for fluid mouse-hover effects.
6.  **[Performance & Best Practices](HUD/06-performance-and-best-practices.md)**: Optimizing your HUD for real-time 30 FPS use.
