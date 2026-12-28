from pathlib import Path

from dynadjustplugin.models.adjustment_results import (
    AdjustmentResults,
    parse_adjustment_listing,
)

LISTING = """\
Adjusted Measurements
------------------------------------------

M Station 1           Station 2           Station 3           *  C            Measured           Adjusted  Correction     Meas. SD      Adj. SD     Corr. SD     N-stat  Pelzer Rel  Pre Adj Corr    Outlier?
---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
A 211300470           211300940           211301000                                 334 45 19.2351      334 45 19.3301      0.0950      20.0000       0.2534      19.9984       0.00        1.00        0.0000            
L 211300470           HP1                                                                 21.3810             21.4408      0.0598       0.0160       0.0150       0.0057      10.53        2.82        0.0000           *

Adjusted Coordinates
------------------------------------------

Station             Const      Latitude      Longitude   H(Ortho) h(Ellipse)              X              Y              Z       SD(e)     SD(n)    SD(up)  Description
------------------------------------------------------------------------------------------------------------------------------------------------------------------------
211300940           FFF   63.380000115   10.195999969    600.2676   600.2676    2825123.1234     507123.4567    5672123.4567      0.0068    0.0035    0.0090
"""


def test_parse_and_round_trip(tmp_path: Path):
    listing = tmp_path / "net.simult.adj"
    listing.write_text(LISTING, encoding="utf-8")

    results = parse_adjustment_listing(listing)

    angle, level = results.measurements
    assert (angle.type, angle.station3) == ("A", "211301000")
    assert angle.measured == "334 45 19.2351"
    assert not angle.outlier
    assert (level.type, level.station2, level.outlier) == ("L", "HP1", True)
    assert results.coordinates[0].station == "211300940"
    assert results.coordinates[0].sd_up == 0.009

    xml_file = tmp_path / "net.results.xml"
    results.write(xml_file)
    assert AdjustmentResults.read(xml_file) == results


def test_parse_direction_set_as_zero_direction_and_observations(tmp_path: Path):
    listing = tmp_path / "net.simult.adj"
    listing.write_text(
        """\
Adjusted Measurements
------------------------------------------

header
------------------------------------------
D 211301999           211300940                                  1
                                          211301000                     129 12 43.7940     129 12 36.7464     -7.0476      28.2843       0.1873      28.2837      -0.25        1.00        0.0000

""",
        encoding="utf-8",
    )

    results = parse_adjustment_listing(listing)

    zero, direction = results.measurements
    assert (zero.type, zero.station1, zero.station2, zero.measured) == (
        "D",
        "211301999",
        "211300940",
        "00 00 00.0000",
    )
    assert (direction.type, direction.station1, direction.station2) == (
        "D",
        "211301999",
        "211301000",
    )
    assert direction.measured == "129 12 43.7940"

    xml_file = tmp_path / "net.results.xml"
    results.write(xml_file)
    assert AdjustmentResults.read(xml_file) == results


def test_parse_point_measurements_to_results_xml(tmp_path: Path):
    listing = tmp_path / "net.simult.adj"
    values = (
        "63.3800        63.3801       0.0001       0.0100       0.0100"
        "       0.0100        1.00        1.00        0.0000"
    )
    listing.write_text(
        "Adjusted Measurements\n"
        "------------------------------------------\n"
        "\n"
        "header\n"
        "------------------------------------------\n"
        + "\n".join(
            "{} {:<20}{:<20}{:<20}{}".format(
                measurement_type, "AAA", "", "", value
            )
            for measurement_type, value in (
                ("P", values),
                ("Q", values.replace("63.3800", "10.1960").replace("63.3801", "10.1961")),
                ("R", values.replace("63.3800", "600.2676").replace("63.3801", "600.2677")),
            )
        )
        + "\n\n",
        encoding="utf-8",
    )

    results = parse_adjustment_listing(listing)
    xml_file = tmp_path / "net.results.xml"
    results.write(xml_file)
    restored = AdjustmentResults.read(xml_file)

    assert [measurement.type for measurement in restored.measurements] == [
        "P",
        "Q",
        "R",
    ]
    assert [measurement.station1 for measurement in restored.measurements] == [
        "AAA",
        "AAA",
        "AAA",
    ]
    assert [measurement.measured for measurement in restored.measurements] == [
        "63.3800",
        "10.1960",
        "600.2676",
    ]
