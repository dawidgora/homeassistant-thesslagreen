"""Verify the AirPack4 clock format and its daily synchronization."""

from datetime import datetime, timedelta
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.thessla_green import coordinator as module
from custom_components.thessla_green.airpack4_clock import (
    clock_needs_update, decode_datetime, encode_datetime,
)
from custom_components.thessla_green.const import DEVICE_AIRPACK4, DEVICE_AIRPACK4_400H, DEVICE_PARTICLE
from custom_components.thessla_green.modbus_controller import (
    ControllerData, ControllerException, ThesslaGreenModbusController,
)

# Read from a real AirPack4 400h on Wednesday, 2026-12-30.
MEASURED = [0x2612, 0x3002, 0x2121, 0x5500]
MEASURED_TIME = datetime(2026, 12, 30, 21, 21, 55)


def test_measured_clock_round_trip():
    assert decode_datetime(MEASURED) == MEASURED_TIME
    assert encode_datetime(MEASURED_TIME) == MEASURED


@pytest.mark.parametrize("registers", [[0, 0, 0, 0], [0x2613, 0x3002, 0, 0], [0x26AA, 0x3002, 0, 0], [0xFFFF] * 4])
def test_invalid_clock_is_corrected(registers):
    assert decode_datetime(registers) is None
    assert clock_needs_update(registers, MEASURED_TIME)


@pytest.mark.parametrize("seconds,expected", [(0, False), (30, False), (-30, False), (31, True), (-3600, True)])
def test_tolerance(seconds, expected):
    assert clock_needs_update(MEASURED, MEASURED_TIME + timedelta(seconds=seconds)) is expected


def test_wrong_weekday_is_corrected():
    assert clock_needs_update([0x2612, 0x3003, 0x2121, 0x5500], MEASURED_TIME)


@pytest.fixture
def client():
    with patch("custom_components.thessla_green.modbus_controller.AsyncModbusTcpClient") as factory:
        client = factory.return_value
        client.connected = True
        client.read_holding_registers = AsyncMock(
            return_value=SimpleNamespace(isError=lambda: False, registers=list(MEASURED)))
        client.write_registers = AsyncMock(return_value=SimpleNamespace(isError=lambda: False))
        yield client


@pytest.mark.asyncio
async def test_clock_is_written_as_one_block_only_when_off(client):
    controller = ThesslaGreenModbusController("gateway", 502, 10, device_type=DEVICE_AIRPACK4_400H)
    assert not await controller.sync_clock(lambda: MEASURED_TIME)
    client.write_registers.assert_not_awaited()
    assert await controller.sync_clock(lambda: datetime(2026, 12, 30, 20, 12, 48))
    client.read_holding_registers.assert_awaited_with(address=0, count=4, device_id=10)
    client.write_registers.assert_awaited_once_with(
        address=0, values=[0x2612, 0x3002, 0x2012, 0x4800], device_id=10)


@pytest.mark.asyncio
async def test_rejected_clock_write_is_reported(client):
    client.write_registers.return_value = SimpleNamespace(isError=lambda: True)
    controller = ThesslaGreenModbusController("gateway", 502, 10, device_type=DEVICE_AIRPACK4_400H)
    with pytest.raises(ControllerException):
        await controller.sync_clock(lambda: datetime(2027, 1, 1))


@pytest.mark.asyncio
async def test_sync_runs_at_start_and_after_the_dst_change(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    controller = SimpleNamespace(fetch_data=AsyncMock(return_value=ControllerData()), sync_clock=AsyncMock())
    coordinator = module.ThesslaGreenCoordinator(hass, controller, 30, sync_clock=True)
    try:
        for now, calls in (
            (datetime(2027, 3, 27, 12), 1), (datetime(2027, 3, 27, 23, 59), 1),
            (datetime(2027, 3, 28, 3, 29), 1), (datetime(2027, 3, 28, 3, 30), 2),
            (datetime(2027, 3, 28, 18), 2),
        ):
            with patch.object(module, "local_now", return_value=now):
                await coordinator._async_update_data()
            assert controller.sync_clock.await_count == calls
    finally:
        await hass.async_stop()


@pytest.mark.asyncio
async def test_failed_sync_keeps_data(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    data = ControllerData(input={16: 93})
    controller = SimpleNamespace(fetch_data=AsyncMock(return_value=data),
                                 sync_clock=AsyncMock(side_effect=ControllerException("rejected")))
    coordinator = module.ThesslaGreenCoordinator(hass, controller, 30, sync_clock=True)
    try:
        assert await coordinator._async_update_data() is data
    finally:
        await hass.async_stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("device_type,expected", [
    (None, False), (DEVICE_PARTICLE, False), (DEVICE_AIRPACK4, True), (DEVICE_AIRPACK4_400H, True)])
async def test_only_airpack4_clock_is_synchronized(device_type, expected):
    integration = import_module("custom_components.thessla_green")
    data = {"host": "gateway", "port": 502, "slave": 10}
    if device_type:
        data["device_type"] = device_type
    hass = SimpleNamespace(data={}, config_entries=SimpleNamespace(async_forward_entry_setups=AsyncMock()))
    with patch.object(integration, "ThesslaGreenModbusController"), \
            patch.object(integration, "ThesslaGreenCoordinator") as factory:
        factory.return_value.async_config_entry_first_refresh = AsyncMock()
        assert await integration.async_setup_entry(hass, MagicMock(entry_id="entry", data=data, options={}))
        assert factory.call_args.kwargs["sync_clock"] is expected
