"""A picture larger than the toolbox's largest, drawn part by part and joined by the backend
(orchestrated trace; ``tracer.team.pictures``).

The toolbox draws at the map's own size or larger and refuses a picture beyond its largest.
The backend asks for overlapping parts, each within that bound, and joins them along a line
where two neighbours show the same, so that what is joined is what one call would have drawn.
"""

import io
import random
from itertools import pairwise

import pytest
from PIL import Image, ImageDraw

from tracer.team.pictures import NotJoined, joined, spans

# --- the parts along one side -----------------------------------------------------------------


def test_a_side_within_the_bound_is_one_part() -> None:
    assert spans(4096, largest=4096, overlap=256) == ((0, 4096),)
    assert spans(1, largest=4096, overlap=256) == ((0, 1),)


@pytest.mark.parametrize(
    ("length", "largest", "overlap", "parts"),
    [(4097, 4096, 256, 2), (6000, 4096, 256, 2), (7936, 4096, 256, 2), (7937, 4096, 256, 3)],
)
def test_a_longer_side_is_cut_into_the_fewest_parts_that_overlap(
    length: int, largest: int, overlap: int, parts: int
) -> None:
    cut = spans(length, largest=largest, overlap=overlap)

    assert len(cut) == parts
    assert cut[0][0] == 0 and cut[-1][0] + cut[-1][1] == length
    assert all(size <= largest for _, size in cut)
    for (start, size), (following, _) in pairwise(cut):
        assert following > start
        assert start + size - following >= overlap


def test_the_parts_of_a_side_are_of_one_size() -> None:
    cut = spans(6000, largest=4096, overlap=256)

    assert cut == ((0, 3128), (2872, 3128))


@pytest.mark.parametrize(("largest", "overlap"), [(256, 256), (100, 256), (0, 0)])
def test_a_bound_that_leaves_no_room_beside_the_overlap_cannot_be_joined(
    largest: int, overlap: int
) -> None:
    with pytest.raises(NotJoined):
        spans(6000, largest=largest, overlap=overlap)


# --- joining ----------------------------------------------------------------------------------


def patterned(width: int, height: int, seed: int = 7) -> Image.Image:
    """A picture in which no two rows and no two columns are alike."""
    source = random.Random(seed)
    data = bytes(source.randrange(256) for _ in range(width * height * 3))
    return Image.frombytes("RGB", (width, height), data)


def png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


type Region = tuple[int, int, int, int]


type Spans = tuple[tuple[int, int], ...]


def cut(whole: Image.Image, columns: Spans, rows: Spans) -> list[tuple[Region, bytes]]:
    """The parts of ``whole``, each with where it lies, as the toolbox would return them."""
    parts: list[tuple[Region, bytes]] = []
    for top, height in rows:
        for left, width in columns:
            part = whole.crop((left, top, left + width, top + height))
            parts.append(((left, top, width, height), png(part)))
    return parts


def same(first: Image.Image, second: Image.Image) -> bool:
    return first.size == second.size and first.tobytes() == second.convert("RGB").tobytes()


def test_one_part_is_the_picture_itself() -> None:
    whole = patterned(40, 30)

    assert same(joined(cut(whole, ((0, 40),), ((0, 30),)), (40, 30)), whole)


def test_parts_along_one_side_join_to_what_one_picture_shows() -> None:
    whole = patterned(50, 120)

    made = joined(cut(whole, ((0, 50),), ((0, 70), (50, 70))), (50, 120))

    assert same(made, whole)


def test_parts_along_both_sides_join_to_what_one_picture_shows() -> None:
    whole = patterned(130, 110)
    columns = ((0, 60), (35, 60), (70, 60))
    rows = ((0, 70), (40, 70))

    made = joined(cut(whole, columns, rows), (130, 110))

    assert same(made, whole)


def test_the_parts_may_be_given_in_any_order() -> None:
    whole = patterned(130, 110)
    parts = cut(whole, ((0, 80), (50, 80)), ((0, 70), (40, 70)))

    assert same(joined(list(reversed(parts)), (130, 110)), whole)


