"""平台各模块共用的 Excel 生成与输入边界。"""
import csv
import io
import re
import unicodedata
import zipfile
from datetime import date, datetime
from decimal import Decimal
from math import ceil

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.datavalidation import DataValidation

MAX_BYTES, MAX_ROWS, MAX_COLUMNS = 5 * 1024 * 1024, 10000, 48
ILLEGAL = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
HEADER = Font(name="微软雅黑", size=10, color="10483D", bold=True)
TEXT = Font(name="微软雅黑", size=10, color="1E3735")
ALIGN = Alignment(horizontal="center", vertical="center")
WORD = Alignment(horizontal="left", vertical="center", wrap_text=True)
DIGIT = Alignment(horizontal="right", vertical="center")
BG = PatternFill("solid", fgColor="DAF2EA")
STRIPE = PatternFill("solid", fgColor="F5FAF8")
BORDER = Border(bottom=Side(style="thin", color="91BEAF"))
MONEY = {"成本价", "销售价", "单价", "商品价格", "促销价格", "商品金额", "成交单价", "订单金额",
         "实付金额", "退款金额", "销售额", "价格", "成交金额", "金额"}


def width(text):
    return sum(2 if unicodedata.east_asian_width(c) in "FW" else 1 for c in str(text))


def _typed(label, value):
    if isinstance(value, str):
        text = ILLEGAL.sub("", value)
        if "日期" in label and re.fullmatch(r"\d{4}-\d\d-\d\d", text):
            try:
                return date.fromisoformat(text)
            except ValueError:
                pass
        if len(text) > 32767:
            raise ValueError("某个单元格超过 Excel 的 32767 字限制，请缩短后导出")
        return text
    if isinstance(value, (int, float, Decimal, date, type(None))):
        return value
    return str(value)


def rule(ws, ref, expression, color="FDE3DC"):
    ws.conditional_formatting.add(ref, FormulaRule(
        formula=[expression], fill=PatternFill("solid", fgColor=color, bgColor=color)))


def _table(ws, headers, rows, *, validations=None, reserve=0, custom=None):
    headers = list(headers)
    data = [[_typed(h, v) for h, v in zip(headers, row, strict=True)] for row in rows]
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.print_title_rows = '1:1'
    ws.freeze_panes = "B2" if len(headers) > 1 else "A2"
    ws.sheet_properties.tabColor = "13745E" if ws.title != "字段说明" else "DE9148"
    extent = max(2, len(data)+1, reserve+1)
    ws.auto_filter.ref = f"A1:{letter(len(headers))}{extent}"
    ws.row_dimensions[1].height = 29
    widths = []
    for col, label in enumerate(headers, 1):
        head = ws.cell(1, col, str(label))
        head.data_type = "s"
        head.font, head.fill, head.border, head.alignment = HEADER, BG, BORDER, ALIGN
        content = max((width(v[col-1]) for v in data if v[col-1] is not None), default=0)
        size = max(16, width(label)+7, min(65, ceil(content * 1.12)+4))
        if label in ("商品名称", "商品特点", "适用场景", "目标人群", "备注", "尺寸", "商品卖点"):
            size = max(size, 27)
        ws.column_dimensions[letter(col)].width = size
        widths.append(size)
        if validations and label in validations:
            items = ",".join(validations[label])
            dv = DataValidation(type="list", formula1=f'"{items}"', allow_blank=True)
            dv.showErrorMessage, dv.error = True, "请从下拉列表选择一个值。"
            ws.add_data_validation(dv)
            dv.add(f"{letter(col)}2:{letter(col)}{max(501,extent)}")
    for row in range(2, extent+1):
        lines = 1
        values = data[row-2] if row <= len(data)+1 else [None]*len(headers)
        for col, (label, value) in enumerate(zip(headers, values), 1):
            cell = ws.cell(row, col, value)
            cell.font = TEXT
            if row % 2:
                cell.fill = STRIPE
            if isinstance(value, str):
                # Explicit string type even for =,+,-,@ prefixes and Excel error literals.
                cell.data_type = "s"
                lines = max(lines, sum(max(1, ceil(width(s) * 1.12 / (widths[col-1]-3)))
                                       for s in value.split("\n")))
            is_num = isinstance(value, (int, float, Decimal, date))
            cell.alignment = DIGIT if is_num else WORD
            if label in MONEY or label.endswith("（元）"):
                cell.number_format = '"¥"#,##0.00'
            elif isinstance(value, datetime):
                cell.number_format = "yyyy-mm-dd hh:mm"
            elif isinstance(value, date) or "日期" in label:
                cell.number_format = "yyyy-mm-dd"
            elif isinstance(value, (float, Decimal)) or "（秒）" in label:
                cell.number_format = "#,##0.00"
            elif isinstance(value, int) or label in {"库存", "重量", "数量"}:
                cell.number_format = "#,##0"
            elif label in ("SKU", "订单号", "竞品编号"):
                cell.number_format = "@"
        ws.row_dimensions[row].height = min(405, max(23, 16*lines+6))
    if custom:
        custom(ws, extent)


