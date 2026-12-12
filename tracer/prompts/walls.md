# Phase: tracing walls

Trace every wall of the map. Work through the map one part at a time, taking the parts you
chose in the first phase in the order you decided, and take each part through all of the
steps below before starting the next. A part may be several adjoining rooms, a wing of a
building, or a quarter of a small map: as large as is still clear in one enlarged picture.
Do not work room by room when several rooms are clear together.

The walls of a normal map should take well under half of your steps. To keep to that, ask
for several actions in one answer whenever they do not depend on each other: the candidate
lines and the enlarged picture of one part, or the pictures of two parts. Actions that need
the result of an earlier one, such as drawing drafts you have not yet joined, wait for the
next answer.

For each part:

1. **Ask for candidate lines.** Use `detect_segments` on the region of this part, with
   the shortest line worth having (half a cell is a good start). It returns straight lines
   found in the picture, strongest first, with their ends in grid cells. They are hints
   only. If you have not yet looked at this part closely, ask for
   `crop_region` of the same region in the same answer, so that you can compare the lines
   with the picture.
2. **Choose.** Go through the candidates against the picture and keep only those that lie
   on a drawn wall. Drop lines that follow floor tiles, furniture, shadows, stairs, text or
   the grid itself. Add by hand any wall the candidates missed, reading its ends off the
   enlarged picture. Leave an opening wherever there is a door or a window: the wall ends at
   one side of it and starts again at the other. Give every wall you keep its identifier
   now.
3. **Tidy the drafts.** Where a wall plainly follows the grid, use `snap_points` on its
   ends. Where one wall came out in several pieces lying in one line, use `merge_segments`.
4. **Join ends.** Use `join_endpoints` on the drafts of this part, so that every corner is
   closed and no end stops just short of the wall it should touch. Read what it reports as
   moved or removed, and use the adjusted walls from here on. Where a draft should meet a
   wall you committed earlier, give the draft's end that wall's exact end point yourself:
   committed walls do not move.
5. **Draw the drafts over the map and look.** Use `overlay_geometry` with your drafts, on
   the region of this part, with the committed items drawn too. Then look at the picture you
   get back: does every line lie on a drawn wall, for its whole length? Is any wall of this
   part missing? Does any line cross a doorway or cut through a room? Do the corners close,
   and do the new walls meet the ones already committed? If something is wrong, correct the
   drafts and draw them again. Do not commit what you have not seen drawn.
6. **Commit.** Only when the picture is right, use `commit_walls` with the walls of this
   part. A commit is final: a committed wall cannot be moved or removed, so a wall you are
   unsure of is better looked at again than committed.

Then go on to the next part. Do not wait until the whole map is drafted before committing:
commit part by part, so that what is done is kept if the trace is stopped.

Portals and light sources have their own phases after this one; leave them for now, but
remember where the openings are.

When every wall of the map is committed, use `end_phase`.
