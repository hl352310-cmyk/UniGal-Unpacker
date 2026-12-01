"""内置引擎适配器。"""

from .kirikiri import KirikiriAdapter
from .pak import PakAdapter
from .reallive import RealLiveAdapter
from .renpy import RenPyAdapter
from .yuris import YuRisAdapter

__all__ = [
    "KirikiriAdapter", "PakAdapter", "RealLiveAdapter",
    "RenPyAdapter", "YuRisAdapter",
]
