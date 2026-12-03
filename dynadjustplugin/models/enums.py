from enum import Enum


class _DescriptiveCodeEnum:
    _value_: str
    _description: str

    def __new__(cls, code: str, description: str) -> "_DescriptiveCodeEnum":
        member = object.__new__(cls)
        member._value_ = code
        member._description = description
        return member

    @property
    def description(self) -> str:
        return self._description


class MeasurementType(_DescriptiveCodeEnum, Enum):
    HORIZONTAL_ANGLES = ("A", "Horizontal angles (uncorrelated)")
    GEODETIC_AZIMUTH = ("B", "Geodetic azimuth (or bearing)")
    ELLIPSOID_CHORD_DISTANCE = ("C", "Ellipsoid chord distance")
    DIRECTION_SET = ("D", "Direction set")
    ELLIPSOID_ARC_DISTANCE = ("E", "Ellipsoid arc distance")
    GNSS_BASELINE = ("G", "Single GNSS baseline (ΔxΔyΔz)")
    ORTHOMETRIC_HEIGHT = ("H", "Orthometric height")
    ASTRONOMIC_LATITUDE = ("I", "Astronomic latitude")
    ASTRONOMIC_LONGITUDE = ("J", "Astronomic longitude")
    LAPLACE_AZIMUTH = ("K", "Astronomic (Laplace) azimuth")
    ORTHOMETRIC_HEIGHT_DIFFERENCE = ("L", "Orthometric height difference")
    MSL_ARC_DISTANCE = ("M", "Mean sea level (MSL) arc distance")
    GEODETIC_LATITUDE = ("P", "Geodetic latitude")
    GEODETIC_LONGITUDE = ("Q", "Geodetic longitude")
    ELLIPSOID_HEIGHT = ("R", "Ellipsoid height")
    SLOPE_DISTANCE = ("S", "Slope (direct) distance")
    ZENITH_DISTANCE = ("V", "Zenith distance")
    GNSS_BASELINE_CLUSTER = ("X", "GNSS baseline cluster (full correlations)")
    GNSS_POINT_CLUSTER = ("Y", "GNSS point cluster (full correlations)")
    VERTICAL_ANGLE = ("Z", "Vertical angle")


class StationConstraint(_DescriptiveCodeEnum, Enum):
    CONSTRAINED_3D = ("CCC", "3D constrained")
    FREE_3D = ("FFF", "3D free")
    CONSTRAINED_2D_FREE_1D = ("CCF", "2D constrained, 1D free")
    FREE_2D_CONSTRAINED_1D = ("FFC", "2D free, 1D constrained")
    CUSTOM_2D = ("CFF", "custom 2D constraints")


class CoordinateType(_DescriptiveCodeEnum, Enum):
    LATITUDE_LONGITUDE_ELLIPSOID_HEIGHT = (
        "LLh",
        "Latitude Longitude Ellipsoid height",
    )
    LATITUDE_LONGITUDE_ORTHOMETRIC_HEIGHT = (
        "LLH",
        "Latitude Longitude Orthometric height",
    )
    GEOCENTRIC = ("XYZ", "Geocentric")
    UTM_PROJECTION = ("UTM", "Projection")
