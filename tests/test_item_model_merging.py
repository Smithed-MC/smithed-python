"""Welding item model definitions that dispatch on `custom_model_data`."""

from beet import ItemModel, ResourcePack
import pytest

from smithed.weld import run_weld
from smithed.weld.toolchain.process import PackProcessor, PackWithName

SWORD = "minecraft:diamond_sword"
HELMET = "minecraft:netherite_helmet"


def _model(name):
    return {"type": "minecraft:model", "model": name}


def _dispatch(item, *entries, fallback=None):
    return {
        "type": "minecraft:range_dispatch",
        "property": "minecraft:custom_model_data",
        "entries": [
            {"threshold": threshold, "model": _model(name)}
            for threshold, name in entries
        ],
        "fallback": fallback or _model(f"minecraft:item/{item}"),
    }


def _item_pack(path, model, *, overlay=False):
    pack = ResourcePack()
    target = (
        pack.overlays.setdefault("modern", supported_formats=[46, 90])
        if overlay
        else pack
    )
    target[ItemModel][path] = ItemModel({"model": model})
    return pack


def _weld(monkeypatch, sources):
    monkeypatch.setattr(
        PackProcessor,
        "create_packs",
        lambda self, name: [PackWithName(sources[name], name)],
    )
    return run_weld(sources, config={"minecraft": "1.21.11"})


def _models_at(pack, path, pack_format=75):
    """Every physical copy of an item definition active at a format."""
    model = pack[ItemModel][path].data["model"] if path in pack[ItemModel] else None
    for overlay in pack.overlays.values():
        lower, upper = overlay.supported_formats
        if lower <= pack_format <= upper and path in overlay[ItemModel]:
            model = overlay[ItemModel][path].data["model"]
    return model


def _entries(node):
    return [(e["threshold"], e["model"]["model"]) for e in node["entries"]]


@pytest.mark.parametrize("first_in_overlay", [False, True])
def test_thresholds_from_both_packs_are_kept(monkeypatch, first_in_overlay):
    first = _item_pack(
        SWORD,
        _dispatch("diamond_sword", (1450003, "a:chilling")),
        overlay=first_in_overlay,
    )
    second = _item_pack(
        SWORD, _dispatch("diamond_sword", (888501, "b:club"), (888502, "b:axe"))
    )

    with _weld(monkeypatch, {"first": first, "second": second}) as ctx:
        assert _entries(_models_at(ctx.assets, SWORD)) == [
            (888501, "b:club"),
            (888502, "b:axe"),
            (1450003, "a:chilling"),
        ]


def test_later_pack_wins_a_shared_threshold(monkeypatch):
    first = _item_pack(SWORD, _dispatch("diamond_sword", (1, "a:one")))
    second = _item_pack(SWORD, _dispatch("diamond_sword", (1, "b:one")))

    with _weld(monkeypatch, {"first": first, "second": second}) as ctx:
        assert _entries(_models_at(ctx.assets, SWORD)) == [(1, "b:one")]


@pytest.mark.parametrize("dispatch_first", [False, True])
def test_other_model_tree_becomes_the_fallback(monkeypatch, dispatch_first):
    trims = {
        "type": "minecraft:select",
        "property": "minecraft:trim_material",
        "cases": [{"when": "minecraft:gold", "model": _model("b:gold_trim")}],
        "fallback": _model("minecraft:item/netherite_helmet"),
    }
    dispatcher = _item_pack(
        HELMET, _dispatch("netherite_helmet", (1450200, "a:scouts")), overlay=True
    )
    selector = _item_pack(HELMET, trims)
    packs = [("dispatch", dispatcher), ("select", selector)]
    sources = dict(packs if dispatch_first else reversed(packs))

    with _weld(monkeypatch, sources) as ctx:
        model = _models_at(ctx.assets, HELMET)
        assert _entries(model) == [(1450200, "a:scouts")]
        assert model["fallback"] == trims


def test_uncombinable_definitions_warn(monkeypatch, caplog):
    first = _item_pack(SWORD, _model("a:sword"))
    second = _item_pack(SWORD, _model("b:sword"))

    with _weld(monkeypatch, {"first": first, "second": second}):
        pass

    assert f"Conflict unresolved at '{SWORD}'" in caplog.text
