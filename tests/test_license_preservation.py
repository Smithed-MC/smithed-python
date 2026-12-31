import json
from zipfile import ZipFile

import pytest

from smithed.weld import run_weld


def make_pack(path, files, pack_id=None, resource=False):
    metadata = {"pack": {"pack_format": 61, "description": "test"}}
    if pack_id is not None:
        metadata["id"] = pack_id
    content = (
        {"assets/test/models/item/test.json": "{}"}
        if resource
        else {"data/test/function/test.mcfunction": "say test"}
    )
    entries = {"pack.mcmeta": json.dumps(metadata), **content, **files}
    if path.suffix == ".zip":
        path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(path, "w") as archive:
            for name, content in entries.items():
                archive.writestr(name, content)
    else:
        for name, content in entries.items():
            file = path / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content.encode() if isinstance(content, str) else content)
    return path


@pytest.mark.parametrize("resource", [False, True])
def test_root_licenses_survive_welding(tmp_path, resource):
    # These names deliberately collide: preserve both author's notices.
    first = make_pack(
        tmp_path / "first" / "same.zip",
        {"LICENSE": b"first notice\r\n", "README.md": b"not a license"},
        resource=resource,
    )
    second = make_pack(
        tmp_path / "second" / "same",
        {
            "LICENSE": b"second notice\n",
            "license.txt": b"additional notice",
            "nested/LICENSE": b"nested notice",
        },
        resource=resource,
    )
    output = tmp_path / "output.zip"
    with run_weld([str(first), str(second)], config={"minecraft": "1.21.11"}) as ctx:
        pack, other = (ctx.assets, ctx.data) if resource else (ctx.data, ctx.assets)
        assert not other
        pack.save(path=output, overwrite=True)

    with ZipFile(output) as archive:
        assert archive.read("LICENSE_same") == b"first notice\r\n"
        assert archive.read("LICENSE_same_2") == b"second notice\n"
        assert archive.read("license_same.txt") == b"additional notice"
        assert "README.md" not in archive.namelist()
        assert "nested/LICENSE" not in archive.namelist()


def test_pack_id_and_rewelding_license(tmp_path):
    first = make_pack(
        tmp_path / "unrelated_filename.zip",
        {"LICENSE.md": b"original notice", "LICENSE_prior.txt": b"previous notice"},
        pack_id="Sample ID",
    )
    output = tmp_path / "output.zip"
    with run_weld([str(first)], config={"minecraft": "1.21.11"}) as ctx:
        ctx.data.save(path=output, overwrite=True)
    with ZipFile(output) as archive:
        assert archive.read("LICENSE_sample_id.md") == b"original notice"
        assert archive.read("LICENSE_prior_sample_id.txt") == b"previous notice"
        # The generated license names must also be recognized on subsequent welds.
        final = tmp_path / "final.zip"
        with run_weld([archive], config={"minecraft": "1.21.11"}) as ctx:
            ctx.data.save(path=final, overwrite=True)
    with ZipFile(final) as archive:
        notices = [
            archive.read(name)
            for name in archive.namelist()
            if name.startswith("LICENSE_")
        ]
        assert sorted(notices) == [b"original notice", b"previous notice"]


def test_root_license_is_not_repeated_inside_overlays(tmp_path):
    source = tmp_path / "pack.zip"
    metadata = {
        "pack": {"pack_format": 61, "description": "test"},
        "overlays": {"entries": [{"directory": "variant", "formats": [61, 62]}]},
    }
    with ZipFile(source, "w") as archive:
        archive.writestr("pack.mcmeta", json.dumps(metadata))
        archive.writestr("LICENSE", "notice")
        archive.writestr("data/test/function/test.mcfunction", "say base")
        archive.writestr("variant/data/test/function/test.mcfunction", "say variant")
    output = tmp_path / "output.zip"
    with run_weld([str(source)], config={"minecraft": "1.21.11"}) as ctx:
        assert len(ctx.data.overlays) == 1
        ctx.data.save(path=output, overwrite=True)
    with ZipFile(output) as archive:
        assert [path for path in archive.namelist() if "LICENSE" in path] == [
            "LICENSE_pack"
        ]