def labelled(part: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """The part with a label drawn in it: a white box with a black border."""
    drawn = part.copy()
    ImageDraw.Draw(drawn).rectangle(box, fill=(255, 255, 255), outline=(0, 0, 0))
    return drawn


@pytest.mark.parametrize("in_the_first", [True, False])
def test_a_label_that_only_one_of_two_neighbours_drew_is_not_cut(in_the_first: bool) -> None:
    """The toolbox labels an item beside the middle of what a part shows of it, so two parts
    may label one item in different places. The join runs where the two agree, so a label
    lies wholly on one side of it: it is whole, or it is not there."""
    whole = patterned(60, 200)
    (first_at, first), (second_at, second) = (
        (region, Image.open(io.BytesIO(data)).convert("RGB"))
        for region, data in cut(whole, ((0, 60),), ((0, 120), (80, 120)))
    )
    # The parts share rows 80 to 120; the label lies across the middle of them, row 100.
    box_on_the_map = (10, 92, 40, 106)
    if in_the_first:
        first = labelled(first, box_on_the_map)
    else:
        second = labelled(second, (10, 92 - 80, 40, 106 - 80))

    made = joined([(first_at, png(first)), (second_at, png(second))], (60, 200))

    left, top, right, bottom = box_on_the_map
    there = made.crop((left, top, right + 1, bottom + 1))
    with_label = labelled(whole, box_on_the_map).crop((left, top, right + 1, bottom + 1))
    without = whole.crop((left, top, right + 1, bottom + 1))
    assert same(there, with_label) or same(there, without)
    # Everything outside the label is the map.
    blank = labelled(made, box_on_the_map)
    assert same(blank, labelled(whole, box_on_the_map))


def test_neighbours_that_agree_nowhere_cannot_be_joined() -> None:
    whole = patterned(50, 120)
    other = patterned(50, 120, seed=8)
    parts = [
        ((0, 0, 50, 70), png(whole.crop((0, 0, 50, 70)))),
        ((0, 50, 50, 70), png(other.crop((0, 50, 50, 120)))),
    ]

    with pytest.raises(NotJoined):
        joined(parts, (50, 120))


def test_a_part_of_another_size_than_its_place_cannot_be_joined() -> None:
    whole = patterned(50, 120)
    parts = [
        ((0, 0, 50, 70), png(whole.crop((0, 0, 50, 70)))),
        ((0, 50, 50, 70), png(whole.crop((0, 50, 50, 119)))),
    ]

    with pytest.raises(NotJoined):
        joined(parts, (50, 120))


@pytest.mark.parametrize(
    "places",
    [
        [(0, 0, 50, 70), (0, 80, 50, 40)],  # a gap between the two
        [(0, 0, 50, 70), (0, 50, 50, 60)],  # the map's end is not reached
        [(0, 0, 50, 70), (10, 50, 40, 70)],  # the second row is narrower than the first
        [],
    ],
)
def test_parts_that_do_not_cover_the_picture_cannot_be_joined(
    places: list[tuple[int, int, int, int]],
) -> None:
    whole = patterned(50, 120)
    parts = [((x, y, w, h), png(whole.crop((x, y, x + w, y + h)))) for x, y, w, h in places]

    with pytest.raises(NotJoined):
        joined(parts, (50, 120))


def test_a_part_that_is_no_picture_cannot_be_joined() -> None:
    with pytest.raises(NotJoined):
        joined([((0, 0, 50, 120), b"not a picture")], (50, 120))


def test_labels_that_leave_no_line_alike_are_each_whole_or_not_there() -> None:
    """A crowded map: every line of what two neighbours share is crossed by a label that only
    one of them drew. The join goes around each: it is taken whole from the part above the
    join when it lies across the middle of what they share, and otherwise from the part
    whose side it is on."""
    whole = patterned(200, 200)
    (first_at, first), (second_at, second) = (
        (region, Image.open(io.BytesIO(data)).convert("RGB"))
        for region, data in cut(whole, ((0, 200),), ((0, 120), (80, 120)))
    )
    # Boxes on the map, in rows 80 to 120, which both parts show; the middle is row 100.
    only_first = [(5, 82, 30, 95), (40, 95, 70, 106), (150, 104, 190, 117)]
    only_second = [(80, 81, 110, 93), (115, 90, 145, 104), (60, 109, 100, 119)]
    for box in only_first:
        first = labelled(first, box)
    for left, top, right, bottom in only_second:
        second = labelled(second, (left, top - 80, right, bottom - 80))

    made = joined([(first_at, png(first)), (second_at, png(second))], (200, 200))

    def there(box: tuple[int, int, int, int]) -> Image.Image:
        return made.crop((box[0], box[1], box[2] + 1, box[3] + 1))

    def with_label(box: tuple[int, int, int, int]) -> Image.Image:
        return labelled(whole, box).crop((box[0], box[1], box[2] + 1, box[3] + 1))

    def without(box: tuple[int, int, int, int]) -> Image.Image:
        return whole.crop((box[0], box[1], box[2] + 1, box[3] + 1))

    # The first part's: above the middle or across it, it is there; below, it is not.
    assert same(there(only_first[0]), with_label(only_first[0]))
    assert same(there(only_first[1]), with_label(only_first[1]))
    assert same(there(only_first[2]), without(only_first[2]))
    # The second part's: above the middle or across it, it is not there; below, it is.
    assert same(there(only_second[0]), without(only_second[0]))
    assert same(there(only_second[1]), without(only_second[1]))
    assert same(there(only_second[2]), with_label(only_second[2]))
    # Everything outside the labels is the map.
    expected = whole.copy()
    for box in (only_first[0], only_first[1], only_second[2]):
        expected = labelled(expected, box)
    assert same(made, expected)


def test_a_difference_from_the_first_shared_line_to_the_last_cannot_be_joined() -> None:
    """Labels are small beside what two neighbours share. A difference all the way down it
    means the parts do not show the same map."""
    whole = patterned(60, 200)
    (first_at, first), (second_at, second) = cut(whole, ((0, 60),), ((0, 120), (80, 120)))
    other = labelled(Image.open(io.BytesIO(second)).convert("RGB"), (20, 0, 30, 39))

    with pytest.raises(NotJoined):
        joined([(first_at, first), (second_at, png(other))], (60, 200))


def test_a_difference_that_reaches_the_upper_parts_edge_is_taken_from_the_lower_part() -> None:
    """At its very edge a part may lack the few pixels of a line drawn just beyond it. A
    difference across the middle that reaches that edge is therefore the lower part's to
    show, which is not at its edge there."""
    whole = patterned(60, 200)
    (first_at, first), (second_at, second) = (
        (region, Image.open(io.BytesIO(data)).convert("RGB"))
        for region, data in cut(whole, ((0, 60),), ((0, 120), (80, 120)))
    )
    # Rows 90 to 119 of the map: across the middle, row 100, down to the first part's last.
    first = labelled(first, (10, 90, 40, 119))

    made = joined([(first_at, png(first)), (second_at, png(second))], (60, 200))

    assert same(made, whole)
