from pathlib import Path

import pytest

from pip_agent.ldraw import LDrawLibrary
from pip_agent.palette import load_palette
from pip_agent.rebuild_box import inventory_csv, main, model_inventory, plan_box
from src.utils.parts_catalog import PartsCatalog, PartsUnavailable


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("LDRAW_DIR", str(tmp_path))
    (tmp_path / "parts").mkdir()
    for part in ("3001", "3002"):
        (tmp_path / "parts" / (part + ".dat")).write_text("0 Brick\n")
    (tmp_path / "LDConfig.ldr").write_text(
        "0 !COLOUR Red CODE 4 VALUE #ff0000 EDGE #000000\n"
        "0 !COLOUR Blue CODE 1 VALUE #0000ff EDGE #000000\n"
    )
    return LDrawLibrary()


def row(color, name="3001.dat", x=0):
    return f"1 {color} {x} 0 0 1 0 0 0 1 0 0 0 1 {name}\n"


def write(path: Path, text):
    path.write_text(text)
    return path


def test_alternatives_fit_one_finite_palette(tmp_path, library):
    first = write(tmp_path / "a.ldr", row(4) + row(4, x=100) + row(1, x=200))
    second = write(tmp_path / "b.ldr", row(4) + row(1, "3002.dat", 100))
    box, sizes = plan_box([first, second], library)
    assert sizes == [3, 2]
    assert box == {("3001", 4): 2, ("3001", 1): 1, ("3002", 1): 1}
    stock = inventory_csv(box)
    assert stock == inventory_csv(plan_box([second, first, first], library)[0])
    palette = load_palette(library, inventory_csv=stock)
    assert palette.quantity_limit("3001", 4) == 2
    assert not palette.allows("3002", 4)
    catalog = PartsCatalog.from_csv(stock)
    for path in (first, second):
        catalog.validate(model_inventory(path, library))
    with pytest.raises(PartsUnavailable):
        catalog.validate({("3001", 4): 3})


def test_multiple_submodel_instances_inherit_their_own_colors(tmp_path, library):
    path = write(tmp_path / "parts.mpd", "0 FILE top.ldr\n" + row(4, "unit.ldr") +
                 row(1, "unit.ldr", 200) + "0 FILE unit.ldr\n" + row(16) + row(4, x=100))
    assert model_inventory(path, library) == {("3001", 4): 3, ("3001", 1): 1}


@pytest.mark.parametrize("bad", [row(16), row(24), row(999), row(4, "9999.dat"),
                                 row(4, "missing.ldr"), "1 4 bad row\n", "0 empty\n"])
def test_unresolved_parts_fail_the_whole_box(tmp_path, library, bad):
    with pytest.raises(ValueError):
        plan_box([write(tmp_path / "good.ldr", row(4)), write(tmp_path / "bad.ldr", bad)], library)


def test_catalog_gate_and_machine_readable_output(tmp_path, library, capsys):
    model = write(tmp_path / "two.ldr", row(4) + row(4, x=100))
    catalog = tmp_path / "stock.csv"
    header = "part_id,color_id,max_quantity\n"
    write(catalog, header + "3001,4,1\n")
    with pytest.raises(SystemExit) as error:
        main([str(model), "--catalog", str(catalog)])
    assert error.value.code == 2
    assert capsys.readouterr().out == ""
    write(catalog, header + "3001,4,2\n")
    main([str(model), "--catalog", str(catalog)])
    assert capsys.readouterr().out == header + "3001,4,2\n"
