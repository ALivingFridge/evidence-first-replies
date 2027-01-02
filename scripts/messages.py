"""Display strings for the public CLI. Never search-and-replace document data."""

VERSION = "0.4.0"

# Translate fixed diagnostics at the CLI boundary, never document text.
EN = {
    "仅按明示清单核验。不推断其他要求、公式重算结果、实际渲染或外部提交。":
        "Only the declared checks were run. Rendering, formula recalculation and external submission were not verified.",
    "JSON 键重复": "Duplicate JSON key.",
    "数值非法": "Invalid numeric value.",
    "限根目录内的相对路径": "Use a relative path inside the input root.",
    "不跟随符号链接": "Symbolic links are not followed.",
    "输出目录必须存在，不能经过链接或 ..": "Use an existing output directory without symbolic links or '..'.",
    "需要非空单值": "Expected a single nonempty value.",
    "需要有限十进制数": "Expected a finite decimal within the supported range.",
    "位置需要表名!单元格": "Specify a sheet and cell, for example Sheet1!B2.",
    "单元格位置不合法": "Invalid cell address.",
    "工作表提取不完整": "Worksheet extraction was incomplete.",
    "表格超出读取上限": "Table exceeds the read limit.",
    "表头为空或重复": "Missing or duplicate column headers.",
    "表格行长不符或记录过多": "Inconsistent column count or too many rows.",
    "筛选字段不存在": "Filter column not found.",
    "清单明示值": "Value in plan",
    "数据表不存在": "Worksheet not found.",
    "不能把公式缓存、错误值或空值当来源": "A cached formula, error or blank cell cannot serve as the source.",
    "来源没有符合条件的记录": "No source records match the filters.",
    "不支持的台账汇总": "Unsupported ledger aggregation.",
    "来源分类重复，需指定汇总口径": "Duplicate source categories. Select an aggregation or narrow the filters.",
    "未支持的文本位置": "Unsupported text location.",
    "目标幻灯片不存在": "Target slide not found.",
    "需要文件名": "Expected a file name.",
    "只读一层 ZIP 成员": "Only one level of ZIP members is supported.",
    "总读取量超出上限": "Total input exceeds the read limit.",
    "取值字段未知": "Unrecognized source field.",
    "JSON 需要唯一键": "Select one JSON key.",
    "Excel 需要明确单元格": "Select one Excel cell.",
    "不支持的来源": "Unsupported source type.",
    "没有匹配的台账行": "No ledger rows matched.",
    "台账没有唯一匹配行": "Expected exactly one matching ledger row.",
    "需要 Office、Markdown 或 TXT 文件": "Expected an Office, Markdown or plain text file.",
    "内容提取不完整": "Content extraction was incomplete.",
    "未知文本匹配方式": "Unknown text matching mode.",
    "有多处同名字段且值不同，需指定部件或段落": "Conflicting fields. Specify a part or paragraph.",
    "已找到要求的内容": "Required content found.",
    "字段内容不符": "Field content differs.",
    "指定位置缺少必要文字": "Required text missing at this location.",
    "未知单元格类型": "Unknown cell type.",
    "需要 xlsx 文件": "Expected an .xlsx workbook.",
    "缺少指定表或单元格": "Worksheet or cell missing.",
    "请提供带等号的公式": "Start the formula with '='.",
    "公式缺失或已被写成常数": "Formula missing or replaced by a constant.",
    "共享公式或无法定位": "Shared formula or formula location unavailable.",
    "核对公式文本，未重算": "Formula text checked without recalculation.",
    "不能使用公式缓存或错误值": "A cached formula or error value cannot be used.",
    "按工作表与单元格核对": "Compared the specified worksheet cell.",
    "需要 PPTX": "Expected a .pptx presentation.",
    "图表按 CSV 核对": "Chart checks require a CSV source.",
    "未找到指定页": "Slide not found.",
    "缺少原生图表或未找到指定图表": "No matching editable chart found.",
    "同页有多个图表，请指定 part": "Multiple charts on this slide. Specify a chart part.",
    "分类、缓存与内嵌工作簿无法可靠配对": "Cannot reliably align categories, chart cache and embedded workbook.",
    "存在未配对的图表或单元格，需独立核验": "Some charts or cells could not be paired. Check them independently.",
    "图表分类与数值点数量不一致": "Chart categories and data points do not align.",
    "图表分类有重名": "Duplicate chart category labels.",
    "分类引用无法定位": "Category reference could not be resolved.",
    "无法读取内嵌分类的原始值": "Cannot read the embedded category value.",
    "图表的分类名称与底表不一致": "Chart and workbook category labels differ.",
    "分类在指定台账中不存在": "Category missing from the ledger.",
    "按分类对照图表、内嵌表和台账": "Compared the chart and embedded workbook with the ledger by category.",
    "台账分类缺失或没有可靠对应": "Ledger category missing from the chart or not reliably paired.",
    "按键核对汇总": "Compared totals by key.",
    "清单格式或重复路径异常": "Invalid manifest or duplicate path.",
    "没有交付目录": "Delivery directory missing.",
    "目录有链接或特殊文件": "Directory contains a symbolic link or a special file.",
    "交付目录过大": "Delivery directory exceeds the entry limit.",
    "逐件核对清单": "Compared the complete file inventory.",
    "需要回执数组和生效条件": "Provide a receipt list and matching conditions.",
    "没有唯一的同版本、同环境、同文件回执": "Expected one receipt for the specified version, environment and file.",
    "按文件指纹和指定条件匹配回执": "Matched a receipt by file hash and conditions.",
    "未知检查类型或参数": "Unknown check type or argument.",
    "不得用成品自身作为独立来源": "Choose an independent source rather than the file being checked.",
    "缺少交付文件": "Delivery file missing.",
    "仅核对非空文件": "Checked only that the file is nonempty.",
    "原件与副本需分开": "Original and copy must be separate files.",
    "与原件逐字节比对": "Compared the file with the original byte for byte.",
    "清单格式或版本不支持": "Unsupported plan format or version.",
    "需要 1 到 512 项检查": "Provide between 1 and 512 checks.",
    "检查项需有 file、kind": "Every check needs a file and a kind.",
    "没有有效检查点": "No usable check points.",
    "交付清单": "Delivery manifest",
    "修复要求存在明确错项且没有未核验项": "Repair needs a confirmed mismatch and no unresolved checks.",
    "包含不可安全自动修复的项目": "At least one mismatch cannot be repaired automatically.",
    "每次只对一个文件执行另存修复": "Repair one file per request.",
    "修复后未通过清单，未输出": "The repaired copy failed verification. No copy was written.",
    "--redact 需要 --html": "--redact requires --html.",
    "清单过大": "Plan exceeds the size limit.",
    "依据文件在核验前变动": "A source file changed before verification.",
    "只允许一个原始 Office 文件": "Choose a single original Office document.",
    "只允许另存 Office 文件": "Only Office documents can be copied with --write-new.",
    "副本格式必须与原稿相同": "The copy must use the same file extension as the original.",
    "核验后源文件已变更": "A source file changed after verification.",
    "落盘字节不符": "Saved bytes differ from the verified copy.",
    "存盘后复查未通过": "The saved copy did not pass verification.",
    "输出需要 .html": "Use a new .html file.",
    "字段来源需为 JSON 对象": "Field values must be a JSON object.",
    "只核对同格式 Word 或 PPT 模板": "Use Word or PowerPoint files with the same extension as the template.",
    "模板过大": "Template exceeds the extraction limit.",
    "未发现可映射的模板段落": "No template paragraphs could be mapped.",
    "嵌套位置需用明示清单单独核对": "Use an explicit plan to check nested text.",
    "路径重复": "Duplicate path.",
    "不支持带 DTD 的文档": "Documents containing a DTD are unsupported.",
    "复杂段落需单独处理": "Complex paragraph requires manual editing.",
    "原文与定位不符": "Original text no longer matches this location.",
    "段落回读不符": "The saved paragraph differs from the expected text.",
    "不修改签名文件或宏": "Signed files and macros cannot be edited.",
    "只能改已有数值单元格": "Only existing numeric cells can be edited.",
    "目标单元格已变化": "The target cell has changed.",
    "未知修复类型": "Unknown repair type.",
    "缓存原值不匹配": "Original chart cache value differs.",
    "冲突写入": "Conflicting edits.",
}
PREFIX = {
    "缺少依据文件 ": "Missing source file: ",
    "不能核验 ": "Unable to verify: ",
    "字段缺失或含未展开标记 ": "Missing or unresolved template field: ",
}


