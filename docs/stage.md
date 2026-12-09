# The Stage

The Stage page (`/stage`) sets models beside each other on a lit ground, so you can see them in
combination before they are in a game. Nothing is written outside the Studio: a scene is a record.

## A scene is a record

A scene is an entity of the `scene` kind (family `stage`), a built-in kind every project has (`core/builtin_kinds/`) unless its own `kinds/` defines the id. Its data:

| Field | Meaning |
| --- | --- |
| `name` | Required. |
| `brief`, `tags` | Optional, as for any kind. |
| `pieces` | Up to 200 pieces, listed below. |

Each piece is `{id, entity, slot, position, rotation, scale}`:

- `entity` is the id of the entity whose 3D file the piece shows.
- `slot` is `chosen`, which follows the entity's chosen 3D file (so a new choice changes the scene
  without editing it), or `candidate:<run>/<file>`, which pins one candidate of an attached run.
- `position` is in metres (x, y up, z), `rotation` in degrees about x, y, z, and `scale` per axis
  (0.001 to 1000). A model's base sits on its origin, so `y = 0` is the ground.

Saving goes through the entity revisions API (`PUT /api/v1/projects/{slug}/entities/{id}`), so a scene
has a history, and a bad value is refused with 422 and a pointer such as `/data/pieces/0/scale/0`.

## The page

- Pick or make a scene. A piece is added from an entity that has a chosen 3D file or a 3D candidate;
  an entity with neither says so.
- Click a piece in the list, or click it in the view, to select it. The Move, Rotate and Scale buttons
  switch the gizmo; the number fields beside the list set a value exactly, and keep it inside the
  schema's range.
- The view has one default light rig (a sky light, a shadow-casting key light and a fill), a matte
  ground and a one-metre grid. Drag empty space to orbit, scroll to zoom, and Reset view frames all
  the pieces.
- Leaving with unsaved changes asks first.

Out of this slice: custom lights, writing a scene to a game, snapping, multi-select and animation.
