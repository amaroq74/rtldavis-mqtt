"""Decoding logic from the legacy pyrtldavis.py (amaroq74/hass docker/rtldavis),
kept verbatim except that each MQTT publish becomes a dict entry.
Used only as a golden reference in tests."""


def legacy_decode(hexstr: str) -> dict:
    out = {}
    byteData = bytearray.fromhex(hexstr)
    fields = [None, hexstr]

    # Extract device ID, message type and battery flag
    batLow = (byteData[0] >> 3) & 0x1
    msgType = (byteData[0] >> 4) & 0xF

    out["last_msg"] = fields[1]

    # Always update battery flag
    out["battery_low"] = batLow

    # Wind Speed in MPH
    windSpeed = byteData[1]
    out["wind_speed_mph"] = windSpeed

    # Wind direction, degrees 1 - 360
    # Differs for Vue
    if byteData[2] == 0:
        windDir = 360
    else:
        windDir = int(9 + ((byteData[2] * 342.0) / 255.0))

    out["wind_dir"] = windDir

    # Msg 2 Supercap, VUE Only
    if msgType == 2:
        sVolt = ((byteData[3] * 4) + ((byteData[4] & 0xC0) / 64.0)) / 100.0
        out["scap_volt"] = sVolt

    # Message 4 UV Index
    if msgType == 4:
        if byteData[3] == 0xFF:
            uvIdx = 0
        else:
            uvIdx = (((byteData[3] << 8) + byteData[4]) >> 6) / 50.0
        out["uv_index"] = uvIdx

    # Message 5 Rain Rate, interval = seconds, rate = mmph
    if msgType == 5:
        # No Rain
        if byteData[3] == 0xFF:
            rate = 0
            interval = 0

        # Light Rain
        elif (byteData[4] & 0x40) == 0:
            interval = (((byteData[4] & 0x30) / 16.0) * 250.0) + byteData[3]
            rate = 720.0 / ((((byteData[4] & 0x30) / 16.0) * 250.0) + byteData[3])

        # Strong Rain
        else:
            interval = ((((byteData[4] & 0x30) / 16.0) * 250.0) + byteData[3]) / 16.0
            rate = 11520.0 / ((((byteData[4] & 0x30) / 16.0) * 250.0) + byteData[3])

        out["rain_interval_s"] = interval
        out["rain_rate_mmph"] = rate

    # Message 6 Solar radiation
    if msgType == 6:
        if byteData[3] == 0xFF:
            rad = 0
        else:
            rad = (((byteData[3] << 8) + byteData[4]) >> 6) * 1.757936
        out["solar_radiation"] = rad

    # Message 8 Temperature, F
    if msgType == 8:
        tmp = ((byteData[3] << 8) + byteData[4]) / 160.0
        out["temperature_f"] = tmp

    # Message 9 Gust Speed, MPH
    if msgType == 9:
        windGust = byteData[3]
        out["wind_gust_mph"] = windGust

    # Message 10 Humidity
    if msgType == 10:
        humid = (((byteData[4] >> 4) << 8) + byteData[3]) / 10.0
        out["humidity"] = humid

    # Message 14 Total Rain, tips
    if msgType == 14:
        tips = byteData[3] & 0x7F
        out["rain_tips"] = tips

    return out
