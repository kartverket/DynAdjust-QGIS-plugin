import pytest

from dynadjustplugin.models.height_error import (
    HeightErrorSet,
    compute_height_errors,
    vertical_error,
)
from dynadjustplugin.models.network import PointClusterRecord, StationRecord


def test_vertical_error_of_isotropic_covariance_equals_sigma():
    assert vertical_error(60.0, 10.0, 4e-6, 0, 0, 4e-6, 0, 4e-6) == pytest.approx(
        2e-3
    )


def test_vertical_error_at_pole_uses_z_variance():
    assert vertical_error(90.0, 0.0, 1.0, 0, 0, 1.0, 0, 9e-6, k=2.0) == pytest.approx(
        6e-3
    )


def test_height_error_set_round_trips_through_xml(tmp_path):
    station = StationRecord(
        name="AAA",
        constraints="FFF",
        coordinate_type="LLH",
        coordinate_name="AAA",
        x_axis="60",
        y_axis="10",
        height="100",
        hemisphere_zone="",
        description="",
        point_x=10.0,
        point_y=60.0,
    )
    cluster = PointClusterRecord(
        "AAA",
        {
            "sigmaxx": "4e-6",
            "sigmaxy": "0",
            "sigmaxz": "0",
            "sigmayy": "4e-6",
            "sigmayz": "0",
            "sigmazz": "4e-6",
        },
    )
    error_set = compute_height_errors([cluster], {"AAA": station})
    path = tmp_path / "net.heights.xml"
    error_set.write(path)

    assert HeightErrorSet.read(path) == error_set
    assert error_set.errors[0].height_error == pytest.approx(1.96 * 2e-3)
