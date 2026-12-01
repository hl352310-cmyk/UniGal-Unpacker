"""内置引擎适配器。"""

from .buriko import BurikoAdapter
from .g00 import G00Adapter
from .kirikiri import KirikiriAdapter
from .pak import PakAdapter
from .reallive import RealLiveAdapter
from .renpy import RenPyAdapter
from .yuris import YuRisAdapter

__all__ = [
    "BurikoAdapter", "G00Adapter", "KirikiriAdapter", "PakAdapter", "RealLiveAdapter",
    "RenPyAdapter", "YuRisAdapter",
]
