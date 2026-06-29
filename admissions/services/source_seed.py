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
    notes: str = ""


OFFICIAL_SOURCE_SEEDS = [
    SourceSeed(
        title="贵州省招生考试院",
        source_type=Source.SourceType.POLICY,
        publisher="贵州省招生考试院",
        url="https://zsksy.guizhou.gov.cn/",
        parser_key="guizhou_zsksy_index",
        interval_hours=24,
        notes="政策、公告、招生计划、征集志愿等官方入口。",
    ),
    SourceSeed(
        title="贵州省普通高校招生考试考生综合信息平台",
        source_type=Source.SourceType.POLICY,
        publisher="贵州省招生考试院",
        url="https://gkks.eaagz.org.cn/",
        parser_key="guizhou_gkks_index",
        interval_hours=24,
        notes="考生服务和志愿填报相关入口。",
    ),
    SourceSeed(
        title="阳光高考招生章程",
        source_type=Source.SourceType.CHARTER,
        publisher="教育部学生服务与素质发展中心",
        url="https://gaokao.chsi.com.cn/zsgs/zhangcheng/",
        parser_key="chsi_charter_index",
        interval_hours=24,
        notes="招生章程重点源，后续按院校补齐章程原文。",
    ),
    SourceSeed(
        title="阳光高考院校库",
        source_type=Source.SourceType.COLLEGE_PROFILE,
        publisher="教育部学生服务与素质发展中心",
        url="https://gaokao.chsi.com.cn/sch/",
        parser_key="chsi_college_index",
        interval_hours=168,
        notes="院校介绍、主管部门、所在地等资料入口。",
    ),
    SourceSeed(
        title="贵州省2026年高考普通类分数段统计表(首选物理类)",
        source_type=Source.SourceType.SCORE_SEGMENT,
        publisher="贵州省招生考试院",
        url="https://zsksy.guizhou.gov.cn/zlxz/202606/P020260625601945906859.pdf",
        parser_key="guizhou_score_segment_pdf",
        interval_hours=720,
        notes="用户提供。2027填报前用于普通类物理位次参考。",
    ),
    SourceSeed(
        title="贵州省2026年高考普通类分数段统计表(首选历史类)",
        source_type=Source.SourceType.SCORE_SEGMENT,
        publisher="贵州省招生考试院",
        url="https://zsksy.guizhou.gov.cn/zlxz/202606/P020260625601945966806.pdf",
        parser_key="guizhou_score_segment_pdf",
        interval_hours=720,
        notes="用户提供。2027填报前用于普通类历史位次参考。",
    ),
]


def seed_sources():
    created = 0
    updated = 0
    for item in OFFICIAL_SOURCE_SEEDS:
        _, was_created = Source.objects.update_or_create(
            url=item.url,
            defaults={
                "title": item.title,
                "source_type": item.source_type,
                "publisher": item.publisher,
                "parser_key": item.parser_key,
                "interval_hours": item.interval_hours,
                "enabled": True,
                "notes": item.notes,
            },
        )
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated, "total": len(OFFICIAL_SOURCE_SEEDS)}
