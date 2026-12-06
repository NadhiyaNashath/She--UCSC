"""Follow-up questions: model-written, checked in code, fixed fallbacks, choice-only answers that
re-run the analysis once (migration 022)."""

import json
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.incident_analysis import followup_questions as fq
from app.agents.incident_analysis.followup_questions import (
    FollowupDraft, GroqFollowupQuestionWriter, build_followup_questions, check_draft, issue_followup_questions,
    question_language,
)
from app.agents.incident_analysis.schemas import REPORTER_ANSWERS_RULE, ReporterAnswer
from app.agents.incident_analysis.severity_assessor import GroqSeverityAssessor
from app.core.auth import CurrentUser
from app.modules.reports import router as router_module
from app.modules.reports.prepare import get_country, reporting_policy
from app.modules.reports.provider_tools import GroqIncidentAnalysisClassifier
from app.modules.reports.repository import ReportAnalysisRepository, ReportRepository, ReportRepositoryError
from app.shared.schemas.reporting import FollowupAnswersPayload, FollowupSkippedPayload, ReportScope
from main import create_app
from severity_support import severity_result
from test_reporting_incident_analysis_classifier import ENGLISH, OUTPUT, SOURCE, _chat, _settings

MIGRATION = Path(__file__).parents[1] / "app/db/migrations/022_followup_questions.sql"
REPORT_ID = UUID("00000000-0000-4000-8000-0000000000d1")
SET_ID = UUID("00000000-0000-4000-8000-0000000000d2")
KEY = "00000000-0000-4000-8000-0000000000d3"
TRAVELLER = {"X-Dev-Role": "traveller"}


def draft(*questions):
    return FollowupDraft.model_validate({"questions": list(questions)})


def question(field="time", prompt="When did it happen?", prompt_en=None, options=(("Morning", None), ("Night", None))):
    return {"field": field, "prompt": prompt, "prompt_en": prompt_en or prompt,
            "options": [{"label": label, "label_en": label_en or label} for label, label_en in options]}


# --- checks on model output ----------------------------------------------------------------


def test_a_clean_draft_passes():
    check_draft(draft(question()), ["time"], "en")


@pytest.mark.parametrize("bad,missing,language", [
    (draft(question(field="location")), ["time"], "en"),                              # not a missing detail
    (draft(question(), question()), ["time"], "en"),                                  # two for one detail
    (draft(question(prompt="See www.example.com for help")), ["time"], "en"),         # link
    (draft(question(prompt="Call 0771234567 now?")), ["time"], "en"),                 # number
    (draft(question(prompt="Email us at a@b.lk?")), ["time"], "en"),                  # email
    (draft(question(prompt="What is his name?")), ["time"], "en"),                    # identity
    (draft(question(prompt="Can you share your phone?")), ["time"], "en"),            # contact
    (draft(question(prompt="When did it happen?")), ["time"], "si"),                  # English for a Sinhala report
    (draft(question(options=(("Morning", None), ("morning", None))), ), ["time"], "en"),  # duplicate options
    (draft(question(options=(("Morning", None), ("Not sure", None))), ), ["time"], "en"),  # app adds Not sure
])
def test_unsafe_or_off_topic_drafts_are_rejected(bad, missing, language):
    with pytest.raises(ValueError):
        check_draft(bad, missing, language)


def test_sinhala_and_tamil_need_their_own_script_and_an_english_copy():
    sinhala = question(prompt="මෙය සිදු වූයේ කවදාද?",
                       prompt_en="When did it happen?",
                       options=(("උදෑසන", "Morning"), ("රාත්‍රී", "Night")))
    check_draft(draft(sinhala), ["time"], "si")
    with pytest.raises(ValueError):
        check_draft(draft({**sinhala, "prompt_en": sinhala["prompt"]}), ["time"], "si")


@pytest.mark.parametrize("report_language,expected", [
    ("si", "si"), ("ta", "ta"), ("en", "en"), ("si_en", "en"), ("ta_en", "en"), ("unknown", "en"), (None, "en"),
])
def test_question_language(report_language, expected):
    assert question_language(report_language) == expected


