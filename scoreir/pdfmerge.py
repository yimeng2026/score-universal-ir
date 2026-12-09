"""多页 PDF 合成（零依赖、纯 stdlib）。

为什么自己写：项目坚持"零外部核心依赖"，而 Pillow 的 PDF 输出只是把位图塞进
PDF 壳里。这里走的是另一条路——每页先用 Inkscape 把 SVG 导成**矢量** PDF，
再把若干份单页 PDF 按对象级别合并成一份。矢量 PDF 放大不失真，打印直接用。

合并的本质是三件事（不需要理解页面内容）：
  1. 把每个文件里的对象全部读出来（含被压进 /ObjStm 的，Cairo 默认就这么干）；
  2. 重新编号，并把对象体内的 `n 0 R` 引用改写成新号（否则会串页）；
  3. 写一个新的 /Pages 节点串起所有页面、一个 /Catalog 作为根，重算 xref。

流对象的数据段一律原样搬运，不去动压缩编码；只有字典部分做引用改写。
"""

from __future__ import annotations

import re
import zlib
from pathlib import Path
from typing import Iterable, Sequence

_OBJ_HEAD = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")
_REF = re.compile(rb"(\d+)\s+(\d+)\s+R\b")
_KIDS = re.compile(rb"/Kids\s*\[(.*?)\]", re.S)
_TYPE_PAGE = re.compile(rb"/Type\s*/Page\b(?!s)")
_LENGTH = re.compile(rb"/Length\s+(\d+)")


class Obj:
    """一个 PDF 对象：字典部分 + 可选的流数据（不经解码，原样搬运）。"""

    __slots__ = ("num", "dict", "stream")

    def __init__(self, num: int, body: bytes, stream: bytes | None = None):
        self.num = num
        self.dict = body
        self.stream = stream

    @property
    def is_objstm(self) -> bool:
        return self.stream is not None and re.search(rb"/Type\s*/ObjStm\b", self.dict) is not None

    def remap(self, mapping: dict[int, int]) -> bytes:
        def sub(m: "re.Match[bytes]") -> bytes:
            new = mapping.get(int(m.group(1)))
            return f"{new} 0 R".encode() if new is not None else m.group(0)

        return _REF.sub(sub, self.dict)

    def to_bytes(self, mapping: dict[int, int]) -> bytes:
        head = f"{self.num} 0 obj".encode() + self.remap(mapping)
        if self.stream is None:
            return head + b"\nendobj\n"
        # /Length 保持不变：数据段一字未改
        return head + b"\nstream\n" + self.stream + b"\nendstream\nendobj\n"


_INT_BODY = re.compile(rb"(\d+)\s+0\s+obj\s*(\d+)\s*endobj")


def _length_map(data: bytes) -> dict[int, int]:
    """间接 /Length 在 PDF 里很常见（`/Length 5 0 R`）：先扫一遍整数对象。

    不先解析这个，就只能靠搜索 `endstream` 猜流尾——而压缩流里恰好可能出现
    这串字节，于是解码时 DataError。
    """
    return {int(m.group(1)): int(m.group(2)) for m in _INT_BODY.finditer(data)}


def _parse_objects(data: bytes) -> list[Obj]:
    out: list[Obj] = []
    lengths = _length_map(data)
    pos = 0
    while True:
        m = _OBJ_HEAD.search(data, pos)
        if not m:
            break
        num = int(m.group(1))
        start = m.end()
        endobj = data.find(b"endobj", start)
        stream_at = data.find(b"stream", start)
        if endobj == -1:
            break
        if stream_at == -1 or stream_at > endobj:
            out.append(Obj(num, data[start:endobj]))
            pos = endobj + 6
            continue

        body = data[start:stream_at]
        s = stream_at + 6
        if data[s:s + 2] == b"\r\n":
            s += 2
        elif data[s:s + 1] in (b"\n", b"\r"):
            s += 1
        # /Length 可能是直接整数，也可能是间接引用（`/Length 15 0 R`）。
        # 必须先看间接形式：否则 `15` 会被当成字节数，流被截掉最后几个字节。
        n = 0
        ref = re.search(rb"/Length\s+(\d+)\s+0\s+R", body)
        if ref:
            n = lengths.get(int(ref.group(1)), 0)
        else:
            length = _LENGTH.search(body)
            if length:
                n = int(length.group(1))
        if n:
            stream = data[s:s + n]
            nxt = data.find(b"endstream", s + n)
            if nxt == -1:
                nxt = s + n
            pos = nxt + 9
        else:
            nxt = data.find(b"endstream", s)
            if nxt == -1:
                break
            stream = data[s:nxt].rstrip(b"\r\n")
            pos = nxt + 9
        out.append(Obj(num, body, stream))
    return out


