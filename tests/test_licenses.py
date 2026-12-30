"""Ensure source pack license notices survive the actual Weld output."""

import json
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile

import pytest

from smithed.weld import run_weld


PACK_METADATA = {
    "pack": {
        "description": "license fixture",
        "pack_format": 61,
    },
    "id": "Pack/ID",
}


def make_pack(path: Path, files: dict[str, bytes], kind: str, stack: ExitStack):
    if kind == "directory":
        for name, contents in files.items():
            target = path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
        return str(path)

    path = path.with_suffix(".zip")
    with ZipFile(path, "w") as archive:
        for name, contents in files.items():
            archive.writestr(name, contents)
    if kind == "open_zip":
        return stack.enter_context(ZipFile(path))
    return str(path)


@pytest.mark.parametrize("kind", ["directory", "zip", "open_zip"])
@pytest.mark.parametrize("pack_type", ["data", "assets"])
def test_weld_preserves_root_license_files(tmp_path, kind, pack_type):
    first_license = b"first notice\r\n\xff\n"
    second_license = b"second notice\n"
    third_license = b"third notice\r\n"
    with ExitStack() as stack:
        packs = []
        for index, licenses in enumerate(
            [
                {"LICENSE": first_license, "license.txt": second_license},
                {"LICENSE": third_license},
            ],
            start=1,
        ):
            resource = (
                f"data/pack{index}/function/test.mcfunction"
                if pack_type == "data"
                else f"assets/pack{index}/lang/en_us.json"
            )
            files = {
                "pack.mcmeta": json.dumps(PACK_METADATA).encode(),
                resource: b"say test" if pack_type == "data" else b'{"test":"test"}',
                "README.md": b"not a license",
                "nested/LICENSE": b"not a root license",
                **licenses,
            }
            packs.append(make_pack(tmp_path / f"pack{index}", files, kind, stack))

        output = tmp_path / "welded.zip"
        with run_weld(packs, config={"minecraft": "1.21.11"}) as ctx:
            result = ctx.data if pack_type == "data" else ctx.assets
            other = ctx.assets if pack_type == "data" else ctx.data
            assert not other
            result.save(path=output, overwrite=True)

    with ZipFile(output) as archive:
        licenses = {
            name: archive.read(name)
            for name in archive.namelist()
            if "/" not in name and name.lower().startswith("license")
        }
        assert licenses == {
            "LICENSE_pack_id": first_license,
            "license_pack_id.txt": second_license,
            "LICENSE_pack_id_2": third_license,
        }
        assert "README.md" not in archive.namelist()
        assert "nested/LICENSE" not in archive.namelist()


def test_weld_uses_source_basename_if_no_id(tmp_path):
    metadata = {"pack": PACK_METADATA["pack"]}
    with ExitStack() as stack:
        pack = make_pack(
            tmp_path / "private-parent" / "My Pack",
            {
                "pack.mcmeta": json.dumps(metadata).encode(),
                "data/test/function/test.mcfunction": b"say hello",
                "LICENSE.md": b"notice",
            },
            "directory",
            stack,
        )

        output = tmp_path / "welded.zip"
        with run_weld([pack], config={"minecraft": "1.21.11"}) as ctx:
            ctx.data.save(path=output, overwrite=True)

    with ZipFile(output) as archive:
        assert archive.read("LICENSE_my_pack.md") == b"notice"


def test_weld_preserves_overlay_only_pack_license_at_root(tmp_path):
    metadata = {
        "id": "overlay",
        "pack": PACK_METADATA["pack"],
        "overlays": {"entries": [{"directory": "only", "formats": [61, 62]}]},
    }
    with ExitStack() as stack:
        pack = make_pack(
            tmp_path / "overlay",
            {
                "pack.mcmeta": json.dumps(metadata).encode(),
                "only/data/test/function/test.mcfunction": b"say overlay",
                "LICENSE": b"root notice",
                "only/LICENSE": b"overlay notice is not a root license",
            },
            "zip",
            stack,
        )
        output = tmp_path / "welded.zip"
        with run_weld([pack], config={"minecraft": "1.21.11"}) as ctx:
            assert not ctx.assets
            assert not ctx.data.functions
            assert len(ctx.data.overlays) == 1
            ctx.data.save(path=output, overwrite=True)

    with ZipFile(output) as archive:
        assert archive.read("LICENSE_overlay") == b"root notice"
        assert sum("LICENSE" in name for name in archive.namelist()) == 1


@pytest.mark.filterwarnings("ignore:Duplicate name.* 'pack.mcmeta':UserWarning")
@pytest.mark.filterwarnings("ignore:Duplicate name.* 'pack.png':UserWarning")
def test_weld_licenses_do_not_collide_in_combined_fabric_jar(tmp_path):
    with ExitStack() as stack:
        data = make_pack(
            tmp_path / "data",
            {
                "pack.mcmeta": json.dumps(PACK_METADATA).encode(),
                "data/test/function/test.mcfunction": b"say hello",
                "LICENSE": b"data notice",
                "License": b"second data notice",
            },
            "zip",
            stack,
        )
        assets = make_pack(
            tmp_path / "assets",
            {
                "pack.mcmeta": json.dumps(PACK_METADATA).encode(),
                "assets/test/lang/en_us.json": b'{"test":"test"}',
                "license": b"assets notice",
            },
            "zip",
            stack,
        )
        output = tmp_path / "welded.jar"
        with run_weld(
            [data, assets], config={"minecraft": "1.21.11"}, as_fabric_mod=True
        ) as ctx:
            with ZipFile(output, "w") as jar:
                ctx.data.dump(jar)
                ctx.assets.dump(jar)

    with ZipFile(output) as archive:
        names = [
            name for name in archive.namelist() if name.lower().startswith("license")
        ]
        assert len(names) == len({name.casefold() for name in names}) == 3
        assert archive.read("LICENSE_pack_id") == b"data notice"
        assert archive.read("License_pack_id_2") == b"second data notice"
        assert archive.read("license_pack_id_3") == b"assets notice"
        assert "fabric.mod.json" in archive.namelist()