def diagnostic(value, lang):
    if value == "No module named 'lxml'":
        return ("另存修复需要可选依赖 lxml。请安装带 [repair] 的软件包。"
                if lang == "zh" else "Repair needs lxml. Install the package with the [repair] extra.")
    if lang == "zh" or not isinstance(value, str):
        return value
    for source, translated in PREFIX.items():
        if value.startswith(source):
            tail = value[len(source):]
            return translated + (EN.get(tail, tail) if source == "不能核验 " else tail)
    return EN.get(value, value)


def localize(report, lang):
    """Localize labels and reasons, never the observed or expected values."""
    for key in ("scope", "error", "html_issue", "copy_issue"):
        if key in report:
            report[key] = diagnostic(report[key], lang)
    for item in report.get("items", []):
        item["why"] = diagnostic(item["why"], lang)
        if lang == "zh" and item.get("limit_info"):
            item["why"] = "不能核验 " + probe_reason(item, lang)
        # A user-supplied source path is evidence even when it happens to look
        # like one of the engine's labels.
        if ((item["kind"] in {"exists", "inventory"} and item.get("basis") == "交付清单") or
                (item["kind"] in {"text", "cell"} and item.get("basis") == "清单明示值")):
            item["basis"] = diagnostic(item["basis"], lang)


