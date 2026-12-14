"""Merge policy for item model definitions (`assets/<namespace>/items/*.json`).

Since 1.21.4 these replace the `overrides` list in vanilla item models, which
`beet.contrib.model_merging` already combines. Without the same for item
definitions, two packs that add `custom_model_data` items to one vanilla item
cannot both work: one file silently wins.
"""

import logging
from copy import deepcopy
from typing import cast

from beet import ItemModel, ResourcePack

from smithed.type import JsonDict

logger = logging.getLogger("weld")


def _unprefixed(value: object) -> str:
    return str(value).removeprefix("minecraft:")


def _is_default(node: JsonDict, path: str) -> bool:
    """Whether a node only renders the vanilla model of the item being defined."""
    namespace, _, item = path.partition(":")
    return (
        namespace == "minecraft"
        and _unprefixed(node.get("type")) == "model"
        and "tints" not in node
        and _unprefixed(node.get("model")) == f"item/{item}"
    )


def _is_custom_model_data_dispatch(node: JsonDict) -> bool:
    return (
        _unprefixed(node.get("type")) == "range_dispatch"
        and _unprefixed(node.get("property")) == "custom_model_data"
    )


def _merge_nodes(current: JsonDict, incoming: JsonDict, path: str) -> JsonDict | None:
    """Combine two model trees, or return None if one would have to be dropped.

    As with `overrides`, the incoming pack wins when both define a threshold.
    """
    if current == incoming or _is_default(current, path):
        return incoming
    if _is_default(incoming, path):
        return current

    current_dispatches = _is_custom_model_data_dispatch(current)
    incoming_dispatches = _is_custom_model_data_dispatch(incoming)

    if current_dispatches and incoming_dispatches:
        if current.get("index", 0) != incoming.get("index", 0):
            return None
        if current.get("scale", 1) != incoming.get("scale", 1):
            return None

        entries = {
            cast(float, entry["threshold"]): entry
            for node in (current, incoming)
            for entry in cast(list[JsonDict], node["entries"])
        }
        merged = {**current, **incoming}
        merged["entries"] = [entries[threshold] for threshold in sorted(entries)]

        fallbacks = [
            cast(JsonDict, n["fallback"])
            for n in (current, incoming)
            if "fallback" in n
        ]
        if len(fallbacks) == 2:
            fallback = _merge_nodes(fallbacks[0], fallbacks[1], path)
            if fallback is None:
                return None
            merged["fallback"] = fallback

        return cast(JsonDict, merged)

    # One side dispatches: keep the other tree (armor trims, for example) for
    # every stack that matches no threshold.
    if current_dispatches:
        own = cast(JsonDict, current.get("fallback", incoming))
        fallback = _merge_nodes(own, incoming, path)
        return None if fallback is None else {**current, "fallback": fallback}
    if incoming_dispatches:
        own = cast(JsonDict, incoming.get("fallback", current))
        fallback = _merge_nodes(current, own, path)
        return None if fallback is None else {**incoming, "fallback": fallback}

    return None


def merge_item_models(
    pack: ResourcePack, path: str, current: ItemModel, conflict: ItemModel, /
) -> bool:
    """Merge `conflict` into `current`. Returns False to defer to the next policy."""
    # Files with weld rules belong to the conflicts handler.
    if current.data.get("__smithed__") or conflict.data.get("__smithed__"):
        return False

    try:
        model = _merge_nodes(current.data["model"], conflict.data["model"], path)
    except AttributeError, KeyError, TypeError:
        model = None

    if model is None:
        # The conflicts handler warns about other namespaces but not this one.
        if path.startswith("minecraft:"):
            logger.warning(
                f"Conflict unresolved at '{path}'.\nItem definitions are different"
                " and cannot be combined."
            )
        return False

    current.set_content(deepcopy({**current.data, **conflict.data, "model": model}))
    return True
