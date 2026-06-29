from dataclasses import dataclass, field


@dataclass
class CharterItem:
    year: int
    list_page: int
    school_id: str
    school_name: str
    province: str
    authority: str
    tags: list[str]
    has_info: bool
    detail_url: str
    charter_url: str = ""
    charter_title: str = ""
    html: bytes = field(default=b"", repr=False)
    status_code: int = 0
    error_message: str = ""
