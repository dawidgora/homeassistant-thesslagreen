import logging
from datetime import timedelta

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .modbus_controller import ThesslaGreenModbusController, ControllerData

_LOGGER = logging.getLogger(__name__)

# The clock day starts after the 02:00/03:00 DST change, so it is fixed the same night.
CLOCK_SYNC_TIME = timedelta(hours=3, minutes=30)


def local_now():
    """Wall-clock time in the Home Assistant time zone, as shown on the unit."""
    return dt_util.now().replace(tzinfo=None)


class ThesslaGreenCoordinator(DataUpdateCoordinator[ControllerData]):

    def __init__(self, hass, controller: ThesslaGreenModbusController, scan_interval: int, config_entry=None,
                 sync_clock: bool = False):
        super().__init__(
            hass=hass,
            logger=_LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
            config_entry=config_entry,
        )
        self.controller = controller
        self._sync_clock = sync_clock
        self._clock_day = None

    async def _async_update_data(self):
        try:
            data = await self.controller.fetch_data()
        except Exception as error:
            raise UpdateFailed(str(error)) from error
        if self._sync_clock:
            await self._async_sync_clock()
        return data

    async def _async_sync_clock(self):
        """Check the clock at startup and once a day; never fail the data update."""
        day = (local_now() - CLOCK_SYNC_TIME).date()
        if day == self._clock_day:
            return
        self._clock_day = day
        try:
            if await self.controller.sync_clock(local_now):
                _LOGGER.info("Recuperator clock corrected")
        except Exception as error:
            _LOGGER.warning("Unable to synchronize the recuperator clock: %s", error)

    @property
    def safe_data(self) -> ControllerData:
        return self.data or ControllerData()
