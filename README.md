# Mesh Forge · Asset Audit for Blender

Check game-ready meshes inside Blender, before exporting them to your engine. Mesh Forge flags geometry, material and contact issues and offers a small set of conservative repairs **on copies**. It is a Blender add-on, not a separate 3D editor.

![Mesh Forge RC6 prototype in Blender 5.2.2 LTS on Windows: auditing the default cube](docs/mesh-forge-audit.gif)

## Install and try it

1. Download the installable ZIP from **Releases**. Do not unzip the add-on.
2. In Blender, open **Edit → Preferences → Add-ons → Install from Disk** and select the ZIP. Enable **Mesh Forge – Asset Audit**.
3. Select a mesh in Object Mode. In the 3D View, press **N** and open **Mesh Forge**.
4. Run **Auditoría integral (solo lectura)** for an overview, or **Auditar geometría** to check geometry alone. Unavailable checks are marked *skipped*, not passed. The GLB path is optional for a scene audit.

## What it checks

- Geometry, material/style rules and sampled contact checks.
- Rig and geometric anatomy diagnostics where a compatible rig is available. This public edition does not compare results against an OpenSim catalog; it is not an anatomical or safety certification.
- Conservative copy repairs for isolated vertices, unused and identity-duplicate material slots, and supported isolated zero-area faces. Unsupported situations may be refused.
- Static grouping and GLB inspection/comparison. The internal inspector complements, not replaces, the Khronos glTF Validator.

## Anatomy maps and symmetry

Select one armature in Object Mode. In **N → Mesh Forge → Anatomía**, choose your JSON map and click **Auditar proporciones y flexión**. Each key under `mapping` names a chain of three actual bone names in ancestor order. For example:

```json
{
  "mapping": {
    "brazo_L": ["upperarm.L", "forearm.L", "hand.L"],
    "brazo_R": ["upperarm.R", "forearm.R", "hand.R"]
  }
}
```

Symmetry uses the **chain keys**, not the bone names: a pair must share the same prefix and end in the exact suffixes `_L` and `_R` (case-sensitive). Unmatched chains are still measured, but do not count as symmetry pairs. A map with no matching pairs shows **Simetría no evaluada**; a paired map can show **0 alerts** if no segments exceed the tolerance.

In the JSON summary, `symmetry_status` is `evaluated` or `not_evaluated`, and `symmetry_pairs_compared` counts matched chains in pairs. The existing `symmetry_alerts` counts alerts **per segment** (two segments checked per pair). Zero alerts does not, by itself, establish that symmetry was checked.

## RC6 baseline validation (before the public packaging change)

| Environment | Evidence |
|---|---|
| Windows · Blender 5.2.2 LTS | 16/16 automated suites; interactive cube audit verified |
| Linux · Blender 4.3.2 | 16/16 automated suites |

[Scope and limits of the tests](docs/VALIDATION.md) · [Third-party references](THIRD_PARTY_NOTICES.md)

## Fuente y uso

El código del addon está en `mesh_forge/`. La interfaz incluye etiquetas en español. La auditoría es de solo lectura; las reparaciones compatibles generan copias. No actives varias versiones del complemento en el mismo perfil.


## License and credits

Mesh Forge by **Persei**. Original code: [GPL-3.0-or-later](LICENSE). See [copyright scope](COPYRIGHT.md) and [third-party notices](THIRD_PARTY_NOTICES.md). The OpenSim reference catalog is not bundled in this public edition. Download and use are free.