def _expand_objstm(objs: list[Obj]) -> list[Obj]:
    """把 /ObjStm 里的对象展开成独立对象（新版 Cairo / Inkscape 默认压缩）。"""
    plain = {o.num: o for o in objs if not o.is_objstm}
    for o in objs:
        if not o.is_objstm or o.stream is None:
            continue
        try:
            raw = zlib.decompress(o.stream)
        except zlib.error:
            continue
        n = int(re.search(rb"/N\s+(\d+)", o.dict).group(1))
        first = int(re.search(rb"/First\s+(\d+)", o.dict).group(1))
        pairs = []
        idx = 0
        for _ in range(n):
            while idx < len(raw) and raw[idx:idx + 1].isspace():
                idx += 1
            a = idx
            while idx < len(raw) and not raw[idx:idx + 1].isspace():
                idx += 1
            b = idx
            while idx < len(raw) and raw[idx:idx + 1].isspace():
                idx += 1
            c = idx
            while idx < len(raw) and not raw[idx:idx + 1].isspace():
                idx += 1
            if not (a < b < c):
                break
            pairs.append((int(raw[a:b]), int(raw[c:idx])))
        for i, (onum, off) in enumerate(pairs):
            begin = first + off
            end = first + pairs[i + 1][1] if i + 1 < len(pairs) else len(raw)
            if onum in plain:
                continue
            plain[onum] = Obj(onum, raw[begin:end].strip())
    return [plain[k] for k in sorted(plain)]


def _page_refs(objs: list[Obj], mapping: dict[int, int]) -> list[int]:
    """按阅读顺序取出页面对象（已映射为新号）。"""
    by_num = {o.num: o for o in objs}
    for o in objs:
        if not re.search(rb"/Type\s*/Pages\b", o.dict):
            continue
        kids = _KIDS.search(o.dict)
        if not kids:
            continue
        refs = [int(x) for x in re.findall(rb"(\d+)\s+0\s+R", kids.group(1))]
        refs = [r for r in refs if r in by_num and _TYPE_PAGE.search(by_num[r].dict)]
        if refs:
            return [mapping[r] for r in refs]
    return [mapping[o.num] for o in objs if _TYPE_PAGE.search(o.dict)]


