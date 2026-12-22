"""Local sensors (not fitted yet).

To add one later (BME280, SHT31, DHT22...), make read_indoor() return
{"temp_c": 22.4, "humidity": 46}. When it returns data, the "At Home"
screen can be switched on from the web page. Return None when there is
no sensor or a read fails.
"""


def read_indoor():
    return None
