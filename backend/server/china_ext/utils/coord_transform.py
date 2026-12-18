"""Pure Python WGS-84 and GCJ-02 coordinate conversion.

Adapted from wandergis/coordTransform_py:
https://github.com/wandergis/coordTransform_py

MIT License
Copyright (c) 2017 wandergis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import math

_X_PI = math.pi * 3000.0 / 180.0
_PI = math.pi
_EARTH_RADIUS = 6378245.0
_ECCENTRICITY = 0.00669342162296594323
_INVERSE_TOLERANCE = 1e-10
_INVERSE_MAX_ITERATIONS = 8


def out_of_china(lng, lat):
    """Return whether a longitude/latitude pair is outside mainland China."""
    return not (73.66 < lng < 135.05 and 3.86 < lat < 53.55)


def _transform_lat(lng, lat):
    result = -100.0 + 2.0 * lng + 3.0 * lat + 0.2 * lat * lat
    result += 0.1 * lng * lat + 0.2 * math.sqrt(abs(lng))
    result += (20.0 * math.sin(6.0 * lng * _PI)
               + 20.0 * math.sin(2.0 * lng * _PI)) * 2.0 / 3.0
    result += (20.0 * math.sin(lat * _PI)
               + 40.0 * math.sin(lat / 3.0 * _PI)) * 2.0 / 3.0
    result += (160.0 * math.sin(lat / 12.0 * _PI)
               + 320.0 * math.sin(lat * _PI / 30.0)) * 2.0 / 3.0
    return result


def _transform_lng(lng, lat):
    result = 300.0 + lng + 2.0 * lat + 0.1 * lng * lng
    result += 0.1 * lng * lat + 0.1 * math.sqrt(abs(lng))
    result += (20.0 * math.sin(6.0 * lng * _PI)
               + 20.0 * math.sin(2.0 * lng * _PI)) * 2.0 / 3.0
    result += (20.0 * math.sin(lng * _PI)
               + 40.0 * math.sin(lng / 3.0 * _PI)) * 2.0 / 3.0
    result += (150.0 * math.sin(lng / 12.0 * _PI)
               + 300.0 * math.sin(lng / 30.0 * _PI)) * 2.0 / 3.0
    return result


def _delta(lng, lat):
    d_lat = _transform_lat(lng - 105.0, lat - 35.0)
    d_lng = _transform_lng(lng - 105.0, lat - 35.0)
    rad_lat = lat / 180.0 * _PI
    magic = math.sin(rad_lat)
    magic = 1 - _ECCENTRICITY * magic * magic
    sqrt_magic = math.sqrt(magic)
    d_lat = (d_lat * 180.0) / (
        (_EARTH_RADIUS * (1 - _ECCENTRICITY))
        / (magic * sqrt_magic) * _PI
    )
    d_lng = (d_lng * 180.0) / (
        _EARTH_RADIUS / sqrt_magic * math.cos(rad_lat) * _PI
    )
    return d_lng, d_lat


def wgs84_to_gcj02(lng, lat):
    """Convert WGS-84 coordinates to GCJ-02; pass through outside China."""
    lng = float(lng)
    lat = float(lat)
    if out_of_china(lng, lat):
        return lng, lat
    d_lng, d_lat = _delta(lng, lat)
    return lng + d_lng, lat + d_lat


def gcj02_to_wgs84(lng, lat):
    """Convert GCJ-02 coordinates to WGS-84 by iterative inversion."""
    lng = float(lng)
    lat = float(lat)
    if out_of_china(lng, lat):
        return lng, lat

    wgs_lng, wgs_lat = lng, lat
    for _ in range(_INVERSE_MAX_ITERATIONS):
        gcj_lng, gcj_lat = wgs84_to_gcj02(wgs_lng, wgs_lat)
        error_lng = gcj_lng - lng
        error_lat = gcj_lat - lat
        wgs_lng -= error_lng
        wgs_lat -= error_lat
        if max(abs(error_lng), abs(error_lat)) < _INVERSE_TOLERANCE:
            break
    return wgs_lng, wgs_lat
