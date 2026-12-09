"""The picture of each record, for the lists that name records (#56): the file chosen for it, as a URL to show.

A record's picture is the image chosen in its `main` slot, else `icon`, else the first other slot with an image;
with no image, the first chosen 3D file (the page draws a still of it). A record with nothing chosen, or whose
chosen file is gone, has no entry, and the list shows its initials.
"""

from pathlib import Path
from typing import Any
from urllib.parse import quote

from authoring.run_view import media_type
from core.errors import NotFound
from core.world import World
from export import provenance

PREFERRED = ("main", "icon")
MODEL_TYPES = (".glb", ".gltf")


def _type(candidate: str) -> str | None:
    if candidate.lower().endswith(MODEL_TYPES):
        return "model"
    kind = media_type(candidate.rpartition("/")[2])
    return "image" if kind and kind.startswith("image/") else None


def _slot_order(slots: list[str]) -> list[str]:
    return [s for s in PREFERRED if s in slots] + sorted(s for s in slots if s not in PREFERRED)


def pictures(world: World, runs_root: Path, kind: str | None = None) -> dict[str, dict[str, str]]:
    """Entity id to `{url, type, slot}` for the records of `kind` (all kinds when None) that have a picture."""
    found: dict[str, dict[str, str]] = {}
    base = f"/api/v1/projects/{quote(world.project.slug, safe='')}/entities"
    for entity in world.list_entities(kind, include_archived=True):
        chosen = world.chosen(entity["id"])
        options: list[tuple[int, str, dict[str, Any]]] = []
        for slot in _slot_order(list(chosen)):
            what = _type(chosen[slot]["candidate"])
            if what is None:
                continue
            try:
                provenance.candidate_file(
                    runs_root, chosen[slot]["run_id"], chosen[slot]["candidate"]
                )
            except NotFound:
                continue
            options.append((0 if what == "image" else 1, slot, chosen[slot]))
        if not options:
            continue
        _, slot, choice = min(
            options, key=lambda o: o[0]
        )  # min is stable: the first slot of the best type
        found[entity["id"]] = {
            "type": _type(choice["candidate"]) or "image",
            "slot": slot,
            "url": f"{base}/{quote(entity['id'], safe='')}/chosen/{quote(slot, safe='')}/file"
            f"?v={quote(str(choice['chosen_at']), safe='')}",
        }
    return found
