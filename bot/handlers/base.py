"""Класс Bot — тонкая сборка всех миксинов сценария в один объект."""
from __future__ import annotations

import asyncpg

from config import Settings
from max_api import MaxClient

from ._callbacks import CallbacksMixin
from ._contact import ContactMixin
from ._draft import DraftMixin
from ._entry import EntryMixin
from ._finalize import FinalizeMixin
from ._ident import IdentMixin
from ._inn import InnMixin
from ._params import ParamsMixin
from ._review import ReviewMixin
from ._state import StateMixin
from ._tech import TechMixin
from ._transport import TransportMixin


class Bot(
    EntryMixin,
    DraftMixin,
    ReviewMixin,
    IdentMixin,
    InnMixin,
    TechMixin,
    ParamsMixin,
    ContactMixin,
    CallbacksMixin,
    FinalizeMixin,
    TransportMixin,
    StateMixin,
):
    def __init__(self, settings: Settings, pool: asyncpg.Pool, client: MaxClient):
        self.settings = settings
        self.pool = pool
        self.client = client
