# Phase: placing light sources

Place a light source on everything drawn on the map that gives light: torches and sconces on
walls, lanterns, candles, chandeliers, braziers, fireplaces, campfires, glowing crystals or
pools, magical lights.

1. Go over the map again for them, enlarging with `crop_region` where the first picture is
   too small to tell. Light sources are small: look room by room.
2. A light source is one point, at the centre of the thing that glows. For a torch on a wall,
   put the point just inside the room, a little off the wall, not on the wall's line: a light
   exactly on a wall may shine to the wrong side.
3. Use `overlay_geometry` with your draft light sources and the committed items to check
   that each point is where the picture shows the light, and on the right side of the walls.
4. Use `commit_lights`. A commit is final. You give only the position; how far a light
   reaches is set by the application.

Do not place a light where none is drawn, and do not light a room merely because it is a
room. If the map shows no light sources, commit none.

When every light source is committed, use `end_phase`.
