"""The functions of the page *A table of wells*, on the rows that a table of a field has.

``tests/test_docs_examples.py`` runs the page and holds what it prints. Here its functions
are given what the page does not show: a missing value, a table of no rows, and the pieces
in which Spark gives a table. The functions of the catalog, which the page *rodlift on
Databricks* has, run here as Python, which their bodies are. They need pandas, which the job
``crosscheck`` of the CI has.
"""

from __future__ import annotations

import importlib.util
import re
import textwrap
import warnings
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, pressure_traverse

PAGE = Path(__file__).resolve().parents[1] / "docs" / "tables.md"
CATALOG = PAGE.with_name("databricks.md")
if not PAGE.is_file() or importlib.util.find_spec("pandas") is None:
    pytest.skip("needs the documentation and pandas", allow_module_level=True)
pd: Any = importlib.import_module("pandas")


@pytest.fixture(scope="module")
def page() -> dict[str, Any]:
    """The names that the page defines, with the function that it gives to Spark."""
    names: dict[str, Any] = {}
    for block in re.findall(r"```python\n(.*?)```", PAGE.read_text(encoding="utf-8"), re.DOTALL):
        exec(block.partition("wells = spark.")[0], names)
    return names


def test_a_missing_value_is_an_error_of_its_row_alone(page: dict[str, Any]) -> None:
    table = page["table"].head(2).copy()
    table.loc[0, "gor_scf_stb"] = float("nan")
    points = page["flowing_points"](page["in_si"](table))
    assert list(points["status"]) == ["error", "no_flow"]
    assert points["error"][0] == "gor must be finite, got nan"
    assert pd.isna(points["rate"][0])
    assert points["rate"][1] == 0.0


def test_text_that_no_row_has_is_none_and_not_a_number(page: dict[str, Any]) -> None:
    """Spark takes None for a missing text, and stops at a column of NaN."""
    points = page["flowing_points"](page["in_si"](page["table"].iloc[1:2]))
    assert list(points.columns) == page["RESULTS"]
    assert points["warnings"][0] is None
    assert points["error"][0] is None


def test_the_pieces_for_spark_are_the_table_in_its_order(page: dict[str, Any]) -> None:
    """Every row once, 50 at a time, from tables whose index does not begin at zero."""
    refused = page["table"].iloc[3:4]  # the test above the reservoir pressure: no calculation
    many = pd.concat([refused] * 120, ignore_index=True)
    many["well"] = [f"W-{i}" for i in range(120)]
    pieces = list(page["in_pieces"](iter([many.iloc[:110], many.iloc[110:], many.iloc[:0]])))
    assert [len(piece) for piece in pieces] == [50, 50, 10, 10]
    assert list(pd.concat(pieces)["well"]) == list(many["well"])
    assert {status for piece in pieces for status in piece["status"]} == {"error"}


@pytest.fixture(scope="module")
def catalog() -> dict[str, tuple[Callable[..., Any], list[str]]]:
    """The functions of the catalog and their parameters, as the platform makes them."""
    found = {}
    text = CATALOG.read_text(encoding="utf-8")
    for block in re.findall(r"```sql\n(CREATE.*?)```", text, re.DOTALL):
        head, body, _ = block.split("$$")
        signature = head.partition("RETURNS")[0]
        [name] = re.findall(r"FUNCTION wells\.(\w+)\(", signature)
        parameters = re.findall(r"(\w+) DOUBLE", signature)
        names: dict[str, Any] = {}
        handler = re.search(r"HANDLER '(\w+)'", head)
        if handler:  # the body is a module, and the platform calls the function that it names
            exec(body, names)
            found[name] = (names[handler[1]], parameters)
            continue
        exec(f"def main({', '.join(parameters)}):\n{textwrap.indent(body, '    ')}", names)
        found[name] = (names["main"], parameters)
    return found


@pytest.mark.stored_output
def test_the_function_of_the_catalog_gives_the_number_of_the_page(
    catalog: dict[str, tuple[Callable[..., Any], list[str]]],
) -> None:
    bubble_point, _ = catalog["bubble_point_psia"]
    answer = re.search(
        r"SELECT wells\.bubble.*?```text\n(.*?)\n", CATALOG.read_text("utf-8"), re.DOTALL
    )
    assert answer is not None
    assert bubble_point(30.0, 0.7, 340.0, 158.0) == pytest.approx(float(answer[1]), rel=1e-12)
    for wrong in (Decimal("340.0"), None):
        with pytest.raises(InvalidInputError, match="must be a number or an array of numbers"):
            bubble_point(30.0, 0.7, wrong, 158.0)


