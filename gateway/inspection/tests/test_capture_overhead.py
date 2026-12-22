import unittest

from gateway.inspection.capture_overhead import classify


class CaptureDirectionTests(unittest.TestCase):
    def test_direct_carrier_directions(self):
        self.assertEqual(classify("modbus", "pc", "b", 50123, 5502, "b", "pc"),
                         "gateway_to_station")
        self.assertEqual(classify("tcp", "b", "pc", 5001, 50123, "b", "pc"),
                         "station_to_gateway")

    def test_mqtt_separates_broker_legs(self):
        self.assertEqual(classify("mqtt", "b", "pc", 50123, 1883, "b", "pc"),
                         "station_to_broker")
        self.assertEqual(classify("mqtt", "pc", "b", 1883, 50123, "b", "pc"),
                         "broker_to_station")
        self.assertEqual(classify("mqtt", "pc", "pc", 50124, 1883, "b", "pc"),
                         "gateway_to_broker")
        self.assertEqual(classify("mqtt", "pc", "pc", 1883, 50124, "b", "pc"),
                         "broker_to_gateway")


if __name__ == "__main__":
    unittest.main()
