from auto11.unattend import (
    BLOAT_CAPABILITIES,
    BLOAT_FEATURES,
    BLOAT_PACKAGES,
    UnattendOptions,
    build_unattend_xml,
    _bloat_removal_script,
)
from auto11.windows_apps import (
    DEFAULT_SELECTION,
    GROUPS,
    WINDOWS_APPS,
    WINDOWS_CAPABILITIES,
    WINDOWS_FEATURES,
    describe_selection,
    display_name,
    split_selection,
)


def test_default_selection_matches_bloat_constants():
    packages, capabilities, features = split_selection(None)
    assert packages == BLOAT_PACKAGES
    assert capabilities == BLOAT_CAPABILITIES
    assert features == BLOAT_FEATURES
    assert DEFAULT_SELECTION == BLOAT_PACKAGES + BLOAT_CAPABILITIES + BLOAT_FEATURES


def test_catalog_ids_are_unique_across_groups():
    ids = [entry_id for _name, entry_id in WINDOWS_APPS]
    ids += [entry_id for _name, entry_id in WINDOWS_CAPABILITIES]
    ids += [entry_id for _name, entry_id in WINDOWS_FEATURES]
    assert len(ids) == len(set(ids))


def test_split_selection_filters_by_group():
    packages, capabilities, features = split_selection(
        ("Microsoft.WindowsStore", "Microsoft.Windows.WordPad", "Recall")
    )
    assert packages == ("Microsoft.WindowsStore",)
    assert capabilities == ("Microsoft.Windows.WordPad",)
    assert features == ("Recall",)
    # Unknown ids are ignored, not fatal.
    assert split_selection(("nonsense.id",)) == ((), (), ())


def test_display_name_known_and_fallback():
    assert display_name("Microsoft.WindowsStore") == "Microsoft Store"
    assert display_name("made.up.Id") == "made.up.Id"


def test_unattend_xml_uses_custom_selection():
    xml = build_unattend_xml(
        UnattendOptions(bloat_selection=("Microsoft.WindowsStore",))
    )
    assert "Microsoft.WindowsStore" in xml
    assert "Microsoft.BingSearch" not in xml


def test_removal_script_with_custom_selection():
    packages, capabilities, features = split_selection(
        ("Microsoft.WindowsStore", "Microsoft.Windows.WordPad", "Recall")
    )
    script = _bloat_removal_script(packages, capabilities, features)
    assert "'Microsoft.WindowsStore'" in script
    assert "'Microsoft.BingSearch'" not in script
    assert "'Microsoft.Windows.WordPad'" in script
    assert "'App.StepsRecorder'" not in script
    assert "'Recall'" in script
    assert "]]>" not in script


def test_describe_selection_summary():
    assert "Nothing selected" in describe_selection(())
    assert "50 built-in item(s)" in describe_selection(None)
    text = describe_selection(("Microsoft.WindowsStore",))
    assert "1 built-in item(s)" in text and "1 apps" in text


def test_groups_cover_every_entry():
    ids_in_groups = [
        entry_id for _group, entries in GROUPS for _name, entry_id in entries
    ]
    assert sorted(ids_in_groups) == sorted(DEFAULT_SELECTION)