def test_the_batch_function_gives_each_row_what_the_function_of_a_row_gives_it(
    catalog: dict[str, tuple[Callable[..., Any], list[str]]],
) -> None:
    """Batches of several sizes, one of them of no rows: a number for each row, in its order."""
    of_a_row, parameters = catalog["bubble_point_psia"]
    of_a_batch, same = catalog["bubble_points_psia"]
    assert same == parameters == ["api", "gas_sg", "gor_scf_stb", "temperature_degf"]
    fluids = pd.DataFrame(
        {
            "api": [20.0 + 25.0 * ((7 * i) % 23) / 22 for i in range(23)],
            "gas_sg": [0.6 + 0.4 * ((5 * i) % 23) / 22 for i in range(23)],
            "gor_scf_stb": [100.0 + 1400.0 * ((11 * i) % 23) / 22 for i in range(23)],
            "temperature_degf": [100.0 + 150.0 * ((3 * i) % 23) / 22 for i in range(23)],
        }
    )
    pieces = [fluids.iloc[:1], fluids.iloc[1:1], fluids.iloc[1:9], fluids.iloc[9:]]
    batches = (tuple(piece[name] for name in parameters) for piece in pieces)
    answers = list(of_a_batch(batches))
    assert [len(answer) for answer in answers] == [1, 0, 8, 14]
    found = pd.concat(answers, ignore_index=True)
    expected = [of_a_row(*row) for row in fluids.itertuples(index=False)]
    assert found.tolist() == pytest.approx(expected, rel=1e-12)
    assert found.dtype == float
    assert min(expected) > 100.0


def test_the_catalog_gives_a_row_what_the_table_gives_it(
    page: dict[str, Any], catalog: dict[str, tuple[Callable[..., Any], list[str]]]
) -> None:
    """The five wells of the page: a rate, no flow, a warning, an error and a wrong unit."""
    flowing_point, parameters = catalog["flowing_point"]
    table = page["table"]
    assert parameters == [name for name in table.columns if name != "well"]
    points = page["flowing_points"](page["in_si"](table))
    rate = page["units"].m3_per_s_to_bbl_per_day(points["rate"].to_numpy(float))
    pressure = page["units"].pa_to_psi(points["pressure"].to_numpy(float))
    texts = points[["status", "warnings", "error"]].astype(object)
    texts = texts.where(texts.notna(), None)  # pandas 3 has NaN for a text that is missing
    for i, row in enumerate(table[parameters].itertuples(index=False)):
        point = flowing_point(*row)
        assert [point[name] for name in texts.columns] == list(texts.iloc[i])
        if point["status"] == "error":
            assert point["rate_bpd"] is None
            assert point["pressure_psia"] is None
        else:
            found = (point["rate_bpd"], point["pressure_psia"])
            assert found == pytest.approx((rate[i], pressure[i]), rel=1e-12, nan_ok=True)
    assert list(points["status"]) == ["ok", "no_flow", "ok", "error", "outflow_undefined"]


def test_what_the_search_reports_is_in_the_column_of_the_warnings(
    page: dict[str, Any], catalog: dict[str, tuple[Callable[..., Any], list[str]]]
) -> None:
    """Nothing of it is issued as a warning, also where the well itself is outside a range.

    Ten times the test rate of the first well gives a well that flows, in annular-mist flow
    at the rate that it has, which the method of the page reports.
    """
    table = page["table"].head(1).assign(test_bpd=3650.0)
    row = next(page["in_si"](table).itertuples(index=False))
    with warnings.catch_warnings(record=True) as issued:
        warnings.simplefilter("always")
        point = page["flowing_point"](row)
    assert issued == []
    assert point.status == "ok"
    with pytest.warns(CorrelationRangeWarning, match="annular-mist flow"):
        pressure_traverse(
            Pipe.vertical_well(depth=row.depth, diameter=row.tubing_diameter),
            BlackOil(api=row.api, gas_sg=row.gas_sg, gor=row.gor, water_cut=row.water_cut),
            liquid_rate=point.rate,
            pressure=row.wellhead_pressure,
            start="outlet",
            inlet_temperature=row.bottom_temperature,
            outlet_temperature=row.surface_temperature,
            method="aziz_govier_fogarasi",  # that of the outflow curve of the page
        )
    [said] = point.diagnostics
    assert "annular-mist flow" in said.message
    assert list(page["flowing_points"](page["in_si"](table))["warnings"]) == [said.message]
    flowing_point, parameters = catalog["flowing_point"]
    assert flowing_point(*table[parameters].iloc[0])["warnings"] == said.message


def test_a_missing_number_is_an_error_of_the_catalog_and_not_of_the_query(
    page: dict[str, Any], catalog: dict[str, tuple[Callable[..., Any], list[str]]]
) -> None:
    flowing_point, parameters = catalog["flowing_point"]
    given = dict(zip(parameters, page["table"][parameters].iloc[0], strict=True))
    point = flowing_point(**{**given, "api": None})
    assert list(point) == ["status", "rate_bpd", "pressure_psia", "warnings", "error"]
    assert point["status"] == "error"
    assert point["error"].startswith("api must be ")
