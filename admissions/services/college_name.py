import re


def suspicious_college_name_reasons(name):
    text = str(name or "").strip()
    reasons = []
    if re.search(r"[\u4e00-\u9fff][A-Za-z]$", text):
        reasons.append("末尾英文疑似OCR")
    if re.search(r"[\u4e00-\u9fff]\d+[A-Za-z]$", text):
        reasons.append("末尾数字英文疑似OCR")
    if re.search(r"[\u4e00-\u9fff][A-Za-z][\u4e00-\u9fff]", text):
        reasons.append("英文夹入中文")
    if re.search(r"\d+[A-Za-z][\u4e00-\u9fff]", text):
        reasons.append("数字英文夹入中文")
    if text.endswith(("招飞局", "招生办", "考试院")):
        reasons.append("机构名非院校")
    return reasons
