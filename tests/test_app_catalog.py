import re

from auto11.app_catalog import APP_CATALOG, all_apps, search_apps
from auto11.unattend import WINGET_ID


def test_catalog_has_categories_and_apps():
    assert len(APP_CATALOG) >= 10
    apps = all_apps()
    assert len(apps) >= 100


def test_every_catalog_id_is_a_valid_winget_id():
    for category, name, app_id in all_apps():
        assert WINGET_ID.match(app_id), (category, name, app_id)


def test_no_duplicate_ids():
    ids = [app_id for _cat, _name, app_id in all_apps()]
    assert len(ids) == len(set(ids))


def test_known_apps_present():
    ids = {app_id for _c, _n, app_id in all_apps()}
    assert "Mozilla.Firefox" in ids
    assert "Google.Chrome" in ids
    assert "VideoLAN.VLC" in ids
    assert "7zip.7zip" in ids


def test_search_apps_matches_name_and_id_and_category():
    assert any(app_id == "Mozilla.Firefox" for _c, _n, app_id in search_apps("firefox"))
    assert any(app_id == "VideoLAN.VLC" for _c, _n, app_id in search_apps("vlc"))
    # category match
    browsers = search_apps("browsers")
    assert browsers and all(cat == "Browsers" for cat, _n, _i in browsers)
    # empty query returns everything
    assert len(search_apps("")) == len(all_apps())
    assert search_apps("no-such-app-xyz") == []


def test_describe_selection():
    from auto11.app_catalog import describe_selection

    assert "clean, stock" in describe_selection(())
    text = describe_selection(("Valve.Steam", "Discord.Discord"))
    assert "2 app(s)" in text and "Steam" in text and "Discord" in text
    many = tuple(f"App{id}.App{id}" for id in range(8))
    text = describe_selection(many)
    assert "8 app(s)" in text and "and 2 more" in text
