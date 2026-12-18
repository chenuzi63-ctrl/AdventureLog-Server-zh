import math
import unittest

from china_ext.utils.coord_transform import gcj02_to_wgs84, out_of_china, wgs84_to_gcj02


def _distance_meters(first, second):
    """Calculate haversine distance for asserting real-world round-trip error."""
    lng1, lat1 = map(math.radians, first)
    lng2, lat2 = map(math.radians, second)
    d_lng = lng2 - lng1
    d_lat = lat2 - lat1
    value = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 6371000.0 * 2 * math.asin(math.sqrt(value))


class CoordTransformTests(unittest.TestCase):
    def test_beijing_reference_forward_conversion(self):
        gcj02 = wgs84_to_gcj02(116.404, 39.915)
        self.assertAlmostEqual(gcj02[0], 116.41024449916938, places=9)
        self.assertAlmostEqual(gcj02[1], 39.91640428150164, places=9)

    def test_china_round_trip_is_well_below_one_meter(self):
        cities = {
            'Beijing': (116.397128, 39.916527),
            'Kunming': (102.832891, 24.880095),
            'Yuxi': (102.543168, 24.351967),
        }
        for city, wgs84 in cities.items():
            with self.subTest(city=city):
                self.assertFalse(out_of_china(*wgs84))
                gcj02 = wgs84_to_gcj02(*wgs84)
                recovered = gcj02_to_wgs84(*gcj02)
                self.assertLess(_distance_meters(wgs84, recovered), 0.001)

    def test_outside_china_coordinates_pass_through_unchanged(self):
        cities = {
            'London': (-0.1276, 51.5074),
            'New York': (-74.0060, 40.7128),
            'Tokyo': (139.6917, 35.6895),
        }
        for city, coordinates in cities.items():
            with self.subTest(city=city):
                self.assertTrue(out_of_china(*coordinates))
                self.assertEqual(wgs84_to_gcj02(*coordinates), coordinates)
                self.assertEqual(gcj02_to_wgs84(*coordinates), coordinates)


if __name__ == '__main__':
    unittest.main()
