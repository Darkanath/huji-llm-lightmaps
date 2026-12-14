"""The export: a Universal VTT file built and validated by the toolbox (task T025; FR-030,
FR-051 to FR-057; plan.md "Export").

The file is the toolbox's from its first byte to its last. This module asks ``assemble_uvtt``
for it, with the working image, the confirmed grid and the committed items; asks
``validate_uvtt`` whether it is valid; and only then reads the document from the shared store
and gives its bytes on, unchanged. It never builds, parses or edits the file, and the model
has no part in it. Anything else than a valid file is ``ExportUnavailable``: the toolbox
reporting a problem, failing, being out of reach, or the document not being in the store.

**Its geometry is the items on the map and nothing else** (FR-030; orchestrated trace, spec
FR-051). ``build_export`` is given the items on the map, the single agent's
``CommittedItems`` or the team's ``MapItems``, and reads nothing besides: a draft has no
place it could be read from. For the team these are the items on the map when the trace
ended, however it ended, provisional and accepted alike: a state is not asked about and no
item is left out for it. It also holds the toolbox to that: the numbers of walls, portals and
light sources the toolbox says it wrote must be the numbers on the map, and the grid must be
the confirmed one.

**Whether the file is complete** is not decided here: the route marks it from
``TraceRun.export_complete``, complete only after a completed trace in which no tile failed
(orchestrated trace, data-model.md section 11).

It is built again at each request and nothing of it is kept, so it goes with the trace it was
built from, and a restart of the toolbox between a trace and a download costs nothing.
"""

import asyncio
import logging
from collections.abc import Mapping
from urllib.parse import quote

from tracer.agent.toolbox_actions import (
    Supplied,
    ToolboxCall,
    assemble_uvtt_call,
    validate_uvtt_call,
)
from tracer.fixed import DOCUMENT_EXTENSION
from tracer.store import Store, StoreError
from tracer.toolbox import Toolbox, ToolboxError, ToolFailed
from tracer.trace.committed import ItemsOnTheMap

log = logging.getLogger("tracer.export")

COMPLETENESS_HEADER = "Lightmaps-Export-Completeness"
"""The contract's header saying whether the file holds a completed trace or part of one."""


class NothingToExport(Exception):
    """Nothing is on the map, so there is no file to give (FR-055)."""


class ExportUnavailable(Exception):
    """No valid file could be had from the toolbox (FR-053). The text is for the log only."""


def export_file_name(map_file_name: str) -> str:
    """The exported file's name (FR-057): the map's name without its extension, then the
    export's own. The extension is what follows the last dot; a name without a dot, or whose
    only dot is its first character, has none and is kept whole."""
    stem, dot, _ = map_file_name.rpartition(".")
    base = stem if dot and stem else map_file_name
    return f"{base}.{DOCUMENT_EXTENSION}"


def content_disposition(file_name: str) -> str:
    """The ``Content-Disposition`` that has the file saved under ``file_name`` (RFC 6266).

    A header holds ASCII only. ``filename`` gives the name with every character it cannot
    hold as it is (any outside printable ASCII, the quote and the backslash) replaced by an
    underscore. When that changed the name, ``filename*`` gives the name itself,
    percent-encoded as UTF-8 (RFC 8187), which a browser prefers.
    """
    fallback = "".join(
        character
        if character.isascii() and character.isprintable() and character not in '"\\'
        else "_"
        for character in file_name
    )
    header = f'attachment; filename="{fallback}"'
    if fallback != file_name:
        header += f"; filename*=UTF-8''{quote(file_name, safe='')}"
    return header


async def _ask(toolbox: Toolbox, call: ToolboxCall) -> Mapping[str, object]:
    """The tool's output, or ``ExportUnavailable`` when it gave none."""
    try:
        outcome = await toolbox.call(call.tool, call.arguments)
    except ToolboxError as error:
        raise ExportUnavailable(f"{call.tool}: {type(error).__name__}") from error
    if isinstance(outcome, ToolFailed):
        raise ExportUnavailable(f"{call.tool} failed: {outcome.code}")
    return outcome.output


async def build_export(
    toolbox: Toolbox, store: Store, supplied: Supplied, committed: ItemsOnTheMap
) -> bytes:
    """The bytes of a valid Universal VTT file of the items on the map (``committed``: every
    one of them, whatever its state), as the toolbox wrote them. ``NothingToExport`` with
    nothing on the map; ``ExportUnavailable`` otherwise when no valid file could be had."""
    if committed.count == 0:
        raise NothingToExport
    built = await _ask(toolbox, assemble_uvtt_call(supplied, committed))
    document_id = built.get("document_id")
    if not isinstance(document_id, str):
        raise ExportUnavailable("assemble_uvtt named no document")
    if built.get("grid_unconfirmed") is not False:
        raise ExportUnavailable("assemble_uvtt did not build from the confirmed grid")
    wrote = (built.get("walls"), built.get("doors"), built.get("lights"))
    asked = (len(committed.walls), len(committed.portals), len(committed.lights))
    if wrote != asked:
        raise ExportUnavailable(
            f"assemble_uvtt wrote {wrote} walls, portals and lights; {asked} are on the map"
        )
    try:
        check = validate_uvtt_call(document_id)
    except ValueError as error:
        raise ExportUnavailable("assemble_uvtt named no document of the store") from error
    checked = await _ask(toolbox, check)
    if checked.get("valid") is not True or checked.get("problems") != []:
        raise ExportUnavailable("validate_uvtt found the document not valid")
    try:
        return await asyncio.to_thread(store.read_document, document_id)
    except StoreError as error:
        raise ExportUnavailable(f"the document: {type(error).__name__}") from error
