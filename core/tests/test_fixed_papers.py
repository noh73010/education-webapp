import csv
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from core.models import Mission, Subject, RealtorStudyPath
from core.services.exam_modes import create_mode_exam
from core.services.realtor_curriculum import normalize_realtor_course


class FixedPaperTests(TestCase):
    def test_fixed_order_and_no_substitution_if_original_question_is_missing(self):
        user = get_user_model().objects.create_user("paper-order")
        subject = Subject.objects.get(code="realtor")
        RealtorStudyPath.objects.create(user=user, path="first")
        path = Path(settings.BASE_DIR) / "generated/realtor/realtor_36-1-1.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        # Reverse insertion order so ordering by pk cannot accidentally pass.
        for row in reversed(rows):
            Mission.objects.create(subject=subject, external_id=row["문항ID"],
                course=normalize_realtor_course(row["과목"]), question_type="choice_one",
                prompt=row["문제"], correct_answer=row["정답"],
                answer_schema="\n".join(f"{n}|{row[f'보기{n}']}" for n in range(1, 6)))
        exam = create_mode_exam(user, subject, "paper", "36-1-1")
        self.assertEqual((exam.total_questions, exam.time_limit_min), (80, 100))
        self.assertEqual(list(exam.items.order_by("order_no").values_list("mission__external_id", flat=True)),
                         [row["문항ID"] for row in rows])
        Mission.objects.filter(external_id=rows[4]["문항ID"]).update(source_enabled=False)
        with self.assertRaises(ValueError):
            create_mode_exam(user, subject, "paper", "36-1-1")
