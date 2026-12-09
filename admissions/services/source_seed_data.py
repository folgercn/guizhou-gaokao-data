from dataclasses import dataclass

from admissions.models import Source


@dataclass(frozen=True)
class SourceSeed:
    title: str
    source_type: str
    publisher: str
    url: str
    parser_key: str = ""
    interval_hours: int = 24
    request_timeout_seconds: int = 30
    retry_times: int = 3
    concurrent_requests: int = 4
    download_delay_seconds: float = 0.4
    notes: str = ""


OFFICIAL_SOURCE_SEEDS = [
    SourceSeed("贵州省招生考试院", Source.SourceType.POLICY, "贵州省招生考试院", "https://zsksy.guizhou.gov.cn/", "guizhou_zsksy_index"),
    SourceSeed("贵州省普通高校招生考试考生综合信息平台", Source.SourceType.POLICY, "贵州省招生考试院", "https://gkks.eaagz.org.cn/", "guizhou_gkks_index"),
    SourceSeed(
        "阳光高考招生章程",
        Source.SourceType.CHARTER,
        "教育部学生服务与素质发展中心",
        "https://gaokao.chsi.com.cn/zsgs/zhangcheng/",
        "chsi_charter_index",
        concurrent_requests=3,
        download_delay_seconds=0.6,
        notes="招生章程重点源，按院校补齐章程原文。",
    ),
    SourceSeed("阳光高考院校库", Source.SourceType.COLLEGE_PROFILE, "教育部学生服务与素质发展中心", "https://gaokao.chsi.com.cn/sch/", "chsi_college_index", 168),
    SourceSeed(
        "教育部全国高等学校名单",
        Source.SourceType.COLLEGE_PROFILE,
        "教育部",
        "https://hudong.moe.gov.cn/qggxmd/",
        "moe_college_list",
        720,
        notes="普通高等学校名单，核验院校代码、主管部门、所在地、层次、办学性质。",
    ),
    SourceSeed(
        "贵州省2025年高考普通类分数段统计表(首选科目物理)",
        Source.SourceType.SCORE_SEGMENT,
        "贵州省招生考试院",
        "http://zsksy.guizhou.gov.cn/zlxz/202603/P020250625419082373133.pdf",
        "guizhou_score_segment_pdf",
        720,
        notes="2025普通类物理一分一段官方原表，用于2025录取位次校验与跨年换算。",
    ),
    SourceSeed(
        "贵州省2025年高考普通类分数段统计表(首选科目历史)",
        Source.SourceType.SCORE_SEGMENT,
        "贵州省招生考试院",
        "http://zsksy.guizhou.gov.cn/zlxz/202603/P020250625419082410128.pdf",
        "guizhou_score_segment_pdf",
        720,
        notes="2025普通类历史一分一段官方原表，用于2025录取位次校验与跨年换算。",
    ),
    SourceSeed(
        "贵州省2026年高考普通类分数段统计表(首选物理类)",
        Source.SourceType.SCORE_SEGMENT,
        "贵州省招生考试院",
        "https://zsksy.guizhou.gov.cn/zlxz/202606/P020260625601945906859.pdf",
        "guizhou_score_segment_pdf",
        720,
        notes="用户提供。2027填报前用于普通类物理位次参考。",
    ),
    SourceSeed(
        "贵州省2026年高考普通类分数段统计表(首选历史类)",
        Source.SourceType.SCORE_SEGMENT,
        "贵州省招生考试院",
        "https://zsksy.guizhou.gov.cn/zlxz/202606/P020260625601945966806.pdf",
        "guizhou_score_segment_pdf",
        720,
        notes="用户提供。2027填报前用于普通类历史位次参考。",
    ),
    SourceSeed(
        "贵州省2026年普通高校招生专业目录（物理类）",
        Source.SourceType.ADMISSION_PLAN,
        "贵州省招生考试院",
        "http://iip.oss-cn-guiyang-gzdata-d01-a.res.gzdata.com.cn/2026/06/22/W0194220_2026.pdf",
        "guizhou_admission_plan_pdf",
        720,
        request_timeout_seconds=120,
        notes="官方资料下载页发布于2026-06-22，普通类物理方向招生计划/专业目录原文。",
    ),
    SourceSeed(
        "贵州省2026年普通高校招生专业目录（历史类）",
        Source.SourceType.ADMISSION_PLAN,
        "贵州省招生考试院",
        "http://iip.oss-cn-guiyang-gzdata-d01-a.res.gzdata.com.cn/2026/06/22/W0194151_2026.pdf",
        "guizhou_admission_plan_pdf",
        720,
        request_timeout_seconds=120,
        notes="官方资料下载页发布于2026-06-22，普通类历史方向招生计划/专业目录原文。",
    ),
    SourceSeed("贵州省2025年高考普通类本科批投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202507/P020250722698227709890.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类本科批投档情况，物理类。"),
    SourceSeed("贵州省2025年高考普通类本科批投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202507/P020250723361496543916.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类本科批投档情况，历史类。"),
    SourceSeed("贵州省2025年高考普通类本科提前批A段录取情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202507/P020250716671690916966.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类本科提前批A段录取情况，物理类。"),
    SourceSeed("贵州省2025年高考普通类本科提前批A段录取情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202507/P020250716671690992797.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类本科提前批A段录取情况，历史类。"),
    SourceSeed("贵州省2025年高考普通类本科提前批B段录取情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202507/P020250718827585145286.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类本科提前批B段录取情况，物理类。"),
    SourceSeed("贵州省2025年高考普通类本科提前批B段录取情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202507/P020250718827585216962.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类本科提前批B段录取情况，历史类。"),
    SourceSeed("贵州省2025年高考普通类本科提前批C段投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202507/P020250719501527501764.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类本科提前批C段投档情况，物理类。"),
    SourceSeed("贵州省2025年高考普通类本科提前批C段投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202507/P020250719501527579567.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类本科提前批C段投档情况，历史类。"),
    SourceSeed("贵州省2025年高考高职（专科）提前批录取情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202508/P020250808842529148014.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类高职（专科）提前批录取情况，物理类。"),
    SourceSeed("贵州省2025年高考高职（专科）提前批录取情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202508/P020250808842529223256.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类高职（专科）提前批录取情况，历史类。"),
    SourceSeed("贵州省2025年高考普通类高职(专科)批投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202508/P020250811355294531458.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类高职(专科)批投档情况，物理类。"),
    SourceSeed("贵州省2025年高考普通类高职(专科)批投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202508/P020250811355294699801.pdf", "guizhou_admission_result_pdf", 720, notes="2025普通类高职(专科)批投档情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类本科提前批A段录取情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202607/P020260715628636974125.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科提前批A段录取情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类本科提前批A段录取情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202607/P020260715628636905481.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科提前批A段录取情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类本科提前批B段录取情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202607/P020260717780373592715.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科提前批B段录取情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类本科提前批B段录取情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202607/P020260717780373554842.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科提前批B段录取情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类本科提前批C段投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260718428898570453.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科提前批C段投档情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类本科提前批C段投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260718428898524625.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科提前批C段投档情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类本科批投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260722030944314487.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科批投档情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类本科批投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260722030944182850.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科批投档情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类本科批征集志愿投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260724779039082729.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科批征集志愿投档情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类本科批征集志愿投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260724779039009631.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科批征集志愿投档情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类本科批第2次征集志愿投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260727395609012543.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科批第2次征集志愿投档情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类本科批第2次征集志愿投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260727395608961836.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类本科批第2次征集志愿投档情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类高职（专科）提前批录取情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202608/P020260806401271286203.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类高职（专科）提前批录取情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类高职（专科）提前批录取情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/lqqk/202608/P020260806401271247921.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类高职（专科）提前批录取情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类高职（专科）批投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260807674602037470.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类高职（专科）批投档情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类高职（专科）批投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260807674601897899.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类高职（专科）批投档情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类高职（专科）批征集志愿投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260810418934883491.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类高职（专科）批征集志愿投档情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类高职（专科）批征集志愿投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260810418934818011.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类高职（专科）批征集志愿投档情况，历史类。"),
    SourceSeed("贵州省2026年高考普通类高职（专科）批第2次征集志愿投档情况（首选科目物理）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260812369091562655.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类高职（专科）批第2次征集志愿投档情况，物理类。"),
    SourceSeed("贵州省2026年高考普通类高职（专科）批第2次征集志愿投档情况（首选科目历史）", Source.SourceType.ADMISSION_RESULT, "贵州省招生考试院", "http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260812369091504244.pdf", "guizhou_admission_result_pdf", 720, notes="2026普通类高职（专科）批第2次征集志愿投档情况，历史类。"),
]
