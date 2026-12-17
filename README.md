# Mesh Forge · Auditoría de recursos para Blender

[Español](#español) · [English](#english)

## Español

Revisa tus mallas para videojuegos en Blender antes de exportarlas al motor. Mesh Forge detecta problemas de geometría, materiales y contactos. Las reparaciones compatibles se aplican **sobre copias**. Es un complemento de Blender, no un editor 3D independiente.

![Prototipo RC6: auditoría del cubo en Blender 5.2.2 LTS para Windows](docs/mesh-forge-audit.gif)

### Instalación y primera prueba

1. Descarga el ZIP instalable desde [Releases](https://github.com/desechohDesHumumano25-code/Mesh-Forge/releases). No lo descomprimas.
2. En Blender, ve a **Editar → Preferencias → Complementos → Instalar desde disco**. Selecciona el ZIP y activa **Mesh Forge – Asset Audit**.
3. Selecciona una malla en modo Objeto. En la vista 3D, pulsa **N** y abre **Mesh Forge**.
4. Usa **Auditoría integral (solo lectura)** para una revisión general o **Auditar geometría** para revisar solo la geometría. Las comprobaciones que no se pueden ejecutar se marcan como omitidas. Para auditar la escena no hace falta indicar un archivo GLB.

### Qué revisa

- Geometría, reglas de materiales y estilo, y contactos por muestreo.
- Rig y anatomía geométrica si hay un rig compatible. La edición pública no compara los resultados con un catálogo de OpenSim ni certifica la anatomía o la seguridad.
- Reparaciones conservadoras sobre copias: vértices aislados, ranuras de material sin uso o duplicadas por identidad y algunas caras aisladas de área cero. Puede rechazar casos no compatibles.
- Agrupación estática e inspección y comparación de GLB. Su inspector complementa el validador glTF de Khronos; no lo sustituye.

### Mapas de anatomía y simetría

Selecciona un esqueleto en modo Objeto. En **N → Mesh Forge → Anatomía**, elige el mapa JSON y pulsa **Auditar proporciones y flexión**. Cada clave de `mapping` contiene los nombres reales de tres huesos en orden de ascendencia. Consulta el ejemplo JSON en la sección en inglés.

La simetría se compara por las **claves de las cadenas**, no por los nombres de los huesos. Cada par debe compartir prefijo y terminar exactamente en `_L` y `_R`, respetando mayúsculas y minúsculas. Las cadenas sin pareja se miden, pero no cuentan como pares. Si no se encontró ningún par, aparece **Simetría no evaluada**. Si se compararon pares y ningún segmento supera la tolerancia, puede haber **0 alertas**.

En el resumen JSON, `symmetry_status` indica `evaluated` o `not_evaluated`. `symmetry_pairs_compared` indica cuántos pares se compararon y `symmetry_alerts` cuenta alertas **por segmento** (dos segmentos por par). Cero alertas no demuestra por sí solo que se haya revisado la simetría.

### Validación de la base RC6

| Entorno | Evidencia |
|---|---|
| Windows · Blender 5.2.2 LTS | 16/16 pruebas automatizadas y auditoría interactiva del cubo |
| Linux · Blender 4.3.2 | 16/16 pruebas automatizadas |

Estas pruebas corresponden a la base anterior al cambio de empaquetado público. Consulta el [alcance de las pruebas](docs/VALIDATION.md) y los [avisos de terceros](THIRD_PARTY_NOTICES.md).

### Código, licencia y créditos

El código está en `mesh_forge/`. La interfaz incluye etiquetas en español. Las auditorías son de solo lectura; las reparaciones compatibles generan copias. No actives varias versiones del complemento en el mismo perfil.

Mesh Forge es de **Persei**. El código original se distribuye bajo [GPL-3.0-or-later](LICENSE). Consulta el [alcance de los derechos de autor](COPYRIGHT.md) y los [avisos de terceros](THIRD_PARTY_NOTICES.md). Esta edición no incluye el catálogo de OpenSim. La descarga y el uso son gratuitos.

## English

Check game-ready meshes inside Blender, before exporting them to your engine. Mesh Forge flags geometry, material and contact issues and offers a small set of conservative repairs **on copies**. It is a Blender add-on, not a separate 3D editor.

![Mesh Forge RC6 prototype in Blender 5.2.2 LTS on Windows: auditing the default cube](docs/mesh-forge-audit.gif)

### Install and try it

1. Download the installable ZIP from **Releases**. Do not unzip the add-on.
2. In Blender, open **Edit → Preferences → Add-ons → Install from Disk** and select the ZIP. Enable **Mesh Forge – Asset Audit**.
3. Select a mesh in Object Mode. In the 3D View, press **N** and open **Mesh Forge**.
4. Run **Auditoría integral (solo lectura)** for an overview, or **Auditar geometría** to check geometry alone. Unavailable checks are marked *skipped*, not passed. The GLB path is optional for a scene audit.

### What it checks

- Geometry, material/style rules and sampled contact checks.
- Rig and geometric anatomy diagnostics where a compatible rig is available. This public edition does not compare results against an OpenSim catalog; it is not an anatomical or safety certification.
- Conservative copy repairs for isolated vertices, unused and identity-duplicate material slots, and supported isolated zero-area faces. Unsupported situations may be refused.
- Static grouping and GLB inspection/comparison. The internal inspector complements, not replaces, the Khronos glTF Validator.

### Anatomy maps and symmetry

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

### RC6 baseline validation (before the public packaging change)

| Environment | Evidence |
|---|---|
| Windows · Blender 5.2.2 LTS | 16/16 automated suites; interactive cube audit verified |
| Linux · Blender 4.3.2 | 16/16 automated suites |

[Scope and limits of the tests](docs/VALIDATION.md) · [Third-party references](THIRD_PARTY_NOTICES.md)

### Source and use

The add-on source is in `mesh_forge/`. The interface includes Spanish labels. Audits are read-only; supported repairs create copies. Do not enable multiple versions of the add-on in the same profile.


### License and credits

Mesh Forge by **Persei**. Original code: [GPL-3.0-or-later](LICENSE). See [copyright scope](COPYRIGHT.md) and [third-party notices](THIRD_PARTY_NOTICES.md). The OpenSim reference catalog is not bundled in this public edition. Download and use are free.
