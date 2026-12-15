from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.models import UserEvent
from core.services.tax_entry_stats import record_stage
from core.services import tax_clinic as clinic
from core.services.trial_analytics import track_trial


def _choice(request):
    raw = request.POST.get("answer")
    return int(raw) if raw in ("0", "1", "2", "3") else None


@never_cache
@require_http_methods(["GET", "POST"])
def tax_clinic(request):
    run = request.session.get(clinic.SESSION_KEY)
    if run and run.get("version") != clinic.VERSION:
        request.session.pop(clinic.SESSION_KEY)
        run = None
    action = request.POST.get("action")
    if request.method == "POST" and action in ("start", "start_answer"):
        if run and (action == "start_answer" or run["step"] < clinic.EXERCISE_SIZE):
            return redirect("tax_clinic")
        answers = []
        if action == "start_answer":
            answer = _choice(request)
            if answer is None:
                return HttpResponseBadRequest("답을 하나 골라 주세요.")
            answers.append(answer)
        source = request.POST.get("source")
        run = {"id": uuid4().hex, "version": clinic.VERSION, "answers": answers, "step": 0,
               "source": source if source in ("naver", "topic", "home") else "direct"}
        request.session[clinic.SESSION_KEY] = run
        track_trial(request, clinic.trial_context(run), "start")
        if answers:
            record_stage(request, "home_answer" if request.POST.get("surface") == "home" else "clinic_answer", source)
            track_trial(request, clinic.trial_context(run), "first_answer")
        return redirect("tax_clinic")
    if request.method == "POST":
        if not run or request.POST.get("run") != run["id"]:
            return HttpResponseBadRequest("현재 체험을 다시 열어 주세요.")
        step = run["step"]
        if request.POST.get("step") != str(step):
            return redirect("tax_clinic")
        if action == "answer" and step < clinic.EXERCISE_SIZE and len(run["answers"]) == step:
            answer = _choice(request)
            if answer is None:
                return HttpResponseBadRequest("답을 하나 골라 주세요.")
            run["answers"].append(answer)
            if step == 0:
                record_stage(request, "clinic_answer", run["source"])
                track_trial(request, clinic.trial_context(run), "first_answer")
        elif action == "next" and step < clinic.EXERCISE_SIZE and len(run["answers"]) > step:
            run["step"] += 1
            if run["step"] == clinic.EXERCISE_SIZE:
                track_trial(request, clinic.trial_context(run), "complete")
        elif action == "save" and step == clinic.EXERCISE_SIZE:
            if not request.user.is_authenticated:
                if not run.get("pending_save"):
                    track_trial(request, clinic.trial_context(run), "save_click")
                run["pending_save"] = True
                request.session[clinic.SESSION_KEY] = run
                return redirect_to_login(reverse("tax_clinic"))
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=request.user.pk)
                if not clinic.plan_for(request.user):
                    UserEvent.objects.create(user=request.user, event_type=clinic.SAVED,
                        page="tax_clinic", metadata={"run": run["id"], "source": run["source"],
                        "version": clinic.VERSION, "review_case": clinic.review_case(run["answers"])})
                    track_trial(request, clinic.trial_context(run), "saved")
            run.pop("pending_save", None)
            request.session[clinic.SESSION_KEY] = run
            return redirect("tax_clinic_review")
        else:
            return redirect("tax_clinic")
        request.session[clinic.SESSION_KEY] = run
        return redirect("tax_clinic")

    source = request.GET.get("source")
    context = {"source": source, "run": run, "size": clinic.EXERCISE_SIZE}
    if not run:
        context["question"] = clinic.question(0)
    if run:
        step = run["step"]
        if step < clinic.EXERCISE_SIZE:
            context["question"] = clinic.question(step)
            if len(run["answers"]) > step:
                context["outcome"] = clinic.outcome(step, run["answers"][step])
        else:
            outcomes = [clinic.outcome(i, answer) for i, answer in enumerate(run["answers"])]
            amount_score = sum(row["amount_ok"] for row in outcomes)
            term_score = sum(row["term_ok"] for row in outcomes)
            context.update(
                amount_score=amount_score, term_score=term_score,
                amount_missed=clinic.EXERCISE_SIZE - amount_score,
                term_missed=clinic.EXERCISE_SIZE - term_score,
                outcomes=outcomes, plan=clinic.plan_for(request.user),
            )
    return render(request, "core/tax_clinic.html", context)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def tax_clinic_review(request):
    plan = clinic.plan_for(request.user)
    if not plan:
        return redirect("tax_clinic")
    status = clinic.plan_status(plan)
    stage = request.GET.get("check", "review")
    transfer = stage == "transfer"
    case = clinic.EXERCISE_SIZE if transfer else plan.metadata["review_case"]
    open_stage = status["transfer_open"] if transfer else status["review_open"]
    event_type = clinic.TRANSFERRED if transfer else clinic.REVIEWED
    submitted = status["transfer"] if transfer else status["review"]
    if request.method == "POST":
        answer = _choice(request)
        if answer is None or request.POST.get("plan") != str(plan.pk) or not open_stage:
            return HttpResponseBadRequest("복습할 수 있는 문제를 다시 열어 주세요.")
        if not submitted:
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=request.user.pk)
                if not UserEvent.objects.filter(user=request.user, event_type=event_type, metadata__plan=plan.pk).exists():
                    UserEvent.objects.create(user=request.user, event_type=event_type, page="tax_clinic",
                                             metadata={"plan": plan.pk, "answer": answer})
                    track_trial(request, clinic.trial_context({"id": plan.metadata["run"], "source": plan.metadata["source"]}),
                                "clinic_transfer" if transfer else "clinic_review")
        return redirect(reverse("tax_clinic_review") + ("?check=transfer" if transfer else ""))
    return render(request, "core/tax_clinic_review.html", {
        "plan": plan, "status": status, "transfer": transfer,
        "question": clinic.question(case) if open_stage else None,
        "outcome": clinic.outcome(case, submitted.metadata["answer"]) if submitted else None,
    })
