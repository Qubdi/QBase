"""Port of node-reference:server/src/lib/depth.ts: checks on untrusted JSON that never recurse, so input nested far deeper than the call
stack allows is refused, not crashed on."""

from __future__ import annotations

from typing import Any


def exceeds_depth(value: Any, max_depth: int) -> bool:
    """True when `value` nests objects or arrays deeper than `max_depth` levels. A loop with its own stack, not
    recursion: the point is to refuse input so deep that recursing over it (to hash it, say) would overflow."""
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        node, depth = stack.pop()
        if not isinstance(node, dict | list):
            continue
        if depth > max_depth:
            return True
        children = node if isinstance(node, list) else list(node.values())
        stack.extend((child, depth + 1) for child in children)
    return False


def contains_nul(value: Any) -> bool:
    """True when a string anywhere in `value` (or a key) holds the NUL character, which Postgres cannot store in text or
    jsonb. A loop, like `exceeds_depth`."""
    stack: list[Any] = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            if "\u0000" in node:
                return True
        elif isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            for key, child in node.items():
                if "\u0000" in key:
                    return True
                stack.append(child)
    return False
