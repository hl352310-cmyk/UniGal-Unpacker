"""内置引擎适配器。"""

from .buriko import BurikoAdapter
from .g00 import G00Adapter
from .keypak import KeyPakAdapter
from .kif import KifAdapter
from .kirikiri import KirikiriAdapter
from .lac import LacAdapter
from .ovk import OvkAdapter
from .owp import OwpAdapter
from .pac import PacSignedAdapter
from .pak import PakAdapter
from .reallive import RealLiveAdapter
from .renpy import RenPyAdapter
from .yuris import YuRisAdapter

__all__ = [
    "BurikoAdapter", "G00Adapter", "KeyPakAdapter", "KifAdapter", "LacAdapter", "OvkAdapter", "OwpAdapter", "KirikiriAdapter", "PakAdapter", "PacSignedAdapter", "RealLiveAdapter",
    "RenPyAdapter", "YuRisAdapter",
]
