"""Explicit, reviewed blog-to-practice routes; no arbitrary post IDs or content exposure."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ArticlePractice:
    course: str
    chapter: str
    label: str
    report_title: str
    intro: str
    anchors: tuple[str, ...]


ARTICLE_POSTS = {
    "realtor-post-224518119083": ArticlePractice(
        "부동산공법", "RE04-04", "도시개발법(혼용방식 관련 단원)", "도시개발사업 혼용방식",
        "첫 문제는 수용·사용과 환지의 혼용방식 사례입니다. 이어 도시개발법의 다른 문제도 풀어봅니다.",
        ("REALTOR-RE04-04-REALTOR-34-2-1-0056",),
    ),
    "realtor-post-224518124041": ArticlePractice(
        "부동산공법", "RE04-02", "국토계획법(도시·군관리계획 관련 단원)", "도시·군기본계획과 관리계획",
        "첫 문제는 용도지역을 변경할 때 필요한 계획을 구별하는 사례입니다. 이어 국토계획법 관련 문제도 풀어봅니다.",
        ("REALTOR-RE04-02-REALTOR-34-2-1-0042",),
    ),
    "realtor-post-224520606716": ArticlePractice(
        "공인중개사법령 및 중개실무", "RE03-03", "중개업무 및 중개사무소 운영", "중개보조원 현장 대화",
        "첫 문제는 중개보조원의 신분 고지와 업무 범위입니다. 이어 중개업무·사무소 운영 단원의 다른 문제도 풀어봅니다.",
        ("REALTOR-RE03-03-REALTOR-34-2-1-0006",),
    ),
    "realtor-post-224515041627": ArticlePractice(
        "민법 및 민사특별법", "RE02-01", "민법 총칙(대리 사례 관련 단원)", "민법 갑·을·병 사례 읽기",
        "첫 문제는 대리인과 본인, 거래 상대방의 역할 및 권한을 판단하는 사례입니다. 이어 민법 총칙의 다른 문제도 풀어봅니다.",
        ("REALTOR-RE02-01-REALTOR-35-1-1-0048",),
    ),
    "realtor-post-224515049071": ArticlePractice(
        "공인중개사법령 및 중개실무", "RE03-03", "중개업무 및 중개사무소 운영", "중개사무소 휴업과 폐업",
        "첫 문제는 휴업기간 연장과 신고 절차입니다. 이어 중개업무·사무소 운영 단원의 다른 문제도 풀어봅니다.",
        ("REALTOR-RE03-03-REALTOR-35-2-1-0003",),
    ),
    "realtor-post-224515043843": ArticlePractice(
        "부동산공시법 및 부동산세법", "RE05-08", "부동산공시법(등기기록 관련 단원)", "등기부등본 갑구·을구",
        "첫 문제는 등기기록에서 부동산의 표시와 소유권의 기록 위치를 구별하는 문제입니다. 이어 공시법 관련 단원의 다른 문제도 풀어봅니다.",
        ("REALTOR-RE05-08-REALTOR-34-2-2-0022",),
    ),
    "realtor-post-224516458745": ArticlePractice(
        "민법 및 민사특별법", "RE02-01", "민법 총칙(통정허위표시 관련 단원)", "통정허위표시와 선의의 제3자",
        "첫 문제는 가장매매 후 다시 매도된 토지에서 선의의 제3자를 판단하는 사례입니다. 이어 민법 총칙의 다른 문제도 풀어봅니다.",
        ("REALTOR-RE02-01-REALTOR-35-1-1-0042",),
    ),
    "realtor-post-224516461005": ArticlePractice(
        "민법 및 민사특별법", "RE02-05", "민법(담보물권 관련 단원)", "저당권이 설정된 부동산",
        "첫 문제는 근저당권에서 담보재산의 소유자와 채무자의 책임을 구별하는 사례입니다. 이어 담보물권의 다른 문제도 풀어봅니다.",
        ("REALTOR-RE02-05-REALTOR-34-1-1-0062",),
    ),
    "logistics-post-224374852769": ArticlePractice(
        "보관하역론", "BH04", "재고관리시스템(EOQ 관련 단원)", "경제적 주문량(EOQ)",
        "첫 문제는 수요량·재고유지비가 바뀔 때 EOQ를 계산하는 문제입니다. 이어 보관하역론의 재고관리 문제도 풀어봅니다.",
        ("LOGISTICS-BH04-LOGISTICS-25-2-0021",),
    ),
    "logistics-post-224378762600": ArticlePractice(
        "화물운송론", "FT03", "철도운송(TOFC·COFC 관련 단원)", "철도화물운송 TOFC·COFC",
        "첫 문제는 철도 화차에 무엇을 싣는지 보고 TOFC와 COFC를 구별합니다. 이어 철도운송의 다른 문제도 풀어봅니다.",
        ("LOGISTICS-FT03-LOGISTICS-27-1-0058", "LOGISTICS-FT03-LOGISTICS-28-1-0049"),
    ),
    "logistics-post-224381121613": ArticlePractice(
        "보관하역론", "BH07", "유닛로드시스템과 포장", "유닛로드시스템",
        "첫 문제는 유닛로드시스템의 도입 효과를 판단합니다. 이어 유닛로드와 포장 단원의 다른 문제도 풀어봅니다.",
        ("LOGISTICS-BH07-LOGISTICS-28-2-0033",),
    ),
    "logistics-post-224384294409": ArticlePractice(
        "국제물류론", "IT03", "국제항공운송(신용장 운송서류 관련 단원)", "신용장과 운송서류",
        "첫 문제는 신용장에 맞는 항공운송서류인지 판단하는 응용 사례입니다. 이어 국제항공운송의 다른 문제도 풀어봅니다.",
        ("LOGISTICS-IT03-LOGISTICS-27-1-0106",),
    ),
}
