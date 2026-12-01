"""Kirikiri / KrKrZ 引擎适配器。

实现 ``EngineAdapter`` 接口，支持解包 .xp3 封包：
- 未加密 XP3（标准格式）
- Cxdec 加密 XP3（Steam 版，需提供密钥块）

Cxdec 加密说明：
- Steam 版 KrKrZ 用 Cxdec 加密索引与文件内容。
- 解密需要「密钥块」（1024 个 u32，从游戏的 xp3filter.tjs 提取）
  以及正确的文件名 hash 策略。
- 通过 ``key`` 参数传入 ``Cxdec`` 实例（或密钥块列表）。

注意：
- 部分游戏（如千恋万花）的索引解密 hash 需要运行时从游戏获取，
  纯静态解密可能不完整。框架已预留接口，后续可接入运行时 dump。
"""

from __future__ import annotations

import zlib
from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import ArchiveEntry, Capability, ResourceItem, UnpackResult
from unigal.core.paths import PathAllocator
from unigal.core.reader import open_archive

from . import classify as _classify
from . import cxdec as _cxdec
from . import xp3 as _xp3


class KirikiriAdapter(EngineAdapter):
    """Kirikiri / KrKrZ 引擎适配器。"""

    engine_id = "kirikiri"
    display_name = "Kirikiri"
    extensions = (".xp3",)
    capabilities = frozenset(
        {Capability.ENCRYPTION, Capability.SELECTIVE_EXTRACTION}
    )

    def can_handle(self, path: Path) -> bool:
        """通过文件头 magic 判断是否为 XP3 封包。"""
        if path.suffix.lower() != ".xp3":
            return False
        try:
            with open(path, "rb") as f:
                return f.read(len(_xp3.MAGIC)) == _xp3.MAGIC
        except OSError:
            return False

    def _resolve_cxdec(self, key) -> _cxdec.Cxdec | None:
        """从 key 参数解析出 Cxdec 实例。

        key 可为：
        - Cxdec 实例
        - 1024 个 u32 的密钥块列表（list[int]）
        - 密钥块 + hash 函数的二元组 (ecb_list, hash_func)
        """
        if key is None:
            return None
        if isinstance(key, _cxdec.Cxdec):
            return key
        if isinstance(key, (list, tuple)):
            # 可能是 (ecb, hash_func) 或纯 ecb
            if len(key) == 2 and callable(key[1]):
                ecb = key[0]
            else:
                ecb = key
            return _cxdec.Cxdec(list(ecb))
        raise TypeError(f"无法识别的 key 类型: {type(key)}")

    def _load_entries(self, data, key, result: UnpackResult):
        """解析 XP3 索引，返回 ``(cxdec, entries, data_start)``。

        先按未加密格式解析；失败再尝试 Cxdec 解密。
        解析失败时返回空 ``entries``，原因记入 ``result.warnings``。

        ``data`` 由调用方通过 :func:`~unigal.core.reader.open_archive`
        提供（mmap），本方法不负责文件生命周期。
        """
        cx = self._resolve_cxdec(key)

        try:
            entries, data_start = _xp3.parse_xp3(data)
        except ValueError as e:
            if cx is None:
                result.warnings.append(
                    f"{e}（加密 XP3 需提供密钥块，请通过 key 参数传入）"
                )
                return cx, [], 0
            entries, data_start = self._parse_encrypted(data, cx, result)
            if not entries:
                result.warnings.append(f"{e}（Cxdec 解密索引失败）")
                return cx, [], 0

        return cx, entries, data_start

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        """只解析 XP3 索引，列出文件，不解包。"""
        probe = UnpackResult(archive_path=archive_path, engine_name=self.display_name)
        with open_archive(archive_path) as data:
            _cx, entries, _start = self._load_entries(data, key, probe)
        if not entries:
            raise ValueError("；".join(probe.warnings) or "索引解析失败")

        return [
            ArchiveEntry(
                name=e.name.replace("\\", "/"),
                size=e.comp_size,
                uncompressed_size=e.orig_size,
                compressed=any(s.compressed for s in e.segments),
                metadata={"segments": len(e.segments), "adler32": e.adler32},
            )
            for e in entries
        ]

    def unpack(
        self,
        archive_path: Path,
        output_dir: Path,
        *,
        classify: bool = True,
        progress=None,
        key=None,
        filters=None,
    ) -> UnpackResult:
        result = UnpackResult(archive_path=archive_path, engine_name=self.display_name)

        # mmap 映射而非整包读入内存：GB 级封包也不会撑爆内存
        with open_archive(archive_path) as data:
            cx, entries, _data_start = self._load_entries(data, key, result)
            if not entries:
                return result
            self._extract_all(
                data, cx, entries, output_dir, result, classify, progress, filters
            )
        return result

    def _extract_all(
        self,
        data,
        cx,
        entries,
        output_dir: Path,
        result: UnpackResult,
        classify: bool,
        progress,
        filters,
    ) -> None:
        """把索引条目逐个落盘（在 mmap 上下文内调用）。"""
        total = len(entries)
        alloc = PathAllocator(output_dir)
        for i, entry in enumerate(entries):
            rel_name = entry.name.replace("\\", "/")
            if not rel_name:
                rel_name = f"unnamed_{i}"

            if filters is not None and not filters.keep(rel_name):
                result.skipped += 1
                if progress:
                    progress(i + 1, total)
                continue

            try:
                content = _xp3.extract_entry(data, entry)
                # 若文件内容也加密，用 cxdec 解密
                if cx is not None and self._is_encrypted_content(content, entry):
                    from .murmurhash import file_name_hash
                    h = file_name_hash(entry.name)
                    content = cx.decode(h, 0, content)
            except (zlib.error, IndexError, ValueError) as e:
                result.warnings.append(f"提取失败 {entry.name}: {e}")
                continue

            # 落盘路径经过安全清洗，保证不会逃逸出 output_dir
            out_path = alloc.allocate(rel_name)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(content)

            ext = rel_name.rsplit(".", 1)[-1].lower() if "." in rel_name else ""

            metadata = {
                "segments": len(entry.segments),
                "extension": ext,
            }

            # 若为 TLG 图像，尝试解码为 PNG（便于直接查看）
            if ext == "tlg":
                decoded_png = self._try_decode_tlg(content, out_path, result)
                if decoded_png is not None:
                    metadata["decoded_png"] = str(decoded_png)

            item = ResourceItem(
                original_name=rel_name,
                path=out_path,
                size=entry.comp_size,
                uncompressed_size=entry.orig_size,
                compressed=any(s.compressed for s in entry.segments),
                metadata=metadata,
            )
            if classify:
                item.kind = _classify.classify(rel_name)

            result.items.append(item)

            if progress:
                progress(i + 1, total)

    @staticmethod
    def _try_decode_tlg(content: bytes, tlg_path, result) -> Path | None:
        """尝试将 TLG 内容解码为 PNG，失败返回 None（不抛异常）。"""
        try:
            from .tlg import decode_tlg, to_png_bytes

            img = decode_tlg(content)
            png_path = tlg_path.with_suffix(".png")
            png_path.write_bytes(to_png_bytes(img))
            return png_path
        except Exception as e:
            result.warnings.append(f"TLG 解码失败 {tlg_path.name}: {e}")
            return None

    def _parse_encrypted(self, data, cx, result) -> tuple[list, int]:
        """尝试用 Cxdec 解密索引。

        标准 Steam cxdec：解密压缩索引的前 0x100 字节后 zlib 解压。
        索引的 hash 使用归档文件名（不含路径）。
        """
        from .murmurhash import file_name_hash

        # 从文件头读取 index_size（可能部分加密，取前若干字节推断）
        # 标准未加密：index_size 在 offset 8，8 字节小端
        # 尝试用归档名 hash 解密索引
        archive_name = Path(result.archive_path).name if result.archive_path else ""
        h = file_name_hash(archive_name)

        # 读取 index_size（先按明文读，失败则回退）
        try:
            import struct
            index_size = struct.unpack("<Q", data[8:16])[0]
        except (struct.error, IndexError):
            result.warnings.append("无法读取 index_size")
            return [], 0

        index_comp = data[16:16 + index_size]

        # 解密前 0x100 字节
        head = cx.decode(h, 0, index_comp[:0x100])
        full = head + index_comp[0x100:]

        try:
            import zlib as _zlib
            index_data = _zlib.decompress(full)
        except _zlib.error as e:
            result.warnings.append(f"Cxdec 解密索引后解压失败: {e}")
            return [], 0

        # 解析索引
        entries = _xp3._parse_index(index_data)
        return entries, 16 + index_size

    @staticmethod
    def _is_encrypted_content(content: bytes, entry) -> bool:
        """判断文件内容是否被加密（启发式）。"""
        # 如果标记为压缩但 zlib 解压失败，说明可能加密
        if not entry.segments:
            return False
        # 检查第一个 segment 是否压缩但内容不像 zlib
        seg = entry.segments[0]
        if seg.compressed:
            # zlib 头: 0x78 开头
            return not (content[:1] == b"\x78" and len(content) > 2)
        return False
