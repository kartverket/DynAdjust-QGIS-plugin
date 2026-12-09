import math
import unittest

from dynadjustplugin.models.error_ellipse import (
    ellipse_outline,
    horizontal_ellipse,
)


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


if __name__ == "__main__":
    unittest.main()
