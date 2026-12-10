"""Lives in `wcl_app.game`; this alias lets frontends import it through `warcraftlogs_client.services`."""

import sys
from typing import TYPE_CHECKING

from wcl_app import game as _module

if TYPE_CHECKING:  # the names callers import through this alias
    from wcl_app.game import DEFAULT_GAME_VERSION as DEFAULT_GAME_VERSION
    from wcl_app.game import DEFAULT_SITE_API_URL as DEFAULT_SITE_API_URL
    from wcl_app.game import GameChoice as GameChoice
    from wcl_app.game import GameService as GameService

sys.modules[__name__] = _module