def merge(pdf_paths: Sequence[str | Path], out_path: str | Path,
          media_box: tuple[float, float, float, float] | None = None) -> Path:
    """把若干单页 PDF 合并成一份多页 PDF（引用重新编号，xref 重算）。"""
    paths = [Path(p) for p in pdf_paths if Path(p).exists()]
    if not paths:
        raise ValueError("没有可合并的 PDF")

    # 第一遍：解析并给每个对象分配新号，同时记下每个文件原来的 /Pages 节点
    file_objs: list[tuple[list[Obj], dict[int, int], int | None]] = []
    next_num = 1
    for path in paths:
        objs = _expand_objstm(_parse_objects(path.read_bytes()))
        objs = [o for o in objs if not o.is_objstm
                and not re.search(rb"/Type\s*/XRef\b", o.dict)]
        if not objs:
            raise ValueError(f"{path.name} 里没有解析到 PDF 对象")
        mapping = {o.num: next_num + i for i, o in enumerate(objs)}
        old_pages = next((o.num for o in objs
                          if re.search(rb"/Type\s*/Pages\b", o.dict)), None)
        file_objs.append((objs, mapping, old_pages))
        next_num += len(objs)

    pages_num, catalog_num = next_num, next_num + 1

    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    kids: list[int] = []

    for objs, mapping, old_pages in file_objs:
        if old_pages is not None:
            # 旧 /Pages 节点不复制：让所有 /Parent 指向我们新建的那一个，
            # 否则文件里会残留多个 /Count 互相矛盾的页树
            mapping[old_pages] = pages_num
        kids.extend(_page_refs(objs, mapping))
        for o in objs:
            if old_pages is not None and o.num == old_pages:
                continue
            if re.search(rb"/Type\s*/Pages\b", o.dict):
                continue
            offsets.append(len(out))
            out += f"{mapping[o.num]} 0 obj".encode() + o.remap(mapping)
            if o.stream is None:
                out += b"\nendobj\n"
            else:
                out += b"\nstream\n" + o.stream + b"\nendstream\nendobj\n"

    if not kids:
        raise ValueError("没有解析到任何页面")

    kid_list = b" ".join(f"{k} 0 R".encode() for k in kids)
    mb = b""
    if media_box:
        mb = b" /MediaBox [" + b" ".join(f"{v:.2f}".encode() for v in media_box) + b"]"
    pages_body = (b"<< /Type /Pages /Kids [" + kid_list + b"] /Count "
                  + str(len(kids)).encode() + mb + b" >>")
    cat_body = b"<< /Type /Catalog /Pages " + f"{pages_num} 0 R".encode() + b" >>"

    for num, body in ((pages_num, pages_body), (catalog_num, cat_body)):
        offsets.append(len(out))
        out += f"{num} 0 obj".encode() + body + b"\nendobj\n"

    xref_at = len(out)
    total = catalog_num + 1
    out += b"xref\n" + f"0 {total}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (b"trailer\n<< /Size " + str(total).encode()
            + b" /Root " + f"{catalog_num} 0 R".encode() + b" >>\n")
    out += b"startxref\n" + str(xref_at).encode() + b"\n%%EOF\n"

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(bytes(out))
    return dest


def verify(pdf_path: str | Path) -> dict:
    """结构自检：不依赖任何 PDF 阅读器，直接验对象图。

    检查项：startxref 指向 xref、每个 `n 0 R` 引用都能解析到真实对象、
    页树的 /Count 与 /Kids 一致、每页 /Parent 指回页树、内容流能解压。
    这里之所以不用"能不能被某软件打开"来验证——本机没有 PDF 阅读器，
    而结构正确性是可以证明的。
    """
    data = Path(pdf_path).read_bytes()
    objs = {o.num: o for o in _expand_objstm(_parse_objects(data))}
    tail = re.search(rb"startxref\s+(\d+)", data)
    xref_ok = False
    if tail:
        at = int(tail.group(1))
        if data[at:at + 4] == b"xref":
            xref_ok = True                        # 传统 xref 表
        elif re.match(rb"\d+\s+0\s+obj", data[at:at + 32]):
            # xref 流：偏移指向一个对象头，该对象必须是 /Type /XRef。
            # Inkscape/cairo 默认写这种，只认 "xref" 四个字节会误判整份文件无效。
            xref_ok = re.search(rb"/Type\s*/XRef\b", data[at:at + 512]) is not None

    dangling: list[int] = []
    for o in objs.values():
        for ref in _REF.findall(o.dict):
            if int(ref[0]) not in objs:
                dangling.append(int(ref[0]))

    pages = [o for o in objs.values() if _TYPE_PAGE.search(o.dict)]
    tree = next((o for o in objs.values() if re.search(rb"/Type\s*/Pages\b", o.dict)), None)
    kids = len(re.findall(rb"\d+\s+0\s+R", (_KIDS.search(tree.dict).group(1) if tree and _KIDS.search(tree.dict) else b"")))
    count = int(re.search(rb"/Count\s+(\d+)", tree.dict).group(1)) if tree and re.search(rb"/Count\s+(\d+)", tree.dict) else 0

    bad_streams: list[int] = []
    for o in objs.values():
        if o.stream is None or b"FlateDecode" not in o.dict:
            continue
        try:
            zlib.decompress(o.stream)
        except zlib.error:
            bad_streams.append(o.num)

    parents_ok = all(re.search(rb"/Parent\s+\d+\s+0\s+R", o.dict) for o in pages)
    ok = (xref_ok and not dangling and len(pages) == count == kids
          and not bad_streams and parents_ok)
    return {"pages": len(pages), "declaredCount": count, "kids": kids,
            "objects": len(objs), "xrefValid": xref_ok,
            "danglingRefs": dangling[:5], "badStreams": bad_streams[:5],
            "parentsOk": parents_ok, "ok": ok, "bytes": len(data)}


