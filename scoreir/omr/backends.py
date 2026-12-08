"""OMR 引擎适配：把每个识别引擎当成子进程，它只负责"图片 → MusicXML"。

不在本进程内加载 torch 或模型权重：一是太重，二是会把 Python 版本绑死
（oemer 依赖旧版 torch）。引擎降级或换人都不会影响下游管线——后面的
校验与入库全部由本项目的确定性代码接管。
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

_XML_SUFFIXES = (".musicxml", ".xml", ".mxl")


class OMRBackend:
    """后端协议。实现 available() 与 transcribe() 即可接入。"""

    name = "base"
    binary = ""

    def available(self) -> bool:
        return bool(self.binary and shutil.which(self.binary))

    def transcribe(self, image: Path, out_dir: Path) -> Path:
        raise NotImplementedError

    def install_hint(self) -> str:
        return ""

    def __repr__(self) -> str:  # pragma: no cover
        return f"<{type(self).__name__} {self.name} available={self.available()}>"


class CommandBackend(OMRBackend):
    """通用子进程后端：给出命令模板与产物查找规则。"""

    command: tuple[str, ...] = ()
    timeout = 600

    def transcribe(self, image: Path, out_dir: Path) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [part.format(image=str(image), out=str(out_dir),
                            stem=image.stem) for part in self.command]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout)
        except FileNotFoundError as exc:
            raise RuntimeError(f"{self.name} 未安装或不在 PATH 中：{exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{self.name} 超时（{self.timeout}s）") from exc
        xml = _find_xml(out_dir, image.stem)
        if xml is None:
            tail = (proc.stderr or proc.stdout or "")[-400:]
            raise RuntimeError(f"{self.name} 未产出 MusicXML。{tail.strip()}")
        return xml


class OemerBackend(CommandBackend):
    name = "oemer"
    binary = "oemer"
    command = ("oemer", "{image}", "-o", "{out}")

    def install_hint(self) -> str:
        return ("pip install oemer（需要 torch，建议独立虚拟环境，Python 3.10/3.11）；"
                "或使用 Docker 镜像。")


class AudiverisBackend(CommandBackend):
    name = "audiveris"
    binary = "audiveris"
    command = ("audiveris", "-batch", "-export", "-output", "{out}", "{image}")

    def install_hint(self) -> str:
        return "安装 Audiveris 5.x（Java 17），把 bin/ 加入 PATH；无需 GPU。"


class FileBackend(OMRBackend):
    """不识别，只接受已经是 MusicXML 的输入。

    对接到 MuseScore / Sibelius / Dorico 导出的文件、IMSLP 的数字谱，
    以及任何云端 OMR 服务的返回结果。
    """

    name = "file"

    def available(self) -> bool:
        return True

    def transcribe(self, image: Path, out_dir: Path) -> Path:
        if image.suffix.lower() not in _XML_SUFFIXES:
            raise RuntimeError(f"{image.name} 不是 MusicXML；file 后端只做格式导入")
        return image

    def install_hint(self) -> str:
        return "无需安装：直接导入 .musicxml / .xml / .mxl。"


def _find_xml(out_dir: Path, stem: str) -> Path | None:
    exact = out_dir / f"{stem}.musicxml"
    if exact.exists():
        return exact
    for pattern in (f"{stem}*.musicxml", f"{stem}*.xml", "*.musicxml", "*.xml"):
        hits = sorted(out_dir.glob(pattern))
        if hits:
            return hits[0]
    for mxl in out_dir.rglob("*.mxl"):
        return _unmxl(mxl)
    for sub in out_dir.rglob(f"{stem}*"):
        if sub.suffix.lower() in _XML_SUFFIXES and sub.is_file():
            return _unmxl(sub) if sub.suffix.lower() == ".mxl" else sub
    return None


def _unmxl(path: Path) -> Path:
    """.mxl 是 zip，取其中真正的 score xml。"""
    target = path.with_suffix(".unpacked.xml")
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith((".xml", ".musicxml"))]
        if not names:
            raise RuntimeError(f"{path.name} 里没有 XML")
        root = next((n for n in names if "container" not in n.lower()), names[0])
        target.write_bytes(zf.read(root))
    return target


_BACKENDS: dict[str, OMRBackend] = {
    b.name: b for b in (OemerBackend(), AudiverisBackend(), FileBackend())
}


def get_backend(name: str) -> OMRBackend:
    try:
        return _BACKENDS[name]
    except KeyError:
        raise KeyError(f"未知 OMR 后端 {name}；可选：{', '.join(_BACKENDS)}") from None


def detect() -> list[OMRBackend]:
    return [b for b in _BACKENDS.values() if b.available()]


def status_lines() -> list[str]:
    out = []
    for b in _BACKENDS.values():
        mark = "可用" if b.available() else "未安装"
        out.append(f"{b.name:10s} {mark}")
        if not b.available() and b.install_hint():
            out.append(f"{'':10s} → {b.install_hint()}")
    return out
