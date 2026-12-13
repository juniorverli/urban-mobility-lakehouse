from datetime import UTC, datetime

from urban_mobility.sources import gbfs

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def test_dublin_status(load_json):
    rows = gbfs.parse_station_status(
        load_json("dublin_gbfs_station_status.json"), "dublin", "d", NOW
    )
    assert [r.station_id for r in rows][:2] == ["1", "2"]
    first = rows[0]
    assert first.bikes_available == 30
    assert first.ebikes_available == 4  # vehicle type "electrical"
    assert first.is_renting is True
    assert first.reported_at == datetime.fromtimestamp(1796958211, tz=UTC)
    assert first.fetched_at == NOW


def test_toronto_integer_flags_and_ebike_types(load_json):
    rows = gbfs.parse_station_status(
        load_json("toronto_gbfs_station_status.json"), "toronto", "t", NOW
    )
    assert rows[0].is_installed is True and rows[0].is_renting is True
    assert rows[0].ebikes_available == 0
    assert rows[0].bikes_disabled == 4


def test_direct_ebike_field():
    payload = {
        "data": {
            "stations": [
                {
                    "station_id": "3",
                    "num_bikes_available": 10,
                    "num_ebikes_available": 2,
                    "num_docks_available": 9,
                    "last_reported": 1797016000,
                }
            ]
        }
    }
    row = gbfs.parse_station_status(payload, "x", "s", NOW)[0]
    assert (row.bikes_available, row.ebikes_available, row.docks_available) == (10, 2, 9)


def test_all_cities_normalise_to_the_same_shape(load_json):
    cases = [
        ("dublin_gbfs_station_status.json", "dublin"),
        ("toronto_gbfs_station_status.json", "toronto"),
    ]
    shapes = set()
    for name, city in cases:
        row = gbfs.parse_station_status(load_json(name), city, "s", NOW)[0]
        shapes.add(tuple(row.model_dump()))
        assert row.reported_at.tzinfo is not None
    assert len(shapes) == 1


def test_status_without_last_reported_is_skipped():
    payload = {"data": {"stations": [{"station_id": "1", "num_bikes_available": 3}]}}
    assert gbfs.parse_station_status(payload, "x", "s", NOW) == []


def test_station_information(load_json):
    rows = gbfs.parse_station_information(
        load_json("dublin_gbfs_station_information.json"), "dublin", "d"
    )
    assert len(rows) == 3
    assert rows[0].name == "CLARENDON ROW"
    assert rows[0].capacity == 31
    assert rows[0].lat == 53.340927
    assert rows[0].observed_at == datetime.fromtimestamp(1797016047, tz=UTC)


def test_resolve_feed_urls_prefers_language_and_falls_back():
    doc = {
        "data": {
            "fr": {"feeds": [{"name": "station_status", "url": "https://x/fr/status"}]},
        }
    }
    assert gbfs.resolve_feed_urls(doc, "en") == {"station_status": "https://x/fr/status"}
    doc["data"]["en"] = {"feeds": [{"name": "station_status", "url": "https://x/en/status"}]}
    assert gbfs.resolve_feed_urls(doc, "en") == {"station_status": "https://x/en/status"}
