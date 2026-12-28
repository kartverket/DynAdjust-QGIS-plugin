"""Scale standard deviations and covariances by the a-priori-stdev setting.

Standard deviations scale linearly with the factor and variances and
covariances with its square.
"""

import re
from dataclasses import replace

from dynadjustplugin.models.adjustment_results import AdjustmentResults
from dynadjustplugin.models.network import (
    MeasurementRecord,
    NetworkData,
    PointClusterRecord,
)

_STDDEV_NAME = re.compile(r"(^|_)(std_?dev|stddev)$")
_VARIANCE_NAME = re.compile(r"sigma|covariance")


def _scale_attributes(attributes: dict[str, str], factor: float) -> dict[str, str]:
    scaled = {}
    for name, value in attributes.items():
        lowered = name.lower()
        if _STDDEV_NAME.search(lowered):
            multiplier = factor
        elif _VARIANCE_NAME.search(lowered):
            multiplier = factor * factor
        else:
            scaled[name] = value
            continue
        scaled[name] = "; ".join(
            _scale_number(part, multiplier) for part in value.split("; ")
        )
    return scaled


def _scale_number(text: str, multiplier: float) -> str:
    try:
        return "{:.10g}".format(float(text) * multiplier)
    except ValueError:
        return text


def scale_network(network: NetworkData, factor: float) -> NetworkData:
    if factor == 1.0:
        return network
    return replace(
        network,
        measurements=tuple(
            MeasurementRecord(
                measurement.type_code,
                measurement.from_station,
                measurement.to_station,
                _scale_attributes(measurement.attributes, factor),
            )
            for measurement in network.measurements
        ),
        point_clusters=tuple(
            PointClusterRecord(
                cluster.station, _scale_attributes(cluster.attributes, factor)
            )
            for cluster in network.point_clusters
        ),
    )


def scale_results(results: AdjustmentResults, factor: float) -> AdjustmentResults:
    if factor == 1.0:
        return results
    return AdjustmentResults(
        tuple(
            replace(
                coordinate,
                sd_e=coordinate.sd_e * factor,
                sd_n=coordinate.sd_n * factor,
                sd_up=coordinate.sd_up * factor,
            )
            for coordinate in results.coordinates
        ),
        tuple(
            replace(
                measurement,
                measured_sd=measurement.measured_sd * factor,
                adjusted_sd=measurement.adjusted_sd * factor,
                correction_sd=measurement.correction_sd * factor,
            )
            for measurement in results.measurements
        ),
    )
