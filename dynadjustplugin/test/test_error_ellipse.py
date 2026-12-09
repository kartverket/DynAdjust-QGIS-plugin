import math
import tempfile
import unittest
from pathlib import Path

from dynadjustplugin.models.error_ellipse import (
    ErrorEllipseRecord,
    ErrorEllipseSet,
    compute_error_ellipses,
    ellipse_outline,
    horizontal_ellipse,
)
from dynadjustplugin.models.network import PointClusterRecord, StationRecord


class ErrorEllipseTest(unittest.TestCase):
    def test_isotropic_covariance_gives_circle(self):
        ellipse = horizontal_ellipse(60.0, 10.0, 1e-4, 0, 0, 1e-4, 0, 1e-4, k=2.0)
        self.assertAlmostEqual(ellipse.semi_major, 0.02)
        self.assertAlmostEqual(ellipse.semi_minor, 0.02)

    def test_east_elongated_ellipse_has_azimuth_90(self):
        # At lat=0, lon=0 east=Y, north=Z and up=X.
        ellipse = horizontal_ellipse(0.0, 0.0, 1e-6, 0, 0, 4e-4, 0, 1e-4)
        self.assertAlmostEqual(ellipse.semi_major, 0.02)
        self.assertAlmostEqual(ellipse.semi_minor, 0.01)
        self.assertAlmostEqual(ellipse.azimuth_deg, 90.0)

    def test_outline_is_closed_and_reaches_semi_major_axis(self):
        ellipse = horizontal_ellipse(0.0, 0.0, 1e-6, 0, 0, 4e-4, 0, 1e-4)
        ring = ellipse_outline(0.0, 0.0, ellipse, segments=72)
        self.assertEqual(ring[0], ring[-1])
        max_lon = max(lon for lon, _ in ring)
        self.assertAlmostEqual(
            max_lon, math.degrees(0.02 / 6371000.0), places=12
        )


    def test_ellipse_set_xml_round_trip(self):
        original = ErrorEllipseSet(
            0.95,
            2.4477,
            (ErrorEllipseRecord("A1", 60.1, 10.2, 0.02, 0.01, 90.0),),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "net.ellipses.xml"
            original.write(path)
            self.assertEqual(ErrorEllipseSet.read(path), original)

    def test_compute_error_ellipses_skips_unknown_and_incomplete(self):
        station = StationRecord(
            "A1", "", "", "", "", "", "", "", "", 10.0, 0.0
        )
        full = {
            key: "1e-4"
            for key in ("sigmaxx", "sigmayy", "sigmazz")
        }
        full.update(sigmaxy="0", sigmaxz="0", sigmayz="0")
        clusters = (
            PointClusterRecord("A1", full),
            PointClusterRecord("A1", {"sigmaxx": "1"}),
            PointClusterRecord("B2", full),
        )
        result = compute_error_ellipses(clusters, {"A1": station})
        self.assertEqual([e.station for e in result.ellipses], ["A1"])
        self.assertAlmostEqual(result.ellipses[0].semi_major, 0.01 * 2.4477)


if __name__ == "__main__":
    unittest.main()
