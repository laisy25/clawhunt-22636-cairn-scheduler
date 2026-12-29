"""DAG validation for schedule task graphs."""

from __future__ import annotations

import re

NODE_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
MAX_NODES = 32
MAX_COMMAND = 1000


def validate_nodes(nodes):
    """Validate and normalize a schedule DAG."""
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("nodes must be a non-empty list")
    if len(nodes) > MAX_NODES:
        raise ValueError("too many nodes")
    normalized = []
    names = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("each node must be an object")
        if set(node) - {"name", "command", "depends_on"}:
            raise ValueError("unknown node field")
        name = node.get("name")
        if not isinstance(name, str) or not NODE_NAME.match(name):
            raise ValueError("bad node name")
        if name in names:
            raise ValueError("duplicate node name")
        command = node.get("command")
        if not isinstance(command, str) or not command or len(command) > MAX_COMMAND:
            raise ValueError("bad node command")
        depends_on = node.get("depends_on", [])
        if not isinstance(depends_on, list):
            raise ValueError("depends_on must be a list")
        if len(depends_on) != len(set(depends_on)):
            raise ValueError("duplicate dependency")
        if any(not isinstance(dep, str) for dep in depends_on):
            raise ValueError("dependency must be a string")
        names.add(name)
        normalized.append(
            {"name": name, "command": command, "depends_on": list(depends_on)}
        )
    by_name = {node["name"]: node for node in normalized}
    for node in normalized:
        for dep in node["depends_on"]:
            if dep not in by_name:
                raise ValueError("unknown dependency %r" % dep)
            if dep == node["name"]:
                raise ValueError("node depends on itself")
    # Kahn's algorithm: the graph must be acyclic.
    remaining = {name: set(node["depends_on"]) for name, node in by_name.items()}
    ready = sorted(name for name, deps in remaining.items() if not deps)
    seen = 0
    while ready:
        name = ready.pop(0)
        seen += 1
        for other, deps in remaining.items():
            if name in deps:
                deps.discard(name)
                if not deps and other not in ready:
                    ready.append(other)
        ready.sort()
    if seen != len(normalized):
        raise ValueError("dependency cycle")
    return normalized
