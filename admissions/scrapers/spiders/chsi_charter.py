import scrapy

from admissions.scrapers.items import CharterItem
from admissions.services.chsi_parser import parse_latest_charter_link, parse_school_cards, parse_year

BASE_URL = "https://gaokao.chsi.com.cn"
LIST_URL = BASE_URL + "/zsgs/zhangcheng/listVerifedZszc--method-index,start-{start}.dhtml"


class ChsiCharterSpider(scrapy.Spider):
    name = "chsi_charter"
    allowed_domains = ["gaokao.chsi.com.cn"]
    custom_settings = {
        "LOG_LEVEL": "WARNING",
        "ROBOTSTXT_OBEY": False,
    }

    def __init__(self, max_pages=1, max_schools=None, year=None, skip_school_ids="", *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_pages = int(max_pages)
        self.max_schools = int(max_schools) if max_schools else None
        self.year = int(year) if year else None
        self.skip_school_ids = {value for value in skip_school_ids.split(",") if value}
        self.seen = 0

    async def start(self):
        for page in range(1, self.max_pages + 1):
            yield scrapy.Request(
                LIST_URL.format(start=(page - 1) * 100),
                callback=self.parse_list,
                cb_kwargs={"page": page},
            )

    def parse_list(self, response, page):
        year = self.year or parse_year(response.text)
        for school in parse_school_cards(response.text):
            if school.school_id in self.skip_school_ids:
                continue
            if self.max_schools and self.seen >= self.max_schools:
                return
            self.seen += 1
            item = CharterItem(
                year=year,
                list_page=page,
                school_id=school.school_id,
                school_name=school.name,
                province=school.province,
                authority=school.authority,
                tags=school.tags,
                has_info=school.has_info,
                detail_url=f"{BASE_URL}/zsgs/zhangcheng/listZszc--schId-{school.school_id}.dhtml",
            )
            if not school.has_info:
                yield item
                continue
            yield scrapy.Request(
                item.detail_url,
                callback=self.parse_detail,
                errback=self.parse_error,
                cb_kwargs={"item": item},
            )

    def parse_detail(self, response, item):
        try:
            title, url = parse_latest_charter_link(response.text, response.url)
        except Exception as exc:
            if str(exc) == "未找到招生章程原文链接":
                item.has_info = False
            else:
                item.error_message = str(exc)
            yield item
            return
        item.charter_title = title
        item.charter_url = url
        yield scrapy.Request(url, callback=self.parse_charter, errback=self.parse_error, cb_kwargs={"item": item})

    def parse_charter(self, response, item):
        item.html = response.body
        item.status_code = response.status
        yield item

    def parse_error(self, failure):
        item = failure.request.cb_kwargs.get("item")
        item.error_message = failure.getErrorMessage()
        yield item
