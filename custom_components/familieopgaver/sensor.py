"""Sensors exposed by Familieopgaver."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

SENSORS = (
    ("coins", "Coins", "coins"),
    ("tasks_total", "Opgaver i dag", "total"),
    ("tasks_open", "Åbne opgaver", "open"),
    ("tasks_pending", "Afventer godkendelse", "pending"),
    ("tasks_done", "Udførte opgaver", "done"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create family member sensors."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[tuple[int, str, int]] = set()

    def add_new_entities() -> None:
        entities = []
        for member in coordinator.data.get("members", []):
            if member.get("parent"):
                continue
            try:
                member_id = int(member["id"])
            except (TypeError, ValueError, KeyError):
                continue
            for key, label, _ in SENSORS:
                identity = (member_id, key, 0)
                if identity not in known:
                    known.add(identity)
                    entities.append(FamilieopgaverMemberSensor(coordinator, entry, member_id, key, label))
            child = next((row for row in coordinator.data.get("children", [])
                          if row.get("id") == member_id), {})
            for task in child.get("tasks", []):
                try:
                    task_id = int(task["id"])
                except (KeyError, TypeError, ValueError):
                    continue
                identity = (member_id, "task", task_id)
                if identity not in known:
                    known.add(identity)
                    entities.append(FamilieopgaverTaskSensor(coordinator, entry, member_id, task_id))
            for reward in coordinator.data.get("rewards", []):
                try:
                    reward_id = int(reward["id"])
                except (KeyError, TypeError, ValueError):
                    continue
                if member_id not in reward.get("eligible_child_ids", []):
                    continue
                identity = (member_id, "reward", reward_id)
                if identity not in known:
                    known.add(identity)
                    entities.append(FamilieopgaverRewardSensor(coordinator, entry, member_id, reward_id))
        if entities:
            async_add_entities(entities)

    add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(add_new_entities))


class FamilieopgaverMemberSensor(CoordinatorEntity, SensorEntity):
    """A stable-ID sensor for one family member."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:clipboard-check-outline"

    def __init__(self, coordinator, entry, member_id: int, key: str, label: str):
        super().__init__(coordinator)
        self._entry = entry
        self._member_id = member_id
        self._key = key
        self._attr_name = label
        self._attr_unique_id = f"{entry.entry_id}_member_{member_id}_{key}"
        if key == "coins":
            self._attr_icon = "mdi:cash-multiple"

    def _member(self):
        return next((m for m in self.coordinator.data.get("members", []) if m.get("id") == self._member_id), None)

    def _child(self):
        return next((c for c in self.coordinator.data.get("children", []) if c.get("id") == self._member_id), None)

    @property
    def device_info(self) -> DeviceInfo:
        member = self._member() or {}
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._entry.entry_id}_{self._member_id}")},
            name=str(member.get("name", f"Medlem {self._member_id}")),
            manufacturer="Familieopgaver",
            model="Familiemedlem",
        )

    @property
    def available(self) -> bool:
        return super().available and self._member() is not None

    @property
    def native_value(self):
        member = self._member()
        if member is None:
            return None
        if self._key == "coins":
            return member.get("coins", 0)
        child = self._child() or {}
        return child.get("statistics", {}).get(self._key.split("tasks_", 1)[-1], 0)

    @property
    def extra_state_attributes(self):
        if self._key != "tasks_total":
            return None
        child = self._child() or {}
        tasks = child.get("tasks", [])
        return {
            "date": self.coordinator.data.get("date"),
            "tasks": [
                {
                    "id": t.get("id"),
                    "title": t.get("title"),
                    "status": t.get("status"),
                    "coins": t.get("coins"),
                    "period": t.get("period"),
                    "comment": t.get("comment"),
                    "icon_url": t.get("icon_url"),
                }
                for t in tasks[:100]
            ],
        }


class FamilieopgaverTaskSensor(FamilieopgaverMemberSensor):
    """Individual daily task with an entity identity that survives renaming."""

    _attr_icon = "mdi:clipboard-text-outline"

    def __init__(self, coordinator, entry, member_id: int, task_id: int):
        super().__init__(coordinator, entry, member_id, "task", "Opgave")
        self._task_id = task_id
        self._attr_unique_id = f"{entry.entry_id}_member_{member_id}_task_{task_id}"

    def _task(self):
        child = self._child() or {}
        return next((task for task in child.get("tasks", [])
                     if task.get("id") == self._task_id), None)

    @property
    def name(self):
        task = self._task()
        return str(task.get("title", f"Opgave {self._task_id}")) if task else f"Opgave {self._task_id}"

    @property
    def available(self) -> bool:
        return super().available and self._task() is not None

    @property
    def native_value(self):
        task = self._task()
        return task.get("status") if task else None

    @property
    def extra_state_attributes(self):
        task = self._task()
        if task is None:
            return None
        return {
            "task_id": self._task_id,
            "child_id": self._member_id,
            "coins": task.get("coins"),
            "comment": task.get("comment"),
            "period": task.get("period"),
            "approval_required": bool(task.get("approval")),
            "icon_url": task.get("icon_url"),
            "date": self.coordinator.data.get("date"),
        }


class FamilieopgaverRewardSensor(FamilieopgaverMemberSensor):
    """An individual reward for an eligible family member."""

    _attr_icon = "mdi:gift-outline"

    def __init__(self, coordinator, entry, member_id: int, reward_id: int):
        super().__init__(coordinator, entry, member_id, "reward", "Belønning")
        self._reward_id = reward_id
        self._attr_unique_id = f"{entry.entry_id}_member_{member_id}_reward_{reward_id}"

    def _reward(self):
        return next((reward for reward in self.coordinator.data.get("rewards", [])
                     if reward.get("id") == self._reward_id), None)

    @property
    def name(self):
        reward = self._reward()
        return str(reward.get("title", f"Belønning {self._reward_id}")) if reward else f"Belønning {self._reward_id}"

    @property
    def available(self) -> bool:
        return super().available and self._reward() is not None

    @property
    def native_value(self):
        reward = self._reward()
        member = self._member()
        if not reward or not member or not reward.get("active"):
            return "inactive"
        if self._member_id not in reward.get("eligible_child_ids", []):
            return "not_eligible"
        return "available" if member.get("coins", 0) >= reward.get("cost", 0) else "insufficient_coins"

    @property
    def extra_state_attributes(self):
        reward = self._reward()
        if not reward:
            return None
        return {
            "reward_id": self._reward_id,
            "child_id": self._member_id,
            "cost": reward.get("cost"),
            "icon_url": reward.get("icon_url"),
            "active": bool(reward.get("active")),
        }