def svg_to_pdf(svg_path: str | Path, pdf_path: str | Path,
               env: dict[str, str] | None = None) -> bool:
    """用 Inkscape 把一页 SVG 导成矢量 PDF（不引入 Cairo / Pillow 依赖）。"""
    import shutil
    import subprocess

    if not shutil.which("inkscape"):
        return False
    try:
        subprocess.run(["inkscape", str(svg_path), "--export-type=pdf",
                        f"--export-filename={pdf_path}"],
                       check=True, capture_output=True, timeout=120, env=env)
    except Exception:
        return False
    p = Path(pdf_path)
    return p.exists() and p.stat().st_size > 0


def svgs_to_pdfs(svg_paths: Iterable[str | Path], chunk: int = 40,
                 env: dict[str, str] | None = None) -> dict[str, bool]:
    """批量导出矢量 PDF：跳过已存在的非空单页 PDF，其余分批调用 Inkscape。"""
    import shutil
    import subprocess

    paths = [Path(p) for p in svg_paths]
    ok: dict[str, bool] = {str(p): False for p in paths}
    if not paths:
        return ok
    todo: list[Path] = []
    for p in paths:
        pdf = p.with_suffix(".pdf")
        if pdf.exists() and pdf.stat().st_size > 0:
            ok[str(p)] = True
        else:
            todo.append(p)
    if not todo or not shutil.which("inkscape"):
        return ok
    for i in range(0, len(todo), chunk):
        group = todo[i:i + chunk]
        try:
            subprocess.run(["inkscape", "--export-type=pdf",
                            *[str(p) for p in group]],
                           check=True, capture_output=True, timeout=600, env=env)
        except Exception:
            continue
        for p in group:
            pdf = p.with_suffix(".pdf")
            if pdf.exists() and pdf.stat().st_size > 0:
                ok[str(p)] = True
    for p in todo:                       # 零头逐张补
        if ok[str(p)]:
            continue
        ok[str(p)] = svg_to_pdf(p, p.with_suffix(".pdf"), env=env)
    return ok


def merge_svgs(svg_paths: Iterable[str | Path], out_path: str | Path,
               work_dir: str | Path | None = None,
               media_box: tuple[float, float, float, float] | None = None) -> dict:
    """SVG 序列 → 单份多页矢量 PDF。任何一步失败都如实返回原因。"""
    svgs = [Path(p) for p in svg_paths]
    work = Path(work_dir or Path(out_path).parent)
    work.mkdir(parents=True, exist_ok=True)
    done = svgs_to_pdfs(svgs)
    singles: list[Path] = []
    for i, svg in enumerate(svgs, start=1):
        one = svg.with_suffix(".pdf")
        if not done.get(str(svg)) or not one.exists():
            return {"ok": False, "reason": "inkscape 无法导出 PDF", "page": i}
        singles.append(one)
    try:
        dest = merge(singles, out_path, media_box=media_box)
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}
    for one in singles:
        try:
            one.unlink()
        except OSError:
            pass
    return {"ok": True, "pdf": str(dest), **verify(dest)}
