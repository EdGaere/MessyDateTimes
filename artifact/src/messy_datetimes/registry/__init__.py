"""
registry: the systems of the paper and their settings, as data (parsers.json, models.json, prompts.json), read by the
Inspect verbs and by run.
"""
import json
from importlib import resources


def load(name: str):
    """:param name: parsers, models or prompts; :return: the registry's JSON"""
    return json.loads(resources.files("messy_datetimes.registry").joinpath(f"{name}.json").read_text(encoding="utf-8"))
