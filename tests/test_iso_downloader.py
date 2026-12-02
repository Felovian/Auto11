import pytest

from auto11 import iso_downloader
from auto11.iso_downloader import (
    DownloadOption,
    IsoClient,
    Sku,
    extract_w_rticks,
    parse_links,
    parse_skus,
    pick_language,
)


def test_extract_w_rticks_from_mdt_js():
    mdt = 'var x="https://ov-df.microsoft.com/?w=1A2B3C4D&rticks=\\"+637123456789&foo";'
    w, rticks = extract_w_rticks(mdt)
    assert w == "1A2B3C4D"
    assert rticks == "637123456789"


def test_extract_w_rticks_rejects_garbage():
    with pytest.raises(iso_downloader.IsoError):
        extract_w_rticks("nothing useful here")


def test_parse_skus():
    payload = {
        "Skus": [
            {"Id": 41, "Language": "English International", "LocalizedLanguage": "English (International)"},
            {"Id": 42, "Language": "de-de", "LocalizedLanguage": "Deutsch"},
        ]
    }
    skus = parse_skus(payload)
    assert [sku.sku_id for sku in skus] == [41, 42]


def test_parse_links():
    payload = {
        "ProductDownloadOptions": [
            {"DownloadType": "x64", "Uri": "https://example.com/win11.iso"},
            {"DownloadType": "arm64", "Uri": "https://example.com/win11-arm.iso"},
        ]
    }
    links = parse_links(payload)
    assert links == [
        DownloadOption(arch="x64", url="https://example.com/win11.iso"),
        DownloadOption(arch="arm64", url="https://example.com/win11-arm.iso"),
    ]


def test_parse_links_maps_numeric_arch_codes():
    payload = {
        "ProductDownloadOptions": [
            {"DownloadType": 1, "Uri": "https://example.com/win11-x64.iso"},
            {"DownloadType": 2, "Uri": "https://example.com/win11-arm64.iso"},
            {"DownloadType": 0, "Uri": "https://example.com/win11-x86.iso"},
        ]
    }
    links = parse_links(payload)
    assert [link.arch for link in links] == ["x64", "arm64", "x86"]


def test_pick_language_prefers_english_international():
    skus = [
        Sku(sku_id=1, language="de-de", localized_language="Deutsch"),
        Sku(sku_id=2, language="English International", localized_language="English (International)"),
    ]
    assert pick_language(skus).sku_id == 2
    assert pick_language([skus[0]]).sku_id == 1
    with pytest.raises(iso_downloader.IsoError):
        pick_language([])


def test_pick_language_accepts_current_english_name():
    skus = [
        Sku(sku_id=1, language="Arabic", localized_language="Arabic"),
        Sku(sku_id=2, language="English", localized_language="English"),
        Sku(sku_id=3, language="English (United Kingdom)", localized_language="English (UK)"),
    ]
    assert pick_language(skus).sku_id == 2


def test_resolve_instance_id_falls_back_to_constant():
    assert iso_downloader.resolve_instance_id(None, "<html>no scripts here</html>") == iso_downloader.INSTANCE_ID


def test_resolve_instance_id_scrapes_sdsbase_clientlib():
    class FakeSession:
        def get(self, url, **kwargs):
            assert url.startswith("https://www.microsoft.com/foxtrot/")

            class Resp:
                text = "k.src=\"https://ov-df.microsoft.com/mdt.js?instanceId=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee&pageId=si\""

            return Resp()

    page = '<script src="/foxtrot/etc.clientlibs/sds/sdsbase/site.ACSHASHabc.min.js"></script>'
    assert iso_downloader.resolve_instance_id(FakeSession(), page) == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def test_get_latest_iso_url_flow():
    class FakeResponse:
        def __init__(self, payload=None, text=""):
            self._payload = payload
            self.text = text

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    class FakeSession:
        def __init__(self):
            self.headers = {}
            self.calls = []

        def get(self, url, **kwargs):
            self.calls.append(url)
            if "mdt.js" in url:
                return FakeResponse(text='?w=DEADBEEF&rticks=\\"+12345')
            if "getskuinformationbyproductedition" in url:
                return FakeResponse(
                    payload={"Skus": [{"Id": 41, "Language": "English International"}]}
                )
            if "GetProductDownloadLinksBySku" in url:
                return FakeResponse(
                    payload={
                        "ProductDownloadOptions": [
                            {"DownloadType": "x64", "Uri": "https://example.com/latest.iso"}
                        ]
                    }
                )
            return FakeResponse()

    session = FakeSession()
    client = IsoClient(session=session)
    url = client.get_latest_iso_url()

    assert url == "https://example.com/latest.iso"
    assert any("vlscppe.microsoft.com/tags" in call for call in session.calls)
    assert any("ov-df.microsoft.com" in call for call in session.calls)
    links_call = next(c for c in session.calls if "GetProductDownloadLinksBySku" in c)
    assert "SKU=41" in links_call
