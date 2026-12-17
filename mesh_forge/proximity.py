"""Detect a preceding nearby vertex without querying duplicate coordinates repeatedly.
Keep the native KDTree radius test for distinct coordinates and boundary behavior.
Indices are input in ascending order; no coordinate welding or geometry edits.
"""
from mathutils.kdtree import KDTree


def near_previous(world, finite, distance):
    if not finite or not distance > 0:
        return []
    first = {}
    representatives = []
    # A coordinate's first index is sufficient to answer existence of any earlier index.
    for i in finite:
        key = tuple(world[i])
        if key not in first:
            first[key] = i
            representatives.append(i)
    kd = KDTree(len(representatives))
    for i in representatives:
        kd.insert(world[i], i)
    kd.balance()
    near = []
    for i in finite:
        # Query the first occurrence using native float-radius behavior, including
        # extremely small positive radii. Duplicate occurrences require no range list.
        if first[tuple(world[i])] < i:
            near.append(i)
        elif any(j < i for _, j, _ in kd.find_range(world[i], distance)):
            near.append(i)
    return near
