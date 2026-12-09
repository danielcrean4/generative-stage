"""The picture of each record (#56): the chosen image, else a 3D file for the page to draw a still of."""

# ruff: noqa: F811  (fixtures are imported, then named as arguments)
from http.client import HTTPConnection

from test_api_v1 import Api, api, entity, project  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n"


def put(api: Api, name: str, data: bytes = PNG) -> None:
    file = api.root / "runs" / "run-1" / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(data)


def choose(api: Api, project: str, record: dict, candidate: str, slot: str = "main") -> None:  # type: ignore[type-arg]
    base = f"{project}/entities/{record['id']}"
    if slot == "main":
        api.ok("POST", f"{base}/runs", {"run_id": "run-1"}, 201)
    api.ok("POST", f"{base}/chosen", {"run_id": "run-1", "candidate": candidate, "slot": slot}, 201)


def test_a_record_with_an_image_has_its_picture_and_one_with_nothing_has_none(
    api: Api, project: str
) -> None:
    put(api, "lamp.png")
    lamp, crate = entity(api, project, "prop", "Lamp"), entity(api, project, "prop", "Crate")
    choose(api, project, lamp, "lamp.png")
    found = api.ok("GET", f"{project}/pictures")["pictures"]
    assert set(found) == {lamp["id"]}
    assert found[lamp["id"]]["type"] == "image" and found[lamp["id"]]["slot"] == "main"
    assert found[lamp["id"]]["url"].startswith(
        f"{project}/entities/{lamp['id']}/chosen/main/file?v="
    )
    assert crate["id"] not in found
    client = HTTPConnection("127.0.0.1", api.port, timeout=10)
    client.request("GET", found[lamp["id"]]["url"])
    response = client.getresponse()
    assert (response.status, response.read()) == (200, PNG)  # the url serves the file


def test_an_image_beats_a_model_and_a_model_stands_in_when_that_is_all_there_is(
    api: Api, project: str
) -> None:
    put(api, "crate.glb", b"glTF")
    put(api, "crate.png")
    crate = entity(api, project, "prop", "Crate")
    choose(api, project, crate, "crate.glb", "mesh")
    assert api.ok("GET", f"{project}/pictures")["pictures"][crate["id"]]["type"] == "model"
    choose(api, project, crate, "crate.png", "icon")
    got = api.ok("GET", f"{project}/pictures")["pictures"][crate["id"]]
    assert got["type"] == "image" and got["slot"] == "icon"


def test_a_choice_whose_file_is_gone_and_a_kind_filter(api: Api, project: str) -> None:
    put(api, "a.png")
    gone = entity(api, project, "prop", "Gone")
    choose(api, project, gone, "a.png")
    (api.root / "runs" / "run-1" / "a.png").unlink()
    person = entity(api, project, "character", "Mara")
    put(api, "mara.png")
    choose(api, project, person, "mara.png")
    assert list(api.ok("GET", f"{project}/pictures")["pictures"]) == [person["id"]]
    assert api.ok("GET", f"{project}/pictures?kind=prop")["pictures"] == {}
