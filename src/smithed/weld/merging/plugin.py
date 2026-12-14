from beet import Context, ItemModel, JsonFileBase, TagFile
from beet.contrib import model_merging

from smithed.weld.toolchain.process import Pack

from .handler import ConflictsHandler
from .item_models import merge_item_models


def apply_merging(handler: ConflictsHandler, pack: Pack):
    for (_, extension), file_type in pack.resolve_scope_map().items():
        if (
            extension == ".json"
            and issubclass(file_type, JsonFileBase)
            and not issubclass(file_type, TagFile)
        ):
            pack.merge_policy.extend_namespace(file_type, handler)


def beet_default(ctx: Context):
    ctx.require(model_merging.beet_default)
    handler = ctx.inject(ConflictsHandler)

    # Has to be registered before the handler, which would keep only one file.
    ctx.assets.merge_policy.extend_namespace(ItemModel, merge_item_models)

    for pack in ctx.packs:
        apply_merging(handler, pack)


def process(ctx: Context):
    handler = ctx.inject(ConflictsHandler)
    handler.process()