def test_every_template_passes_the_same_checks_in_every_language():
    for field, languages in fq.TEMPLATES.items():
        for language in ("en", "si", "ta"):
            prompt, labels = languages[language]
            prompt_en, labels_en = languages["en"]
            check_draft(draft({"field": field, "prompt": prompt, "prompt_en": prompt_en, "options": [
                {"label": a, "label_en": b} for a, b in zip(labels, labels_en)]}), [field], language)


# --- building questions --------------------------------------------------------------------


class Writer:
    def __init__(self, result):
        self.result, self.calls = result, []

    async def write(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class Log:
    def __init__(self):
        self.lines = []

    def warning(self, message, *args):
        self.lines.append(message % args)

    info = warning


@pytest.mark.asyncio
async def test_model_questions_get_a_not_sure_option_and_an_english_copy():
    issued = await build_followup_questions(
        english_text=ENGLISH, incident_type="stalking", missing_details=["time"], report_language="en",
        writer=Writer(draft(question())))
    assert issued.source == "model" and len(issued.questions) == 1
    shown = issued.questions[0]
    assert shown.answer_type == "single_choice" and shown.skippable is True and shown.language == "en"
    assert [o.option_id for o in shown.options] == ["o1", "o2", "not_sure"]
    assert issued.questions_en[0]["field"] == "time"
    assert issued.questions_en[0]["question_id"] == str(shown.question_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("result", [RuntimeError("provider down"), draft(question(prompt="What is his name?"))])
async def test_a_failed_or_unsafe_draft_falls_back_to_fixed_questions_and_logs_no_model_text(result):
    log = Log()
    issued = await build_followup_questions(
        english_text=ENGLISH, incident_type="stalking", missing_details=["time", "witnesses"],
        report_language="ta", writer=Writer(result), logger=log)
    assert issued.source == "template" and [q["field"] for q in issued.questions_en] == ["time", "witnesses"]
    assert issued.questions[0].prompt == fq.TEMPLATES["time"]["ta"][0]
    assert "name" not in " ".join(log.lines) and log.lines[0].startswith("followup_questions_fallback reason=")


@pytest.mark.asyncio
async def test_at_most_three_questions_in_order_of_usefulness_and_none_when_nothing_is_missing():
    issued = await build_followup_questions(
        english_text=ENGLISH, incident_type="other", report_language="en", writer=None,
        missing_details=["witnesses", "location", "time", "what_happened", "offender_description"])
    assert [q["field"] for q in issued.questions_en] == ["what_happened", "time", "location"]
    assert await build_followup_questions(english_text=ENGLISH, incident_type="other", missing_details=[],
                                          report_language="en") is None


@pytest.mark.asyncio
async def test_the_writer_sends_the_report_as_data_and_parses_the_reply():
    bodies = []

    def provider(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=_chat(json.dumps({"questions": [question()]})))

    writer = GroqFollowupQuestionWriter(_settings(), transport=httpx.MockTransport(provider))
    result = await writer.write(english_text=ENGLISH, incident_type="stalking", missing_details=["time"], language="en")
    assert result.questions[0].field == "time"
    assert bodies[0]["messages"][0]["content"] == fq.FOLLOWUP_QUESTIONS_SYSTEM_PROMPT
    assert json.loads(bodies[0]["messages"][1]["content"]) == {
        "report_text": ENGLISH, "incident_type": "stalking", "missing_details": ["time"], "language": "en"}


# --- issuing after the analysis ------------------------------------------------------------


class IssueRepository:
    def __init__(self, inputs=None, *, read_error=None, issued=True):
        self.inputs, self.read_error, self.issued, self.stored = inputs, read_error, issued, []

    def get_followup_inputs(self, *args):
        if self.read_error:
            raise self.read_error
        return self.inputs

    def issue_report_followups(self, report_id, country, region, questions, questions_en):
        self.stored.append((questions, questions_en))
        return self.issued


INPUTS = {"english_text": ENGLISH, "language": "si", "incident_type": "stalking", "missing_details": ["time"]}


@pytest.mark.asyncio
async def test_issuing_stores_round_one_once():
    repository, writer = IssueRepository(INPUTS), Writer(RuntimeError("down"))
    assert await issue_followup_questions(REPORT_ID, "lk", "western", repository=repository, writer=writer,
                                          logger=Log()) == "issued"
    questions, questions_en = repository.stored[0]
    assert questions[0]["language"] == "si" and questions_en[0]["field"] == "time"
    repository.issued = False
    assert await issue_followup_questions(REPORT_ID, "lk", "western", repository=repository, writer=writer,
                                          logger=Log()) == "already_issued"


@pytest.mark.asyncio
async def test_nothing_is_written_when_no_questions_are_needed_or_the_database_is_not_ready():
    writer = Writer(draft(question()))
    assert await issue_followup_questions(REPORT_ID, "lk", "western", repository=IssueRepository(None),
                                          writer=writer, logger=Log()) == "not_needed"
    assert await issue_followup_questions(
        REPORT_ID, "lk", "western", repository=IssueRepository(read_error=ReportRepositoryError("repository_unavailable")),
        writer=writer, logger=Log()) == "unavailable"
    assert writer.calls == []


@pytest.mark.asyncio
async def test_no_time_question_when_the_reporter_already_chose_a_time():
    writer = Writer(RuntimeError("down"))
    # Time was the only gap: nothing is asked, so the app says the report covers everything.
    only_time = IssueRepository({**INPUTS, "missing_details": ["time"], "time_given": True})
    assert await issue_followup_questions(REPORT_ID, "lk", "western", repository=only_time, writer=writer,
                                          logger=Log()) == "not_needed"
    assert only_time.stored == []
    # Other gaps are still asked about, without the time.
    more = IssueRepository({**INPUTS, "missing_details": ["time", "location", "witnesses"], "time_given": True})
    assert await issue_followup_questions(REPORT_ID, "lk", "western", repository=more, writer=writer,
                                          logger=Log()) == "issued"
    assert [question["field"] for question in more.stored[0][1]] == ["location", "witnesses"]


def test_only_a_chosen_time_is_dropped_from_the_missing_details():
    from app.agents.incident_analysis.followup_questions import still_missing
    assert still_missing(["time", "location"], time_given=True) == ["location"]
    assert still_missing(["time", "location"], time_given=False) == ["time", "location"]


# --- the analysis reads the answers --------------------------------------------------------

ANSWERS = (ReporterAnswer(field="what_happened", question="Which best describes what happened?",
                          answer="Physically hurt"),)


@pytest.mark.asyncio
async def test_answers_reach_the_classifier_with_their_rule_only_when_present():
    bodies = []

    def provider(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=_chat(json.dumps(OUTPUT)))

    classifier = GroqIncidentAnalysisClassifier(_settings(), transport=httpx.MockTransport(provider))
    common = {"english_text": ENGLISH, "redacted_source_text": SOURCE, "subject": "me", "time_period": "night"}
    await classifier.classify(**common)
    await classifier.classify(**common, reporter_answers=ANSWERS)
    plain, answered = bodies
    assert "reporter_answers" not in json.loads(plain["messages"][1]["content"])
    assert "reporter_answers" not in plain["messages"][0]["content"]
    assert json.loads(answered["messages"][1]["content"])["reporter_answers"] == [ANSWERS[0].model_dump()]
    assert answered["messages"][0]["content"] == plain["messages"][0]["content"] + REPORTER_ANSWERS_RULE


@pytest.mark.asyncio
async def test_answers_reach_the_severity_assessor():
    bodies = []

    def provider(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=_chat(json.dumps(severity_result("high"))))

    assessor = GroqSeverityAssessor(_settings(), transport=httpx.MockTransport(provider))
    await assessor.assess(report_text=ENGLISH, incident_type="assault", red_flags=[], reporter_answers=ANSWERS)
    assert json.loads(bodies[0]["messages"][1]["content"])["reporter_answers"] == [ANSWERS[0].model_dump()]
    assert "reporter_answers, when present" in bodies[0]["messages"][0]["content"]


# --- repository ----------------------------------------------------------------------------


class TableDb:
    """Chainable Supabase double: each table() call takes the next queued result for that table."""

    def __init__(self, tables=None, rpc=None):
        self.tables, self.rpc_result, self.calls = {k: list(v) for k, v in (tables or {}).items()}, rpc, []
        self._table = None

    def table(self, name):
        self._table = name
        self.calls.append(("table", name))
        return self

    def rpc(self, name, args):
        self._table = None
        self.calls.append(("rpc", name, args))
        return self

    def __getattr__(self, name):
        def chain(*args, **kwargs):
            self.calls.append((name, args))
            return self
        return chain

    def execute(self):
        if self._table is None:
            return SimpleNamespace(data=self.rpc_result)
        return SimpleNamespace(data=self.tables[self._table].pop(0))


def owner_repository(db):
    user = CurrentUser(id="00000000-0000-4000-8000-0000000000c1", role="traveller", email="fictional@example.invalid")
    return ReportRepository(user, reporting_policy(get_country("lk")), client=db)


SCOPE = ReportScope(country="lk", region="western")
SHOWN = fq.template_questions(["time"], "en")


def test_followup_state_ready_complete_pending_and_unavailable():
    ready = [{"id": str(SET_ID), "round": 1, "state": "ready",
              "questions": [q.model_dump(mode="json") for q in SHOWN.questions]}]
    state = owner_repository(TableDb({"report_owners": [[{"report_id": str(REPORT_ID)}]],
                                      "report_followups": [ready]})).get_followup_state(SCOPE, REPORT_ID)
    assert state.state == "ready" and state.round == 1 and state.question_set_id == SET_ID
    assert len(state.questions) == 1

    answered = [{**ready[0], "state": "answered"}]
    state = owner_repository(TableDb({"report_owners": [[{"report_id": "x"}]],
                                      "report_followups": [answered]})).get_followup_state(SCOPE, REPORT_ID)
    assert (state.state, state.rounds_used, state.questions) == ("complete", 1, [])

    for analysis, expected in (([{"state": "pending", "missing_details": []}], "pending"),
                               ([{"state": "completed", "missing_details": []}], "complete"),
                               ([{"state": "completed", "missing_details": ["time"]}], "pending"),
                               ([{"state": "failed", "missing_details": []}], "unavailable")):
        state = owner_repository(TableDb({"report_owners": [[{"report_id": "x"}]], "report_followups": [[]],
                                          "report_analyses": [analysis]})).get_followup_state(SCOPE, REPORT_ID)
        assert state.state == expected


def test_followup_state_is_owner_only():
    with pytest.raises(ReportRepositoryError, match="report_not_found"):
        owner_repository(TableDb({"report_owners": [[]]})).get_followup_state(SCOPE, REPORT_ID)


def test_answers_are_read_through_the_english_copy_and_not_sure_is_dropped():
    english = SHOWN.questions_en
    question_id = english[0]["question_id"]
    db = TableDb({
        "report_additions": [[{"question_set_id": str(SET_ID), "payload": {"round": 1, "answers": [
            {"question_id": question_id, "option_id": "o4"}]}},
            {"question_set_id": str(SET_ID), "payload": {"round": 1, "answers": [
                {"question_id": question_id, "option_id": "not_sure"}]}}]],
        "report_followups": [[{"questions_en": english}], [{"questions_en": english}]],
    })
    answers = ReportAnalysisRepository(client=db)._reporter_answers({"p_report_id": str(REPORT_ID)}, "lk", "western")
    assert answers == [{"field": "time", "question": "Roughly what time of day did it happen?", "answer": "Night"}]


def test_issuing_calls_the_022_function():
    db = TableDb(rpc={"issued": True, "question_set_id": str(SET_ID)})
    issued = ReportAnalysisRepository(client=db).issue_report_followups(
        REPORT_ID, "lk", "western", [{"q": 1}], [{"e": 1}])
    assert issued is True
    assert db.calls[-1] == ("rpc", "issue_report_followups", {
        "p_report_id": str(REPORT_ID), "p_country": "lk", "p_region": "western",
        "p_questions": [{"q": 1}], "p_questions_en": [{"e": 1}]})


# --- API -----------------------------------------------------------------------------------


class RouteRepository:
    def __init__(self, *, created=True, error=None):
        self.created, self.error, self.additions = created, error, []

    def get_owned_report_scope(self, report_id):
        return SCOPE

    def get_followup_state(self, scope, report_id):
        return SimpleNamespace(model_dump=lambda **kw: {"report_id": str(report_id), "state": "pending",
                                                         "rounds_used": 0, "questions": []})

    def add_report_addition(self, scope, report_id, payload, *, idempotency_key, question_set_id=None):
        self.additions.append((payload, idempotency_key, question_set_id))
        if self.error:
            raise self.error
        return {"addition_id": str(uuid4()), "created": self.created}


def post_answers(monkeypatch, repository, body, enqueued):
    monkeypatch.setattr(router_module, "build_report_repository", lambda user: repository)
    monkeypatch.setattr(router_module, "enqueue_job", lambda *args: enqueued.append(args))
    with TestClient(create_app()) as client:
        return client.post(f"/reports/{REPORT_ID}/followups/answers", json=body,
                           headers={**TRAVELLER, "Idempotency-Key": KEY})


def answers_body(**changes):
    return {"question_set_id": str(SET_ID), "round": 1, "skip_round": False,
            "answers": [{"question_id": str(uuid4()), "option_id": "o1"}], **changes}


def test_get_followups_is_owner_bound_and_not_cached(monkeypatch):
    monkeypatch.setattr(router_module, "build_report_repository", lambda user: RouteRepository())
    with TestClient(create_app()) as client:
        response = client.get(f"/reports/{REPORT_ID}/followups", headers=TRAVELLER)
        assert response.status_code == 200 and response.json()["state"] == "pending"
        assert response.headers["cache-control"] == "no-store"
        assert client.get(f"/reports/{REPORT_ID}/followups").status_code == 401


def test_answers_are_stored_as_choices_and_rerun_the_analysis(monkeypatch):
    repository, enqueued = RouteRepository(), []
    response = post_answers(monkeypatch, repository, answers_body(), enqueued)
    assert response.status_code == 201 and response.json()["kind"] == "followup_answers"
    payload, key, set_id = repository.additions[0]
    assert isinstance(payload, FollowupAnswersPayload) and payload.answers[0].option_id == "o1"
    assert key == UUID(KEY) and set_id == SET_ID
    assert len(enqueued) == 1 and enqueued[0][0] == "report_analysis"


def test_a_skip_closes_the_questions_without_a_rerun(monkeypatch):
    repository, enqueued = RouteRepository(), []
    response = post_answers(monkeypatch, repository, answers_body(skip_round=True, answers=[]), enqueued)
    assert response.status_code == 201 and response.json()["kind"] == "followup_skipped"
    assert isinstance(repository.additions[0][0], FollowupSkippedPayload) and enqueued == []


def test_free_text_answers_are_refused(monkeypatch):
    repository, enqueued = RouteRepository(), []
    body = answers_body(answers=[{"question_id": str(uuid4()), "text": "Fictional typed answer."}])
    response = post_answers(monkeypatch, repository, body, enqueued)
    assert response.status_code == 422 and repository.additions == [] and enqueued == []


def test_a_retry_replays_without_a_second_rerun(monkeypatch):
    repository, enqueued = RouteRepository(created=False), []
    response = post_answers(monkeypatch, repository, answers_body(), enqueued)
    assert response.status_code == 200 and enqueued == []


@pytest.mark.parametrize("code,status,api_code", [
    ("question_set_closed", 409, "FOLLOWUP_ROUND_CLOSED"), ("question_set_mismatch", 409, "QUESTION_SET_STALE"),
    ("question_set_not_found", 404, "RESOURCE_NOT_FOUND"), ("report_withdrawn", 409, "REPORT_WITHDRAWN"),
])
def test_question_set_errors_are_mapped(monkeypatch, code, status, api_code):
    response = post_answers(monkeypatch, RouteRepository(error=ReportRepositoryError(code)), answers_body(), [])
    assert response.status_code == status and response.json()["error"]["code"] == api_code


# --- migration -----------------------------------------------------------------------------


def compact(text):
    return re.sub(r"\s+", " ", text)


def test_migration_issues_round_one_once_and_reruns_on_answers_only():
    sql = compact(MIGRATION.read_text(encoding="utf-8"))
    assert "on conflict (report_id, round) do nothing" in sql
    assert "values (p_report_id, p_country, p_region, 1, 'ready', p_questions, p_questions_en)" in sql
    assert "if new.kind not in ('tap_details', 'followup_answers') then return new;" in sql
    assert "check (reanalysis_reason in ('tap_details', 'followup_answers'))" in sql
    assert "a.analysis_round < 3" in sql and "reanalysis_reason = new.kind" in sql
    assert ("revoke all on function public.issue_report_followups(uuid, text, text, jsonb, jsonb) "
            "from public, anon, authenticated") in sql
    assert "new.questions_en := '[]'::jsonb" in sql


# --- the job and the live pipeline ---------------------------------------------------------


@pytest.mark.asyncio
async def test_the_job_passes_answers_to_the_classifier_and_the_assessor_only_when_given():
    from app.agents.incident_analysis.severity_assessor import MockSeverityAssessor
    from app.modules.reports.analysis_review import MockIncidentAnalysisReviewer, MockIncidentAnalysisReviser
    from test_reporting_incident_analysis_review import (
        REPORT_ID as JOB_REPORT, CapturedLogger, FakeClassifier, FakeRepository, analysis, assessment, make_job)

    for answers in (ANSWERS, ()):
        repository, classifier = FakeRepository(), FakeClassifier(analysis(severity="medium"))
        repository.report.reporter_answers = answers
        assessor = MockSeverityAssessor([assessment("medium")])
        await make_job(repository, classifier, assessor, MockIncidentAnalysisReviewer(),
                       MockIncidentAnalysisReviser(), CapturedLogger(), critic_enabled=False)(JOB_REPORT, "lk", "western")
        if answers:
            assert classifier.calls[0]["reporter_answers"] == ANSWERS
            assert assessor.calls[0]["reporter_answers"] == ANSWERS
        else:
            assert "reporter_answers" not in classifier.calls[0] and "reporter_answers" not in assessor.calls[0]


@pytest.mark.asyncio
async def test_the_pipeline_issues_questions_after_every_analysis_run(monkeypatch):
    from app.agents.orchestrator import report_pipeline

    ran, issued = [], []

    async def graph(*args):
        ran.append(args)

    async def issue(*args, **kwargs):
        issued.append(args)
        raise RuntimeError("never stops the pipeline")

    monkeypatch.setattr(report_pipeline, "run_report_graph", graph)
    monkeypatch.setattr(fq, "issue_followup_questions", issue)
    await report_pipeline.run_report_analysis(REPORT_ID, "lk", "western")
    assert ran == [(REPORT_ID, "lk", "western")] and issued == [(REPORT_ID, "lk", "western")]


@pytest.mark.asyncio
async def test_the_model_writes_only_in_reviewed_languages(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setattr(fq, "get_settings", lambda: Settings(_env_file=None, report_followups_model_languages="en"))
    writer = Writer(draft(question()))
    sinhala = IssueRepository({**INPUTS, "language": "si"})
    assert await issue_followup_questions(REPORT_ID, "lk", "western", repository=sinhala, writer=writer,
                                          logger=Log()) == "issued"
    assert writer.calls == [] and sinhala.stored[0][0][0]["prompt"] == fq.TEMPLATES["time"]["si"][0]
    english = IssueRepository({**INPUTS, "language": "en"})
    await issue_followup_questions(REPORT_ID, "lk", "western", repository=english, writer=writer, logger=Log())
    assert len(writer.calls) == 1
