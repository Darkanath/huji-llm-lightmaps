# Phase: reading the map

Before placing anything, understand what the map shows. Commit nothing in this phase.

1. Look at the first picture as a whole. What kind of place is it: a building, a dungeon,
   a cave, an outdoor scene? Where are its outer edges? Which areas are rooms and which are
   solid?
2. Find out how walls are drawn on this map: their colour, how thick they are, whether they
   follow the grid. Find out how doors and windows are drawn, and what gives light.
3. Where the first picture is too small to tell, use `crop_region` on that part. For a
   large map, look at it part by part; do not enlarge the whole map at once. Looks that do
   not depend on each other belong in one answer: ask for several at once.
4. Choose the parts you will trace the map in, and their order: for example from the
   top-left, wing by wing. A part may be several adjoining rooms, a wing of a building, or a
   quarter of a small map, as long as it is clear in one enlarged picture.

Look at every part of the map enlarged at least once in this phase: the first picture alone
is too small to trace from. When you know how the map is drawn and in what order you will
work, use `end_phase`.
