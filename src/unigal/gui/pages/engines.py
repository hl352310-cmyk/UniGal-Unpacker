"""引擎页：从注册表动态生成能力卡片。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from unigal import default_registry
from unigal.core.engine import Capability


class EnginesPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("engines")
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)

        title = QLabel("已注册引擎")
        title.setObjectName("title")
        layout.addWidget(title)

        hint = QLabel("卡片由注册表动态生成，新增引擎会自动出现在这里")
        hint.setObjectName("hint")
        layout.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        grid = QGridLayout(container)
        grid.setSpacing(12)

        adapters = sorted(default_registry().all(), key=lambda a: a.engine_id)
        cols = 3
        for i, adapter in enumerate(adapters):
            card = self._card(adapter)
            grid.addWidget(card, i // cols, i % cols)

        scroll.setWidget(container)
        layout.addWidget(scroll)

    def _card(self, adapter) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)

        name = QLabel(adapter.display_name)
        name.setObjectName("subtitle")
        lay.addWidget(name)

        ext = " ".join(adapter.extensions)
        lay.addWidget(QLabel(f"扩展名: {ext}"))

        caps = []
        if adapter.supports(Capability.ENCRYPTION):
            caps.append("加密")
        if adapter.supports(Capability.SELECTIVE_EXTRACTION):
            caps.append("可选提取")
        if adapter.supports(Capability.LAYER_COMPOSITING):
            caps.append("图层合成")
        lay.addWidget(QLabel("能力: " + ("、".join(caps) if caps else "基础解包")))
        lay.addWidget(QLabel(f"ID: {adapter.engine_id}"))
        return card
