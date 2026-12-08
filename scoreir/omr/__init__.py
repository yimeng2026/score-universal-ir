"""子系统 A 的入口层：任意乐谱入口。

两条路：
  * `musicxml` —— 标准格式导入（OMR 的公共出口、制谱软件导出、IMSLP 数字谱）
  * `backends` —— 图片识别引擎适配（oemer / Audiveris，子进程，不绑依赖）
  * `ingest`   —— 批量导入 + 三重门禁（可编译 / 可往返 / 乐理成立）后入库
"""

from . import backends, ingest, musicxml

__all__ = ["backends", "ingest", "musicxml"]
