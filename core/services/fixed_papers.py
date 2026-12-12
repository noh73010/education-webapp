"""Fixed-order practice papers from the reviewed, versioned CSV question bank."""
import csv
from pathlib import Path

from django.conf import settings
from django.db.models import Exists, OuterRef

from core.models import Attempt, LearningExposure, Mission
from core.services.logistics_curriculum import LOGISTICS_CURRICULUM
from core.services.realtor_curriculum import REALTOR_SITTINGS, courses_for_path

LOGISTICS_COURSES = tuple(row["course"] for row in LOGISTICS_CURRICULUM)


def papers_for(subject, user):
    if subject.code == "realtor":
        path = getattr(user, "realtor_study_path", None)
        allowed = courses_for_path(path.path) if path else ()
        sittings = {
            suffix: (label, sitting["minutes"], sitting["courses"])
            for suffix, label, sitting in zip(
                ("1-1", "2-1", "2-2"), ("1차", "2차 1교시", "2차 2교시"), REALTOR_SITTINGS
            )
        }
    elif subject.code == "logistics":
        allowed = LOGISTICS_COURSES
        sittings = {"1": ("1교시", 120, LOGISTICS_COURSES[:3]),
                    "2": ("2교시", 80, LOGISTICS_COURSES[3:])}
    else:
        return {}

    directory = Path(settings.BASE_DIR) / "generated" / subject.code
    prefix = subject.code + "_"
    files = {file.stem.removeprefix(prefix) for file in directory.glob(prefix + "*.csv")}
    editions = {int(key.split("-")[0]) for key in files if key.split("-")[0].isascii()
                and key.split("-")[0].isdigit()}
    complete = [edition for edition in sorted(editions, reverse=True)
                if all(f"{edition}-{suffix}" in files for suffix in sittings)]
    return {
        f"{edition}-{suffix}": (f"{edition}회 변형 · {label}", minutes, courses)
        for edition in complete[:3]
        for suffix, (label, minutes, courses) in sittings.items()
        if set(courses).issubset(allowed)
    }


def load_paper(user, subject, key):
    spec = papers_for(subject, user).get(key)
    if not spec:
        raise ValueError("현재 학습 범위에서 선택할 수 없는 교시입니다.")
    title, minutes, courses = spec
    path = Path(settings.BASE_DIR) / "generated" / subject.code / f"{subject.code}_{key}.csv"
    error = "이 회차는 문항 구성을 다시 확인하고 있어요. 다른 연습을 선택해 주세요."
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            rows = list(csv.DictReader(source))
    except OSError as exc:
        raise ValueError(error) from exc
    if not rows or not {"문항ID", "번호", "사용여부"}.issubset(rows[0]):
        raise ValueError(error)
    ids = [row["문항ID"] for row in rows]
    size = 40 * len(courses)
    if len(rows) != size or len(set(ids)) != size:
        raise ValueError(error)
    eligible = Mission.objects.filter(subject=subject, external_id__in=ids, source_enabled=True,
        is_usable_for_set=True, question_type="choice_one").exclude(review_status=Mission.REVIEW_CONFIRMED_ERROR)
    eligible = eligible.annotate(seen=Exists(Attempt.objects.valid_for_learning().filter(
        user=user, mission_id=OuterRef("pk"))) | Exists(LearningExposure.objects.filter(user=user, mission_id=OuterRef("pk"))))
    bank = {m.external_id: m for m in eligible}
    ordered = []
    for index, row in enumerate(rows):
        mission = bank.get(row["문항ID"])
        if (row.get("사용여부", "").strip().upper() not in ("사용", "Y", "1", "TRUE") or row["번호"] != str(index + 1) or not mission or mission.course != courses[index // 40]
                or mission.correct_answer not in ("1", "2", "3", "4", "5")
                or len(mission.answer_schema.splitlines()) != 5
                or (subject.code == "realtor" and key.endswith("-2-2") and not mission.chapter_code.startswith("RE05" if index < 24 else "RE06"))):
            raise ValueError(error)
        ordered.append(mission)
    return title, minutes, ordered
