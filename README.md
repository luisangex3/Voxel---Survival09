# VOSel - Survival

A low-poly voxel survival game built with **Rust + Bevy**, targeting Android first and desktop development builds.

> This repository is the clean foundation for the game. The project is intentionally organized around scalable systems rather than a throwaway prototype.

## Project goals

- Minecraft-inspired voxel world made from block-based terrain.
- Android-first controls and performance budgets for low-end devices.
- Chunk-based terrain architecture with procedural generation.
- Survival gameplay: gathering, crafting, building, health, hunger and day/night.
- Expandable biomes, caves, vegetation, creatures and structures.
- Save/load support and, later, multiplayer.
- Desktop builds for faster development and profiling.

## Current status

**Foundation stage.** The repository is being initialized. Core gameplay systems will be added in small, testable milestones.

## Technology

- Rust (stable toolchain)
- Bevy 0.20.1
- Cargo workspaces/modules as the codebase grows

Bevy is an open-source engine/framework. It is actively developed and can introduce breaking changes between releases, so this project pins its initial dependency line and will update deliberately.

## Development

Install Rust using [rustup](https://rustup.rs/), then run:

```bash
cargo run
cargo check
cargo test
```

## Planned architecture

- `game/`: game startup and application states
- `world/`: voxel data, chunks, generation and streaming
- `player/`: movement, camera and interaction
- `blocks/`: block registry and block definitions
- `survival/`: health, hunger, inventory and crafting
- `ui/`: HUD, menus and touch controls
- `save/`: versioned world persistence

See [ROADMAP.md](docs/ROADMAP.md) for milestones and [PERFORMANCE.md](docs/PERFORMANCE.md) for the Android performance strategy.

## License

No project license has been selected yet. Until one is added, all rights are reserved by the repository owner. Third-party dependencies retain their own licenses.
