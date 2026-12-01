"""内置引擎适配器。"""

from .kirikiri import KirikiriAdapter
from .renpy import RenPyAdapter
from .yuris import YuRisAdapter

__all__ = ["KirikiriAdapter", "RenPyAdapter", "YuRisAdapter"]
