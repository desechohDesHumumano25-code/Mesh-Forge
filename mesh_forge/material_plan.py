"""Pure planning for duplicate material references. No Blender mutation.
Tokens must represent actual datablock identity, not names or shader similarity.
None denotes an empty slot. Distinct empty slots are not consolidated.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Plan:
    kept_indices: tuple
    remap: tuple
    face_indices: tuple
    removed_indices: tuple

def plan_duplicate_slots(slots, face_indices):
    slots, face_indices = tuple(slots), tuple(face_indices)
    if not slots or not face_indices:
        raise ValueError("no_material_slots_or_surface")
    if any(s is not None and (type(s) is not int or s <= 0) for s in slots):
        raise ValueError("invalid_material_identity")
    if any(type(i) is not int or not 0 <= i < len(slots) or slots[i] is None for i in face_indices):
        raise ValueError("invalid_or_empty_used_slot")
    first, kept, remap, removed = {}, [], [], []
    for i, s in enumerate(slots):
        if s is not None and s in first:
            remap.append(first[s])
            removed.append(i)
        else:
            remap.append(len(kept))
            if s is not None:
                first[s] = len(kept)
            kept.append(i)
    new_faces = tuple(remap[i] for i in face_indices)
    if tuple(slots[kept[i]] for i in new_faces) != tuple(slots[i] for i in face_indices):
        raise RuntimeError("material_assignment_changed")
    return Plan(tuple(kept),tuple(remap),new_faces,tuple(removed))
