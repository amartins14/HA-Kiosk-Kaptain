"""Test helpers: a scripted tablet on the HA WebSocket API."""

from __future__ import annotations

import base64

INSTALL_ID = "1b4e28ba-2fa1-11d2-883f-0016d3cca427"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"
JPEG_B64 = base64.b64encode(JPEG).decode()


def register_msg(msg_id: int, installation_id: str = INSTALL_ID) -> dict:
    return {
        "id": msg_id,
        "type": "kaptain/register",
        "protocol": 1,
        "installation_id": installation_id,
        "app_version": "0.1.0",
        "device": {"manufacturer": "samsung", "model": "SM-T580", "android_version": "8.1.0", "sdk": 27},
    }


class FakeTablet:
    """A tablet's control connection: register once, then read channel events."""

    def __init__(self, client, installation_id: str = INSTALL_ID) -> None:
        self.client = client
        self.installation_id = installation_id
        self._id = 100

    def next_id(self) -> int:
        self._id += 1
        return self._id

    async def register(self) -> dict:
        await self.client.send_json(register_msg(1, self.installation_id))
        return await self.client.receive_json()

    async def event(self) -> dict:
        msg = await self.client.receive_json()
        assert msg["type"] == "event", msg
        return msg["event"]

    async def until(self, kind: str) -> dict:
        """Read channel events until one of this kind."""
        while True:
            event = await self.event()
            if event["kind"] == kind:
                return event

    async def call(self, payload: dict) -> dict:
        """Send a tablet command and return its result message (skipping channel events)."""
        payload = {"id": self.next_id(), "installation_id": self.installation_id, **payload}
        await self.client.send_json(payload)
        while True:
            msg = await self.client.receive_json()
            if msg.get("id") == payload["id"] and msg["type"] == "result":
                return msg


async def adopted_tablet(hass, hass_ws_client, name: str = "My tablet") -> tuple[FakeTablet, object]:
    """A registered, adopted tablet with its config already read, plus an admin client."""
    tablet = FakeTablet(await hass_ws_client(hass))
    await tablet.register()
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID, "name": name})
    assert (await admin.receive_json())["success"]
    await tablet.until("config")
    await hass.async_block_till_done()
    return tablet, admin
