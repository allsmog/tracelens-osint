from __future__ import annotations

import json

from tracelens.catalog import load_catalog_file
from tracelens.models import DetectionMethod
from tracelens.sherlock_import import (
    convert_site,
    load_sherlock_file,
    looks_like_sherlock,
    sherlock_to_catalog,
)

_SAMPLE = {
    "GitHub": {
        "errorType": "status_code",
        "url": "https://github.com/{}",
        "urlMain": "https://github.com/",
        "username_claimed": "blue",
        "regexCheck": "^[a-z]+$",
    },
    "Reddit": {
        "errorType": "message",
        "errorMsg": "nobody goes by that name",
        "url": "https://reddit.com/user/{}",
        "username_claimed": "spez",
    },
    "PostSite": {
        "errorType": "status_code",
        "url": "https://post.test/{}",
        "request_method": "POST",
        "request_payload": {"username": "{}"},
        "headers": {"X-Api": "1"},
        "errorCode": 422,
    },
    "Adult": {
        "errorType": "status_code",
        "url": "https://nsfw.test/{}",
        "isNSFW": True,
        "username_claimed": "x",
    },
    "Broken": {"urlMain": "https://broken.test/"},  # no url/errorType -> skipped
}


def test_looks_like_sherlock() -> None:
    assert looks_like_sherlock(_SAMPLE) is True
    assert looks_like_sherlock({"version": "1.0", "sources": []}) is False
    assert looks_like_sherlock(["not", "a", "dict"]) is False


def test_convert_site_status_code() -> None:
    used: set[str] = set()
    spec = convert_site("GitHub", _SAMPLE["GitHub"], used_ids=used)
    assert spec is not None
    assert spec.id == "github"
    assert spec.url_template == "https://github.com/{username}"
    assert spec.detection == DetectionMethod.status_code
    assert spec.username_regex == "^[a-z]+$"
    assert spec.known_present == "blue"
    assert spec.request_method == "GET"  # status_code stays GET for evidence


def test_convert_site_message_markers() -> None:
    spec = convert_site("Reddit", _SAMPLE["Reddit"], used_ids=set())
    assert spec is not None
    assert spec.detection == DetectionMethod.message
    assert spec.absent_markers == ("nobody goes by that name",)


def test_convert_site_post_payload_headers() -> None:
    spec = convert_site("PostSite", _SAMPLE["PostSite"], used_ids=set())
    assert spec is not None
    assert spec.request_method == "POST"
    assert spec.request_payload == {"username": "{username}"}  # {} -> {username}
    assert spec.headers == {"X-Api": "1"}
    assert spec.absent_status == (422,)


def test_convert_site_nsfw() -> None:
    spec = convert_site("Adult", _SAMPLE["Adult"], used_ids=set())
    assert spec is not None and spec.nsfw is True


def test_skip_malformed() -> None:
    assert convert_site("Broken", _SAMPLE["Broken"], used_ids=set()) is None


def test_skip_message_site_without_markers() -> None:
    # A message-detection site with no errorMsg would match every username.
    bad = {"errorType": "message", "url": "https://b.test/{}"}
    assert convert_site("NoMarkers", bad, used_ids=set()) is None


def test_slug_uniqueness() -> None:
    used: set[str] = set()
    info_a = {"errorType": "status_code", "url": "https://a/{}"}
    info_b = {"errorType": "status_code", "url": "https://b/{}"}
    a = convert_site("Cool Site", info_a, used_ids=used)
    b = convert_site("Cool Site", info_b, used_ids=used)
    assert a is not None and b is not None
    assert a.id != b.id
    assert a.id == "cool-site" and b.id == "cool-site-2"


def test_sherlock_to_catalog_skips_broken() -> None:
    cat = sherlock_to_catalog(_SAMPLE)
    assert len(cat) == 4  # 5 entries, 1 malformed skipped
    assert {s.id for s in cat} == {"github", "reddit", "postsite", "adult"}


def test_load_sherlock_file(tmp_path) -> None:
    path = tmp_path / "data.json"
    path.write_text(json.dumps(_SAMPLE))
    cat = load_sherlock_file(path, default_reliability=0.6)
    assert cat.get("github").reliability == 0.6


def test_load_catalog_file_autodetects_sherlock(tmp_path) -> None:
    path = tmp_path / "sherlock.json"
    path.write_text(json.dumps(_SAMPLE))
    # load_catalog_file should transparently convert Sherlock format
    cat = load_catalog_file(path)
    assert cat.get("reddit").detection == DetectionMethod.message


def test_real_sherlock_catalog_imports() -> None:
    # The bundled reference clone, if present, should import cleanly.
    import os

    ref = "references/sherlock/sherlock_project/resources/data.json"
    if not os.path.exists(ref):
        return
    cat = load_sherlock_file(ref)
    assert len(cat) > 400
    assert any(s.nsfw for s in cat)
