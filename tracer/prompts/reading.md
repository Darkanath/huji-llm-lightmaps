# Phase: reading the map

Before placing anything, understand what the map shows. Commit nothing in this phase.

1. Look at the first picture as a whole. What kind of place is it: a building, a dungeon,
   a cave, an outdoor scene? Where are its outer edges? Which areas are rooms and which are
   solid?
2. Find out how walls are drawn on this map: their colour, how thick they are, whether they
   follow the grid. Find out how doors and windows are drawn, and what gives light.
3. Where the first picture is too small to tell, use `crop_region` on that part. For a
   large map, look at it part by part, a few cells more than a room at a time; do not
   enlarge the whole map at once.
4. Decide the order in which you will trace: for example the outer walls first, then room by
   room from the top-left.

Keep this phase short: a few looks are enough. When you know how the map is drawn and in
what order you will work, use `end_phase`.
