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
- 部分商业作品的索引解密 hash 需要运行时从游戏获取，
  纯静态解密可能不完整。框架已预留接口，后续可接入运行时 dump。
"""

from __future__ import annotations

import zlib
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

from unigal.core.engine import EngineAdapter
from unigal.core.models import ArchiveEntry, Capability, ResourceItem, UnpackResult
from unigal.core.paths import sanitize_segment, unique_path
from unigal.core.reader import open_archive
from unigal.core.sink import OutputSink

from . import classify as _classify
from . import cxdec as _cxdec
from . import hxv4 as _hxv4
from . import pimg as _pimg
from . import psb as _psb
from . import xp3 as _xp3

#: 落盘线程数。实测 44113 个 ~29KB 文件：串行 43-45s、4 线程 17-18s、
#: 8 线程 19s；超过 4 只会加剧磁盘/元数据争用。
_WRITE_WORKERS = 4

#: 常见图片格式 magic -> 正确扩展名
_IMAGE_SIGS = (
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
    (b"BM", ".bmp"),
)


class _PendingWrite(NamedTuple):
    """一个已入队的条目结果。

    入队顺序即 entry 顺序；出队（回收）也严格按此顺序，因此
    ``result.items``、warnings 和 progress 回调与原串行实现完全一致。
    ``kind`` 为 ``skip`` / ``error`` 时只是占位，不产生写盘任务。
    """

    idx: int
    kind: str
    size: int = 0
    future: Future | None = None
    entry: Any = None
    rel_name: str = ""
    out_path: Path | None = None
    final_name: str = ""
    content: bytes = b""
    ext: str = ""
    real_ext: str | None = None
    error: BaseException | None = None


def sniff_image_ext(data: bytes) -> str | None:
    """按文件头判断真实图片格式，返回扩展名；不是常见图片则返回 None。

    真实游戏里扩展名经常说谎：某些样本的 ``.tlg`` 全是 WebP。
    按内容纠正扩展名，用户才拿得到能直接打开的文件。
    """
    for magic, ext in _IMAGE_SIGS:
        if data.startswith(magic):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return ".tif"
    return None


class KirikiriAdapter(EngineAdapter):
    """Kirikiri / KrKrZ 引擎适配器。"""

    engine_id = "kirikiri"
    display_name = "Kirikiri"
    #: .xp3 是封包；.pimg 是 PSB 图片容器（解包时自动转 PNG）
    extensions = (".xp3", ".pimg")
    capabilities = frozenset(
        {
            Capability.ENCRYPTION,
            Capability.SELECTIVE_EXTRACTION,
            Capability.LAYER_COMPOSITING,
        }
    )

    def can_handle(self, path: Path) -> bool:
        """按文件头 magic 判断：XP3 封包或 PSB 图片容器。"""
        suffix = path.suffix.lower()
        try:
            with open(path, "rb") as f:
                if suffix == ".xp3":
                    return f.read(len(_xp3.MAGIC)) == _xp3.MAGIC
                if suffix == ".pimg":
                    head = f.read(4)
                    # PSB 本体，或套了 M2 压缩壳（mdf / PSZ）
                    return head == _psb.MAGIC or _psb.is_shell(head)
        except OSError:
            return False
        return False

    def _resolve_cxdec(self, key) -> _cxdec.Cxdec | None:
        """从 key 参数解析出 Cxdec 实例。

        key 可为：
        - Cxdec 实例
        - 1024 个 u32 的密钥块列表（list[int]）
        - 密钥块 + hash 函数的二元组 (ecb_list, hash_func)
        - HXV4 的 DripProgram 实例（此时返回 None，由 HXV4 路径处理）
        - drip_program.json 的路径（str/Path）
        """
        if key is None:
            return None
        from . import hxv4_crypto as _hc
        if isinstance(key, _hc.DripProgram):
            return None
        if isinstance(key, (str, Path)) and str(key).lower().endswith(".json"):
            return None  # 交给 HXV4 路径
        if isinstance(key, (str, Path)) and str(key).lower().endswith(".tjs"):
            return None  # 交给 SenrenCxCrypt 路径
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

    def _resolve_drip_program(self, key):
        """从 key 参数解析出 DripProgram（HXV4）。"""
        from . import hxv4_crypto as _hc
        if key is None:
            return None
        if isinstance(key, _hc.DripProgram):
            return key
        if isinstance(key, (str, Path)):
            p = Path(key)
            if p.is_file() and p.suffix.lower() == ".json":
                return _hc.DripProgram.load(p)
        return None

    def _resolve_cxdec_tjs(self, key):
        """从 key 参数解析出 SenrenCxCrypt 的 TJS 解密器。"""
        from . import cxdec_tjs as _cj
        if isinstance(key, _cj.CxdecTjs):
            return key
        if isinstance(key, (str, Path)):
            p = Path(key)
            if p.is_file() and p.suffix.lower() == ".tjs":
                from unigal.core.keys import load_tjs_key_file
                ecb = load_tjs_key_file(p)
                return _cj.CxdecTjs(ecb)
        return None

    def _load_entries(self, data, key, result: UnpackResult):
        """解析 XP3 索引，返回 ``(cxdec, program, entries, start, tjs)``。"""
        cx = self._resolve_cxdec(key)
        program = self._resolve_drip_program(key)
        tjs = self._resolve_cxdec_tjs(key)

        try:
            entries, data_start = _xp3.parse_xp3(data)
        except ValueError as e:
            if cx is None:
                result.warnings.append(
                    f"{e}（加密 XP3 需提供密钥块，请通过 key 参数传入）"
                )
                return cx, program, [], 0, tjs
            entries, data_start = self._parse_encrypted(data, cx, result)
            if not entries:
                result.warnings.append(f"{e}（Cxdec 解密索引失败）")
                return cx, program, [], 0, tjs

        # HXV4 与 Cxdec 是两套机制：检测到 Hxv4 chunk 时明确提示，
        # 避免误用 xp3filter.tjs 密钥块（那对 HXV4 无效）。
        if _hxv4.detect_hxv4(data):
            if program is None:
                result.warnings.append(
                    "HXV4 加密 XP3：已跳过全部条目（内容未解密）。请通过"
                    " key 参数或 GUI「高级选项 → 密钥块」加载该游戏的 "
                    "drip_program.json；Cxdec 密钥块 / xp3filter.tjs 无效，"
                    "生成方法见 docs/HXV4.md。"
                )
            else:
                desc = _hxv4.find_hxv4_descriptor(data)
                if desc is None:
                    result.warnings.append("HXV4 描述符缺失，跳过内容解密")
                    program = None

        return cx, program, entries, data_start, tjs

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        """列出内容：``.xp3`` 列归档条目，``.pimg`` 列图像块。"""
        if archive_path.suffix.lower() == ".pimg":
            return self._list_pimg_entries(archive_path)

        probe = UnpackResult(archive_path=archive_path, engine_name=self.display_name)
        with open_archive(archive_path) as data:
            _cx, _prog, entries, _start, _tjs = self._load_entries(data, key, probe)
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

    def _list_pimg_entries(self, archive_path: Path) -> list[ArchiveEntry]:
        """把 pimg 的资源块当作条目列出（名称为解码后将产生的 PNG 名）。"""
        with open_archive(archive_path) as data:
            try:
                index = _psb.parse_psb(data)
            except _psb.PsbFormatError as e:
                raise ValueError(str(e)) from e

        stem = archive_path.stem
        multi = len(index.chunks) > 1
        out: list[ArchiveEntry] = []
        for chunk in index.chunks:
            label = chunk.name or str(chunk.index)
            name = f"{stem}_{label}.png" if multi else f"{stem}.png"
            out.append(
                ArchiveEntry(
                    name=name,
                    size=chunk.length,
                    uncompressed_size=chunk.length,
                    compressed=True,
                    metadata={
                        "container": "psb",
                        "chunk": chunk.index,
                        "chunk_name": chunk.name,
                        "offset": chunk.offset,
                    },
                )
            )
        return out

    def unpack(
        self,
        archive_path: Path,
        output_dir: Path,
        *,
        classify: bool = True,
        progress=None,
        key=None,
        filters=None,
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> UnpackResult:
        result = UnpackResult(archive_path=archive_path, engine_name=self.display_name)
        result.output_dir = output_dir

        # .pimg 不是归档，而是 PSB 图片容器：直接解成 PNG
        if archive_path.suffix.lower() == ".pimg":
            return self._unpack_pimg(
                archive_path, output_dir, result, classify, progress, filters,
                debug_layers=debug_layers, debug_boxes=debug_boxes,
            )

        # mmap 映射而非整包读入内存：GB 级封包也不会撑爆内存
        with open_archive(archive_path) as data:
            cx, program, entries, _data_start, tjs = self._load_entries(data, key, result)
            if not entries:
                return result
            # HXV4 但没有 drip_program：条目内容必然是密文，写出来只会是
            # 48k 个乱码垃圾文件（1.7.0 的真实用户反馈），一律 skip 并保留
            # _load_entries 里的引导 warning。
            hxv4_required = program is None and _hxv4.detect_hxv4(data)
            self._extract_all(
                data, cx, entries, output_dir, result, classify, progress, filters,
                hxv4_program=program,
                cxdec_tjs=tjs,
                hxv4_required=hxv4_required,
            )
        return result

    def _unpack_pimg(
        self,
        archive_path: Path,
        output_dir: Path,
        result: UnpackResult,
        classify: bool,
        progress,
        filters,
        *,
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> UnpackResult:
        """把单个 ``.pimg`` 解成 PNG。

        多块容器（分层 CG）会输出 ``<stem>_<块名>.png``，
        单块则直接 ``<stem>.png``。
        """
        layout = None
        with open_archive(archive_path) as data:
            try:
                images, layout = _pimg.decode_pimg_all(data)
            except _psb.PsbFormatError as e:
                result.warnings.append(f"PSB 解析失败: {e}")
                return result

        if not images:
            result.warnings.append("pimg 内没有资源块")
            return result

        total = len(images)
        multi = total > 1
        stem = archive_path.stem
        sink = OutputSink(
            output_dir,
            result,
            classify=classify,
            filters=filters,
            progress=progress,
            total=total,
            classifier=_classify.classify,
            progress_base=1,          # progress(i+1, total)
            progress_on_skip=True,    # 被过滤块也推进进度
            progress_on_error=True,   # 块解码失败也推进进度
        )

        for i, im in enumerate(images):
            label = im.name or str(im.index)
            ext = _pimg.kind_to_ext(im.kind)
            out_name = f"{stem}_{label}{ext}" if multi else f"{stem}{ext}"

            if not sink.keep(out_name):
                sink.skip(i)
                continue

            if not im.ok:
                sink.fail(i, f"块 {label} 解码失败: {im.error}")
                continue
            assert im.png is not None  # im.ok 为真时必有解码结果

            out_path = sink.allocate(out_name)
            sink.write_bytes(out_path, im.png)
            sink.make_item(
                out_name,
                out_path,
                size=im.payload_size,
                uncompressed_size=len(im.png),
                compressed=im.kind.startswith("tlg"),
                metadata={
                    "container": "psb",
                    "chunk": im.index,
                    "chunk_name": im.name,
                    "format": im.kind,
                    "width": im.width,
                    "height": im.height,
                },
            )
            sink.tick(i)

        # 若值树里带分层信息，额外合成完整图（复用上面解好的图层）
        self._write_composites(
            archive_path, output_dir, result, classify,
            layout=layout, debug_layers=debug_layers, debug_boxes=debug_boxes,
        )

        return result

    def _write_composites(
        self,
        archive_path: Path,
        output_dir: Path,
        result: UnpackResult,
        classify: bool,
        *,
        layout=None,
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> None:
        """按分层信息把散图拼成完整 CG，输出 ``<名>_composed[_<组>].png``。"""
        if layout is None:
            return

        try:
            rendered = _pimg.render_sets(layout)
        except (ValueError, IndexError, MemoryError) as e:
            result.warnings.append(f"图层合成失败: {e}")
            return

        # 组名来自 PSB 值树的块名，可能带 "/" 或 ".."（实测有 "@cursor/lay"），
        # archive_path.stem 同样来自不可信文件名。与 _try_decode_pimg 一样必须先
        # 清洗，否则拼出的路径会逃逸 output_dir 或在 Windows 上写盘失败。
        stem = sanitize_segment(archive_path.stem) or "archive"
        # 合成图由值树派生：即使所有归档条目都被过滤掉也可能写盘，故先确保目录存在
        output_dir.mkdir(parents=True, exist_ok=True)

        if debug_layers:
            result.layers_debug = _pimg.describe_layers(layout)
            import json as _json

            (output_dir / f"{stem}_layers.json").write_text(
                _json.dumps(result.layers_debug, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        single = len(rendered) == 1
        for set_name, png in rendered.items():
            label = sanitize_segment(
                str(set_name).replace("/", "_").replace("\\", "_")
            ) or "set"
            suffix = "" if single else f"_{label}"
            name = f"{stem}_composed{suffix}.png"
            out_path = unique_path(output_dir / name)
            name = out_path.name
            out_path.write_bytes(png)

            if debug_boxes:
                items = layout.sets()[set_name]
                debug_path = unique_path(output_dir / f"{stem}_debug{suffix}.png")
                debug_path.write_bytes(
                    _pimg.composite_png(layout, items, boxes=True)
                )

            item = ResourceItem(
                original_name=name,
                path=out_path,
                size=len(png),
                uncompressed_size=len(png),
                metadata={
                    "container": "psb",
                    "composed": True,
                    "layers": len(layout.layers),
                    "canvas": [layout.width, layout.height],
                },
            )
            if classify:
                item.kind = _classify.classify(name)
            result.items.append(item)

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
        *,
        hxv4_program=None,
        cxdec_tjs=None,
        hxv4_required=False,
    ) -> None:
        """把索引条目逐个落盘（在 mmap 上下文内调用）。

        解密、路径分配、结果填充与进度回调仍全部在主线程按 entry 顺序完成；
        只有耗时的 ``write_bytes`` 交给小线程池重叠执行。实测 1.3G / 44113
        个小文件里写盘占整包解包约 90% 墙钟时间，是真正的瓶颈。
        """
        from . import hxv4_crypto as _hc
        from . import senren_names as _sn

        total = len(entries)
        # 并发只用于写盘（worker 线程里只跑 sink.write_bytes）；
        # allocate / make_item / tick / fail / skip 全在主线程按 entry 顺序调用，
        # 因此 items / warnings / 进度回调顺序与原串行实现一致。
        sink = OutputSink(
            output_dir,
            result,
            classify=classify,
            filters=filters,
            progress=progress,
            total=total,
            classifier=_classify.classify,
            progress_base=1,          # progress(i+1, total)
            progress_on_skip=True,    # 被过滤条目也推进进度
            progress_on_error=True,   # 提取失败也推进进度
        )

        # SenrenCxCrypt：从 sen: chunk 恢复 hash -> 原始文件名
        senren_names: dict[int, str] = {}
        if cxdec_tjs is not None:
            desc = _sn.find_names_descriptor(data)
            if desc is not None:
                try:
                    senren_names = _sn.recover_names(data, desc)
                except Exception as exc:
                    result.warnings.append(f"Senren 文件名表恢复失败: {exc}")

        # HXV4：从 drip_program.json 为每个条目派生 filter state
        filter_states: dict = {}
        if hxv4_program is not None:
            desc = _hxv4.find_hxv4_descriptor(data)
            if desc is not None:
                try:
                    filter_states = _hc.build_filter_states(
                        bytes(data), entries,
                        descriptor_offset=desc[0], descriptor_size=desc[1],
                        descriptor_flags=desc[2], program=hxv4_program,
                    )
                except Exception as exc:
                    result.warnings.append(f"HXV4 filter state 派生失败: {exc}")

        # 在飞任务同时受「数量」和「字节数」限制，避免把整包 content 堆进内存。
        write_workers = _WRITE_WORKERS
        max_pending = write_workers * 4
        max_pending_bytes = 128 * 1024 * 1024
        pending: deque[_PendingWrite] = deque()
        pending_bytes = 0

        def settle_one() -> int:
            """按提交顺序回收一个条目；返回它占用的 content 字节数。"""
            nonlocal pending_bytes
            rec = pending.popleft()
            if rec.kind == "skip":
                sink.skip(rec.idx)
                return rec.size
            if rec.kind == "error":
                sink.fail(
                    rec.idx,
                    f"提取失败 {rec.entry.name}: "
                    f"{type(rec.error).__name__}: {rec.error}",
                )
                return rec.size

            # 与原串行实现一致：写盘失败直接向上抛出、中断整包。
            # 磁盘满时不能静默产出不完整包还报「成功」。
            assert rec.future is not None
            rec.future.result()

            out_path = rec.out_path
            assert out_path is not None
            final_path = out_path   # 可能被 pimg 解码改为指向首个 PNG
            ext = rec.ext
            metadata = {
                "segments": len(rec.entry.segments),
                "extension": ext,
            }
            if rec.final_name != rec.rel_name:
                metadata["declared_ext"] = ext
                metadata["corrected_ext"] = rec.real_ext
                ext = (rec.real_ext or "").lstrip(".")

            # 若为 TLG 图像，尝试解码为 PNG（便于直接查看）
            if ext == "tlg":
                decoded_png = self._try_decode_tlg(rec.content, out_path, result)
                if decoded_png is not None:
                    metadata["decoded_png"] = str(decoded_png)
            elif ext == "pimg":
                # PSB 容器：拆块解码，多块时输出 <名>_<块名>.png
                decoded = self._try_decode_pimg(rec.content, out_path, result)
                if decoded:
                    metadata["decoded_png"] = [str(p) for p in decoded]
                    if not out_path.exists():
                        # 原始 pimg 已删除：item 指向首个 PNG，语义才正确
                        final_path = decoded[0]
                        metadata["pimg_chunks"] = len(decoded)

            sink.make_item(
                rec.rel_name,
                final_path,
                size=rec.entry.comp_size,
                uncompressed_size=rec.entry.orig_size,
                compressed=any(s.compressed for s in rec.entry.segments),
                metadata=metadata,
            )
            sink.tick(rec.idx)
            return rec.size

        with ThreadPoolExecutor(
            max_workers=write_workers, thread_name_prefix="unigal-write"
        ) as pool:
            for i, entry in enumerate(entries):
                # HXV4 无密钥：条目内容必然是密文，跳过而不写垃圾文件
                if hxv4_required:
                    pending.append(_PendingWrite(i, "skip"))
                    if len(pending) >= max_pending:
                        pending_bytes -= settle_one()
                    continue

                rel_name = entry.name.replace("\\", "/")
                # SenrenCxCrypt：条目的 adler32 就是文件名表的 hash key
                if senren_names and entry.adler32 in senren_names:
                    rel_name = senren_names[entry.adler32].replace("\\", "/")
                if not rel_name:
                    rel_name = f"unnamed_{i}"

                if not sink.keep(rel_name):
                    pending.append(_PendingWrite(i, "skip"))
                    if len(pending) >= max_pending:
                        pending_bytes -= settle_one()
                    continue

                try:
                    # HXV4 filter 只作用于受保护条目（info.flags bit31）；
                    # flags=0 的条目是版权警告诱饵（明文），套 filter 会把
                    # 警告文本搅成乱码。
                    if i in filter_states and entry.flags & 0x80000000:
                        # HXV4：必须按 segment 在逻辑 offset 上应用 filter
                        chunks: list[tuple[int, bytes]] = []
                        logical = 0
                        for seg in entry.segments:
                            raw = bytes(data[seg.offset:seg.offset + seg.comp_size])
                            if seg.compressed:
                                raw = zlib.decompress(raw)
                            chunks.append((logical, raw))
                            logical += len(raw)
                        # 原始字节若已匹配 adler32（如 warning 文本），无需解密
                        raw_all = b"".join(c for _, c in chunks)
                        if entry.adler32 and zlib.adler32(raw_all) & 0xFFFFFFFF == entry.adler32:
                            content = raw_all
                        else:
                            parts: list[bytes] = []
                            for off, chunk in chunks:
                                buf = bytearray(chunk)
                                filter_states[i].apply(buf, off)
                                parts.append(bytes(buf))
                            content = b"".join(parts)
                    elif cxdec_tjs is not None:
                        # SenrenCxCrypt：按段在逻辑 offset 上应用 TJS filter
                        raw = _xp3.extract_entry(data, entry)
                        if entry.adler32 and zlib.adler32(raw) & 0xFFFFFFFF == entry.adler32:
                            content = raw  # 明文（如 warning 文本）
                        else:
                            tjs_parts: list[bytes] = []
                            logical = 0
                            for seg in entry.segments:
                                buf = bytes(data[seg.offset:seg.offset + seg.comp_size])
                                if seg.compressed:
                                    buf = zlib.decompress(buf)
                                tjs_parts.append(
                                    cxdec_tjs.decrypt(entry.adler32, logical, buf)
                                )
                                logical += len(buf)
                            content = b"".join(tjs_parts)
                    else:
                        content = _xp3.extract_entry(data, entry)
                    # 若文件内容也加密，用 cxdec 解密
                    if cx is not None and self._is_encrypted_content(content, entry):
                        from .murmurhash import file_name_hash
                        h = file_name_hash(entry.name)
                        content = cx.decode(h, 0, content)
                except Exception as e:        # 单条目失败不影响整包
                    pending.append(_PendingWrite(i, "error", entry=entry, error=e))
                    if len(pending) >= max_pending:
                        pending_bytes -= settle_one()
                    continue

                # 按内容纠正扩展名（例：某些样本的 .tlg 其实是 WebP）；
                # 只写纠正后的那一份，避免同内容存两遍
                ext = rel_name.rsplit(".", 1)[-1].lower() if "." in rel_name else ""
                real_ext = sniff_image_ext(content)
                final_name = rel_name
                if real_ext is not None and real_ext.lstrip(".") != ext:
                    final_name = (
                        rel_name.rsplit(".", 1)[0] + real_ext
                        if "." in rel_name
                        else rel_name + real_ext
                    )

                # 落盘路径经过安全清洗，保证不会逃逸出 output_dir
                out_path = sink.allocate(final_name)
                nbytes = len(content)
                pending.append(_PendingWrite(
                    i, "write", size=nbytes,
                    future=pool.submit(sink.write_bytes, out_path, content),
                    entry=entry, rel_name=rel_name, out_path=out_path,
                    final_name=final_name, content=content,
                    ext=ext, real_ext=real_ext,
                ))
                pending_bytes += nbytes
                if len(pending) >= max_pending or pending_bytes >= max_pending_bytes:
                    pending_bytes -= settle_one()

            while pending:
                pending_bytes -= settle_one()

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

    @staticmethod
    def _try_decode_pimg(content: bytes, pimg_path, result) -> list[Path]:
        """把 PSB 容器拆块解码成 PNG，返回写出的路径列表（不抛异常）。

        全部块解码成功时删除原始 ``.pimg``：它是用户打不开的私有格式，
        内容已完整转到 PNG；有块失败时保留原文件，避免丢失数据。
        """
        try:
            images = _pimg.decode_pimg(content)
        except (_psb.PsbFormatError, ValueError) as e:
            result.warnings.append(f"PSB 解析失败 {pimg_path.name}: {e}")
            return []

        multi = len(images) > 1
        written: list[Path] = []
        failed = False
        # 注意不能用 pimg_path.stem：归档内路径可能带子目录（如 backlog_@cursor/lay.png），
        # stem 会包含 "/"，拼出来的名字再交给 with_name 会抛 ValueError。
        base = pimg_path.name.rsplit(".", 1)[0]
        for im in images:
            if not im.ok:
                failed = True
                result.warnings.append(
                    f"pimg 块 {im.name or im.index} 解码失败 {pimg_path.name}: {im.error}"
                )
                continue
            ext = _pimg.kind_to_ext(im.kind)
            # 块名可能带斜杠（实测有 "@cursor/lay"），必须替换分隔符再清洗
            raw_label = str(im.name or im.index).replace("/", "_").replace("\\", "_")
            label = sanitize_segment(raw_label) or str(im.index)
            name = f"{base}_{label}{ext}" if multi else f"{base}{ext}"
            out = pimg_path.with_name(name)
            out.write_bytes(im.png)
            written.append(out)
        # 全部块成功才删原始 pimg；有失败则保留供用户手动处理
        if written and not failed:
            try:
                pimg_path.unlink()
            except OSError:
                pass
        return written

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
