"""Plan one exact inventory for alternative builds, taken apart between designs.

From backend, run python -m pip_agent.rebuild_box first.ldr second.mpd > box.csv
The output can be passed straight to Options(inventory_csv=...). The counts
describe the digital designs. No supplier stock, safety or stability is implied.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from src.utils.ldraw_upload import MAX_UPLOAD_BYTES, normalize_ldraw_upload
from src.utils.parts_catalog import MAX_CATALOG_BYTES, PartsCatalog

from .kit import MAX_PLACEMENTS
from .ldraw import LDrawLibrary
from .palette import RESERVED_COLORS

Counts = Counter[tuple[str, int]]


def model_inventory(path: Path, library: LDrawLibrary) -> Counts:
    """Use the same import and submodel expansion as the instruction engine."""
    from src.utils.pip_source_model import read_source_build

    with path.open("rb") as source:
        text = normalize_ldraw_upload(path.name, source.read(MAX_UPLOAD_BYTES + 1), instructions=True)
    build = read_source_build(text, MAX_PLACEMENTS, instruction_upload=True)
    counts = Counter((p.part, p.color) for p in build.placements)
    for part, color in counts:
        if color in RESERVED_COLORS or color not in library.colors() or not library.has_part(part):
            raise ValueError(f"{path.name}: unresolved part or color: {part}/{color}")
    return counts


def plan_box(models: Iterable[Path], library: LDrawLibrary) -> tuple[Counts, list[int]]:
    """The minimum exact box contains the peak simultaneous use of each lot."""
    box: Counts = Counter()
    sizes = []
    for path in models:
        counts = model_inventory(path, library)
        sizes.append(sum(counts.values()))
        box |= counts
    if not sizes:
        raise ValueError("Supply at least one model")
    return box, sizes


def inventory_csv(box: Counts) -> str:
    """Emit finite limits for the generation palette, without supplier metadata."""
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["part_id", "color_id", "max_quantity"])
    for (part, color), count in sorted(box.items()):
        writer.writerow([part, color, count])
    return output.getvalue()


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path, nargs="+", help="Alternative .ldr, .mpd or .io builds")
    parser.add_argument("--catalog", type=Path, help="Require coverage in a PartsCatalog CSV, including quantity limits")
    args = parser.parse_args(argv)
    try:
        box, sizes = plan_box(args.models, LDrawLibrary())
        if args.catalog:
            with args.catalog.open("rb") as source:
                catalog = PartsCatalog.from_csv(source.read(MAX_CATALOG_BYTES + 1).decode("utf-8-sig"))
            catalog.validate(box)
        result = inventory_csv(box)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    total = sum(box.values())
    print(f"{len(sizes)} builds, one at a time: {total} pieces in {len(box)} lots. "
          f"Separate builds: {sum(sizes)} pieces. Reused: {sum(sizes) - total}.", file=sys.stderr)
    sys.stdout.write(result)


if __name__ == "__main__":
    main()