def xlsx(headers, rows, title="数据", *, notes=None, extra=None, validations=None, reserve=0, custom=None):
    """Return XLSX bytes. Inputs are literal values, never executable formulas."""
    book = Workbook()
    book.properties.creator = "CommerceFlow"
    ws = book.active
    ws.title = re.sub(r'[\\/*?:\[\]]', " ", title)[:31] or "数据"
    _table(ws, headers, rows, reserve=reserve, validations=validations, custom=custom)
    if extra:
        _table(book.create_sheet("新增样例"), headers, extra, custom=custom)
    if notes:
        _table(book.create_sheet("字段说明"), ["字段或步骤", "填写要求", "处理口径与示例"], notes)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


class CellError(str):
    """保留 Excel 原生错误类型，显式文本形式的相同字符仍按普通文字处理。"""


def _read_xlsx(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        entries = z.infolist()
        if (len(entries) > 180 or sum(e.file_size for e in entries) > MAX_BYTES*6 or
                any(e.flag_bits & 1 or e.filename.lower().endswith(".bin") for e in entries)):
            raise ValueError("工作簿过大、加密或含宏，请另存为普通 XLSX")
        for e in entries:
            if e.filename.endswith((".xml", ".rels")):
                part = z.read(e)
                if b"<!DOCTYPE" in part or b"<!ENTITY" in part or b"\x00" in part:
                    raise ValueError("请使用标准 XLSX 文件")
    book = load_workbook(io.BytesIO(blob), read_only=True, data_only=False, keep_links=False)
    try:
        sheet = book.worksheets[0]
        if (sheet.max_row or 0) > MAX_ROWS+1 or (sheet.max_column or 0) > MAX_COLUMNS:
            raise ValueError(f"首表最多支持 {MAX_ROWS} 行数据、{MAX_COLUMNS} 列")
        sheet.reset_dimensions()
        for num, cells in enumerate(sheet.iter_rows(), 1):
            if any(c.data_type == "f" for c in cells):
                raise ValueError(f"第 {num} 行含公式，请粘贴为值再导入")
            yield [CellError(cell.value) if cell.data_type == "e" else cell.value for cell in cells]
    finally:
        book.close()


def _read_csv(blob):
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = blob.decode("gb18030")
    if "\x00" in text:
        raise ValueError("CSV 含异常字符，请使用 UTF-8 编码")
    yield from csv.reader(io.StringIO(text, newline=""), strict=True)


def read_sheet(filename, blob):
    """Preserve source line numbers and leading zeros. Empty records are skipped."""
    if not blob or len(blob) > MAX_BYTES:
        raise ValueError("文件不能为空或超过 5 MB")
    ext = filename.lower().rsplit(".", 1)[-1]
    if ext not in {"csv", "xlsx"}:
        raise ValueError("仅支持 .xlsx 和 .csv 文件")
    rows = []
    try:
        source = _read_xlsx(blob) if ext == "xlsx" else _read_csv(blob)
        columns = [str(v).strip() if v is not None else "" for v in next(source, [])]
        while columns and not columns[-1]:
            columns.pop()
        if not columns or "" in columns or len(set(columns)) != len(columns) or len(columns) > MAX_COLUMNS:
            raise ValueError("首行需要 1 至 48 个互不重复的有效列名")
        if any(len(col) > 80 or ILLEGAL.search(col) for col in columns):
            raise ValueError("列名含无效字符或超过 80 个字符")
        for num, row in enumerate(source, 2):
            if num > MAX_ROWS+1 or len(row) > MAX_COLUMNS:
                raise ValueError("请分批导入，每批最多 10000 行、48 列")
            # 异常行也要能无损地写回 XLSX，在预览和提交前统一检查单元格上限。
            if any(isinstance(v, str) and len(v) > 32767 for v in row):
                raise ValueError(f"第 {num} 行有单元格超过 Excel 的 32767 字限制，请缩短后重试")
            if any(v not in (None, "") for v in row[len(columns):]):
                raise ValueError(f"第 {num} 行有未命名的列，请补充表头")
            if any(v not in (None, "") for v in row):
                rows.append((num, dict(zip(columns, row))))
    except (UnicodeError, csv.Error):
        raise ValueError("CSV 编码或格式异常，请另存为 UTF-8 逗号分隔文件") from None
    except ValueError as exc:
        if re.search("[\u4e00-\u9fff]", str(exc)):
            raise
        raise ValueError("表格内容损坏，请另存为标准工作簿") from None
    except Exception:
        raise ValueError("文件格式异常，请检查扩展名、密码或文件完整性") from None
    return columns, rows

