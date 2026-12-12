# Phase: placing portals

Place a portal in every opening you left in the walls that is a door, a gate or a window.

For each one:

1. Look at it closely with `crop_region` if you have not, with the walls drawn over it by
   `overlay_geometry` (the committed items drawn too), so that you see the two wall ends
   the portal lies between.
2. A portal is a straight piece from one side of the opening to the other, in the line of
   the wall. Its two ends are the ends of the walls on either side: use exactly the points
   you committed those walls with, so that the portal closes the opening and leaves no gap.
3. Draw your draft portals with `overlay_geometry` and look: does each one span its opening
   and nothing more?
4. Use `commit_portals`. As with walls, a commit is final.

An archway or a gap with no door in it is not a portal: leave it open. A window is a portal.
If the map has no doors or windows, commit nothing here.

When every portal is committed, use `end_phase`.
