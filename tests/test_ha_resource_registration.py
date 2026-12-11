"""Behavioral checks for the Lovelace resource updater without HA installed."""
import ast
import asyncio
from pathlib import Path
import unittest
from types import SimpleNamespace


class FakeResources:
    def __init__(self, items):
        self.items = [dict(x) for x in items]
        self.loaded = False
        self.created = []
        self.updated = []
        self.deleted = []

    async def async_get_info(self):
        self.loaded = True
        return {"resources": len(self.items)}

    def async_items(self):
        assert self.loaded, "Must load resource storage before reading"
        return self.items

    async def async_create_item(self, item):
        assert self.loaded
        self.created.append(dict(item))
        self.items.append({"id": "new", **item})

    async def async_update_item(self, item_id, changes):
        assert self.loaded
        self.updated.append((item_id, dict(changes)))
        next(x for x in self.items if x["id"] == item_id).update(changes)

    async def async_delete_item(self, item_id):
        assert self.loaded
        self.deleted.append(item_id)
        self.items = [x for x in self.items if x["id"] != item_id]


class Log:
    def info(self, *args):
        pass
    def warning(self, *args):
        pass


class ResourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path("custom_components/familieopgaver/__init__.py").read_text()
        tree = ast.parse(source)
        node = next(x for x in tree.body if isinstance(x, ast.AsyncFunctionDef)
                    and x.name == "async_register_dashboard_resource")
        namespace = {
            "HomeAssistant": object, "LOVELACE_DATA": "lovelace",
            "MODE_STORAGE": "storage", "ResourceStorageCollection": FakeResources,
            "CARD_BASE_URL": "/familieopgaver/kitchen-card.js", "DOMAIN": "familieopgaver",
            "_LOGGER": Log(),
        }
        async def integration(hass, domain):
            return SimpleNamespace(manifest={"version": "1.4.2-beta.1"})
        namespace["async_get_integration"] = integration
        exec(compile(ast.Module(body=[node], type_ignores=[]), "<resource>", "exec"), namespace)
        cls.register = namespace["async_register_dashboard_resource"]

    def run_registration(self, items, mode="storage"):
        resources = FakeResources(items)
        hass = SimpleNamespace(data={"lovelace": SimpleNamespace(
            resource_mode=mode, resources=resources)})
        asyncio.run(type(self).register(hass))
        return resources

    def test_create_once_without_touching_other_resources(self):
        other = {"id": "other", "url": "/local/another-card.js", "res_type": "module"}
        result = self.run_registration([other])
        self.assertEqual(len(result.created), 1)
        self.assertEqual(result.items[0], other)
        self.assertEqual(result.created[0]["url"],
                         "/familieopgaver/kitchen-card.js?v=1.4.2-beta.1")

    def test_update_existing_manual_url_and_keep_id(self):
        result = self.run_registration([
            {"id": "old", "url": "/familieopgaver/kitchen-card.js?v=1411",
             "res_type": "module"}
        ])
        self.assertEqual(len(result.created), 0)
        self.assertEqual(result.items[0]["id"], "old")
        self.assertEqual(result.items[0]["url"],
                         "/familieopgaver/kitchen-card.js?v=1.4.2-beta.1")

    def test_noop_when_version_is_current(self):
        result = self.run_registration([
            {"id": "existing", "url": "/familieopgaver/kitchen-card.js?v=1.4.2-beta.1",
             "res_type": "module"}
        ])
        self.assertEqual(result.created, [])
        self.assertEqual(result.updated, [])
        self.assertEqual(result.deleted, [])

    def test_remove_exact_duplicate_not_other_resources(self):
        result = self.run_registration([
            {"id": "a", "url": "/familieopgaver/kitchen-card.js?v=1411",
             "res_type": "module"},
            {"id": "b", "url": "/familieopgaver/kitchen-card.js",
             "res_type": "module"},
            {"id": "c", "url": "/familieopgaver/another-card.js",
             "res_type": "module"},
        ])
        self.assertEqual(result.deleted, ["b"])
        self.assertEqual({x["id"] for x in result.items}, {"a", "c"})

    def test_do_not_modify_yaml_resource_mode(self):
        result = self.run_registration([], mode="yaml")
        self.assertFalse(result.loaded)
        self.assertEqual(result.created, [])


if __name__ == "__main__":
    unittest.main()