def status(key, lang):
    return {
        "match": ("Match", "一致"),
        "mismatch": ("Mismatch", "不符"),
        "unknown": ("Unknown", "待核"),
        "failure": ("Failed", "失败"),
        "ok": ("Read", "已读取"),
    }[key][lang == "zh"]


# The file-level result describes structural checks. ZIP coverage is separate:
# a readable directory can contain files whose contents were never opened.
MEMBER_LABELS = {
    "structure_read": ("Structure read", "结构已读取"),
    "listed_only": ("Listed only", "仅列出"),
    "not_supported": ("Unsupported", "不支持"),
    "unknown": ("Unverified", "待核验"),
    "failure": ("Failed", "读取失败"),
}


def coverage_text(counts, lang):
    zh = lang == "zh"
    total = sum(counts.values())
    title = f"共 {total} 个文件" if zh else f"{total} file" + ("" if total == 1 else "s")
    labels = [f"{names[zh]} {counts[key]}" for key, names in MEMBER_LABELS.items()
              if counts[key] or key == "structure_read"]
    return " · ".join([title, *labels])


def probe_reason(node, lang):
    """Translate known diagnostics only. Preserve the original JSON evidence."""
    code = node.get("code", "")
    if lang != "zh":
        return node.get("message", code)
    if node.get("limit_info"):
        limit = node["limit_info"]
        unit = "个条目" if limit["unit"] == "entries" else "字节"
        return f"ZIP 目录有 {limit['actual']} {unit}，检查上限为 {limit['maximum']} {unit}。"
    if code == "ooxml-ok":
        return f"{node['kind'].upper()} 文件结构已读取。"
    return {
        "catalog_read": "已读取 ZIP 目录。",
        "unsupported_format": "支持 DOCX、PPTX、XLSX 和 ZIP 文件。",
        "nested_office_budget": "该压缩包内的 Office 文件数量或总大小超出检查上限。",
        "zip_size_limit": "压缩文件超过大小上限。",
        "file_limit": "输入文件超过大小上限。",
        "zip_total_limit": "解压后的总大小超过上限。",
        "member_limit": "文件大小或压缩比超过检查上限。",
        "invalid_zip": "压缩包的目录记录不完整或无效。",
        "corrupt_member": "读取或校验文件时出错。",
        "encrypted_member": "无法读取加密文件。",
        "unsupported_compression": "不支持该压缩方式。",
    }.get(code, node.get("message", code))


def member_reason(member, lang):
    zh = lang == "zh"
    outcome = member["outcome"]
    if outcome == "listed_only":
        return ("Contents not checked.", "未核验内容。")[zh]
    if outcome == "not_supported":
        if member["path"].lower().endswith(".zip"):
            return ("Nested ZIP not opened.", "内层 ZIP 未展开。")[zh]
        return ("Document format not supported.", "暂不支持该文档格式。")[zh]
    return probe_reason(member.get("office", member), lang)
