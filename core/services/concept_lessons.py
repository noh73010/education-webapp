"""Public concept lessons, ordered within each certificate."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Lesson:
    slug: str
    subject: str
    title: str
    term: str
    scene: str
    answer: str
    transfer: str
    explanation: str
    keywords: str


LESSONS = (
    Lesson("land-location", "공인중개사", "땅은 그대로인데 왜 위치가 좋아졌을까?", "부동성과 접근성",
           "어제와 같은 필지 옆에 오늘 역이 문을 열었습니다. 땅의 경계도 주소도 그대로입니다.",
           "토지의 물리적 위치는 고정되어 있지만 주변 교통망이 바뀌면 접근성은 달라집니다. 이것만으로 가격 상승을 단정할 수는 없습니다.",
           "강 건너에 새 다리가 생겨 출근 시간이 줄었다면?", "땅이 이동한 것이 아니라 주변과의 연결이 달라졌습니다.", "입지 위치 역세권 교통 땅값 부동성"),
    Lesson("land-use", "공인중개사", "면적이 같은 땅은 똑같이 쓸 수 있을까?", "이용 가능성",
           "역 옆 필지와 길 건너 필지는 모두 200㎡입니다. 한쪽은 넓은 도로에 닿고 다른 쪽은 진입로가 좁습니다.",
           "면적은 땅의 크기입니다. 가능한 이용은 도로 접근, 토지 형태, 용도지역과 건축 제한 등을 함께 확인해야 알 수 있습니다.",
           "두 필지의 도로 조건까지 같으면 같은 건물을 지을 수 있을까?", "용도지역과 개별 제한 등을 더 확인해야 합니다. 면적과 도로만으로 결정할 수 없습니다.", "넓이 대지면적 용도지역 건축 건폐율 용적률"),
    Lesson("land-value", "공인중개사", "지도만 보고 이 땅의 가치를 알 수 있을까?", "부동산의 복합개념",
           "같은 역 옆 필지를 매수하려고 합니다. 지도에는 경계와 도로가 보이지만 계약 내용은 보이지 않습니다.",
           "물리적 상태, 법률상 권리, 경제적 수익을 나누어 살펴봅니다. 입지가 비슷해도 취득할 권리와 이용 조건에 따라 판단이 달라집니다.",
           "옆 필지의 최근 거래가격을 그대로 적용해도 될까?", "비교의 출발점은 되지만 권리·이용 조건과 거래 시점 등의 차이를 살펴야 합니다.", "지도 시세 땅값 권리 가격 가치"),
    Lesson("warehouse-place", "물류관리사", "빈 선반인데 왜 상자를 못 놓을까?", "지정위치보관과 자유위치보관",
           "창고 입구 선반은 비어 있지만 A상품 전용입니다. 오늘 들어온 것은 B상품입니다.",
           "지정위치보관은 품목별 자리를 정합니다. 자유위치보관은 보관 조건에 맞는 빈자리를 활용하므로 공간을 유연하게 쓸 수 있습니다.",
           "냉장품도 아무 빈 선반에 둘 수 있을까?", "온도 등 보관 조건이 먼저입니다. 자유위치는 조건을 만족하는 자리 중에서 고르는 방식입니다.", "빈 선반 왜 못 놓지 빈자리 창고 지정 자유 위치 입고"),
    Lesson("warehouse-track", "물류관리사", "빈 곳에 넣은 상자를 내일 어떻게 찾을까?", "위치 정보와 피킹",
           "같은 창고에서 B상품을 오늘은 2열에, 다음 날에는 5열에 넣었습니다. 이제 B상품 출고 주문이 들어왔습니다.",
           "입고 때 품목·수량과 보관 위치를 함께 기록하고 이동할 때 갱신해야 합니다. 피킹은 주문에 맞는 물품을 찾아 꺼내는 작업입니다.",
           "전체 재고 수량이 정확해도 출고가 늦을 수 있을까?", "수량만 알면 어느 선반을 찾아갈지는 모릅니다. 위치 기록도 실제 배치와 맞아야 합니다.", "어디 뒀지 상자 찾기 피킹 위치 추적 기록 출고"),
    Lesson("warehouse-space", "물류관리사", "더 촘촘하게 쌓으면 출고도 빨라질까?", "보관 밀도와 접근성",
           "같은 창고의 통로 쪽까지 상자를 채웠습니다. 안쪽 상자를 꺼내려면 앞의 상자를 먼저 옮겨야 합니다.",
           "보관 밀도가 높아져도 이동과 피킹은 느려질 수 있습니다. 공간 활용과 작업 접근성을 함께 살펴봅니다.",
           "같은 수의 상자를 싣는 차량에서도 공간만 보면 될까?", "차량은 쓸 수 있는 공간과 허용 중량을 모두 만족해야 합니다.", "무게 부피 트럭 가벼운데 더 못 싣지 적재 중량 밀도 통로"),
)

BY_SLUG = {lesson.slug: lesson for lesson in LESSONS}

# Recommendations are course-wide daily practice, not a guarantee of five
# questions on the exact concept. Keep the target allowlisted at both ends.
PRACTICE_TARGETS = {
    "land-location": ("realtor", "부동산학개론"),
    "land-use": ("realtor", "부동산공법"),
    "land-value": ("realtor", "부동산학개론"),
    "warehouse-place": ("logistics", "보관하역론"),
    "warehouse-track": ("logistics", "보관하역론"),
    "warehouse-space": ("logistics", "보관하역론"),
}


def find_lessons(query):
    words = query.casefold().split()
    if not words:
        return LESSONS
    def score(lesson):
        content = " ".join((lesson.title, lesson.term, lesson.keywords, lesson.subject)).casefold()
        return sum(len(word) for word in words if word in content)
    return [lesson for lesson in sorted(LESSONS, key=score, reverse=True) if score(lesson)]


# Each question offers a worked example, a guided choice, then a different case.
DRILLS = {
    "land-use": ("두 비율에서 분자 고르기", "대지 200㎡, 건축면적 80㎡, 용적률 산정용 연면적 240㎡입니다. 건폐율은 80÷200×100=40%, 용적률은 240÷200×100=120%입니다.",
                 "건폐율의 분자에는 무엇이 들어갈까요?", ("건축면적", "용적률 산정용 연면적"), 0,
                 "건물이 대지를 덮는 정도이므로 건축면적을 고릅니다.", "다른 대지 300㎡에 건축면적 90㎡, 용적률 산정용 연면적 270㎡라면 두 비율은?", "건폐율 30%, 용적률 90%입니다."),
    "warehouse-space": ("어느 한도가 먼저 찰까?", "사용 가능 공간 12㎥, 허용 중량 1,000kg인 차량입니다. 빈틈이나 적재 방향 제약 없이 2㎥·100kg 상자를 싣는다면 공간상 6개, 중량상 10개여서 최대 6개입니다.",
                        "이 사례에서 먼저 닿는 한도는?", ("중량", "공간"), 1, "두 한도를 각각 계산하고 더 작은 허용 개수를 고릅니다.",
                        "같은 조건에서 상자가 1㎥·250kg으로 바뀌면?", "공간상 12개, 중량상 4개입니다. 중량이 먼저 한도에 닿아 최대 4개입니다."),
}

# Use exact terms so an inline definition keeps the meaning of the sentence.
GLOSSARY = {
    "공인중개사": {
        "부동성": "토지는 물리적으로 다른 곳으로 옮길 수 없다는 특성입니다.",
        "접근성": "특정 장소에 도달하기 쉬운 정도입니다. 교통 여건에 따라 달라질 수 있습니다.",
        "건폐율": "대지면적에 대한 건축면적의 비율입니다.",
        "용적률": "대지면적에 대한 용적률 산정용 연면적의 비율입니다.",
        "필지": "지적공부에 등록하는 토지의 단위입니다.",
    },
    "물류관리사": {
        "지정위치보관": "품목마다 보관할 자리를 미리 정하는 방식입니다.",
        "자유위치보관": "보관 조건에 맞는 빈자리를 활용하고 위치 정보를 관리하는 방식입니다.",
        "피킹": "주문에 맞는 물품을 보관 장소에서 찾아 꺼내는 작업입니다.",
        "보관 밀도": "주어진 보관 공간에 물품을 얼마나 촘촘히 수용하는지 나타내는 개념입니다.",
    },
}
