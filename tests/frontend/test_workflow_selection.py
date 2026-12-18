import time

from helpers import parse_multipart, paper_from_post, question_payload

PRACTICE_URL = "/whiteboard?topic=integration&track=SPECIALIST&mode=practice&auto=1&skill=integration_by_parts"


def _install_mock(browser, base_url):
    state = {"test_posts": [], "gen_posts": [], "next_test_id": "TST-NEW1"}

    def handler(url, method, post):
        if url.endswith("/tests") and method == "POST":
            state["test_posts"].append(post)
            paper = paper_from_post(post, state["next_test_id"])
            return paper
        if "/generate-question" in url:
            state["gen_posts"].append(post)
            return question_payload(len(state["gen_posts"]))
        if "/drafts/" in url:
            return None
        return None

    browser.reset(
        base_url,
        patterns=["*/tests*", "*/generate-question*", "*/drafts/*"],
        handler=handler,
    )
    return state


def test_dashboard_moves_topic_and_subtopic_selection_into_workflow_modals(browser, browser_base_url):
    _install_mock(browser, browser_base_url)

    assert browser.eval(
        "!document.getElementById('dashTopic') && !document.getElementById('dashTrack')"
    )
    assert browser.eval("typeof window.MM_populateSubtopicSelect === 'function'")
    assert browser.eval(
        "Array.from(document.getElementById('practiceTopicSelect').options).map(o => o.value)"
    ) == [
        "functions_and_graphs",
        "exponentials_logs_and_trig",
        "differentiation",
        "integration",
        "probability_and_statistics",
    ]
    assert browser.eval(
        "Array.from(document.getElementById('testTopicSelect').options).map(o => o.value)"
    ) == [
        "functions_and_graphs",
        "exponentials_logs_and_trig",
        "differentiation",
        "integration",
        "probability_and_statistics",
    ]
    # Closing via the cancel button hides the workflow dialog.
    browser.eval("document.getElementById('startPracticeBtn').click(); 1")
    assert browser.eval("!document.getElementById('practiceModal').hidden")
    browser.eval("document.getElementById('cancelPracticeModalBtn').click(); 1")
    assert browser.eval("document.getElementById('practiceModal').hidden")


def test_practice_workflow_sends_topic_track_and_subtopic(browser, browser_base_url):
    state = _install_mock(browser, browser_base_url)
    browser.eval("document.getElementById('startPracticeBtn').click(); 1")
    assert browser.eval("document.getElementById('practiceModalTitle').textContent") == "Start Practice"
    assert browser.eval("document.getElementById('beginPracticeBtn').textContent").startswith("Start Practice")

    # Default topic is Differentiation and subtopics are Methods entries.
    assert browser.eval(
        "Array.from(document.getElementById('practiceSubtopicSelect').options).map(o => o.value)"
    ) == [
        "",
        "power_and_linearity",
        "chain_rule",
        "product_rule",
        "quotient_rule",
        "chain_rule + product_rule",
        "chain_rule + quotient_rule",
    ]

    # Changing topic repopulates the subtopic dropdown.
    browser.eval(
        """(() => {
          const t = document.getElementById('practiceTopicSelect');
          t.value = 'integration';
          t.dispatchEvent(new Event('change'));
        })()"""
    )
    assert browser.eval(
        "Array.from(document.getElementById('practiceSubtopicSelect').options).map(o => o.value)"
    ) == ["", "antiderivative", "definite_integral", "area_calculation", "average_value"]

    # Specialist track shows both Methods and Specialist optgroups.
    browser.eval(
        """(() => {
          const tr = document.getElementById('practiceTrackSelect');
          tr.value = 'SPECIALIST';
          tr.dispatchEvent(new Event('change'));
          const s = document.getElementById('practiceSubtopicSelect');
          return [tr.value, s.querySelectorAll('optgroup').length];
        })()"""
    )
    assert browser.eval(
        "Array.from(document.getElementById('practiceSubtopicSelect').querySelectorAll('optgroup')).map(g => g.label)"
    ) == ["Core (Methods)", "Specialist Extensions"]
    browser.eval(
        "document.getElementById('practiceSubtopicSelect').value = 'integration_by_parts'; 1"
    )
    browser.eval("document.getElementById('beginPracticeBtn').click(); 1")
    browser.wait_for("location.pathname === '/whiteboard'")
    browser.wait_for("window.__wbSessionUsesSeries !== undefined")
    browser.wait_for("true")  # yield to the navigation's fetch queue
    deadline_ok = False
    for _ in range(60):
        if state["gen_posts"]:
            deadline_ok = True
            break
        browser.eval("1")
        time.sleep(0.1)
    assert deadline_ok, "Practice boot never requested /generate-question"
    fields = parse_multipart(state["gen_posts"][0])
    assert fields["topic"] == "integration"
    assert fields["track"] == "SPECIALIST"
    assert fields["target_sub_skill"] == "integration_by_parts"
    assert fields.get("mode", "practice") == "practice"

    query = browser.eval("location.search")
    assert "topic=integration" in query
    assert "track=SPECIALIST" in query
    assert "mode=practice" in query
    assert "skill=integration_by_parts" in query
    assert "test=1" not in query
    assert browser.eval(
        "[document.getElementById('topicSelect').value, document.getElementById('trackSelect').value, document.getElementById('subtopicSelect').value].join('|')"
    ) == "integration|SPECIALIST|integration_by_parts"
    assert not browser.eval("document.body.classList.contains('mm-session-exam')")
    assert browser.eval(
        "window.__wbSessionUsesSeries('practice') === false && window.__wbSessionUsesSeries('drill') === true && window.__wbSessionUsesSeries('sac') === true && window.__wbSessionUsesSeries('mock_exam') === true"
    )


def test_drill_requires_subtopic_and_launches_focused_series(browser, browser_base_url):
    state = _install_mock(browser, browser_base_url)
    browser.eval("document.getElementById('startDrillBtn').click(); 1")
    assert browser.eval("document.getElementById('practiceModalTitle').textContent") == "Start Drill"
    assert browser.eval("document.getElementById('beginPracticeBtn').textContent") == "Start Drill →"

    browser.eval("document.getElementById('beginPracticeBtn').click(); 1")
    assert browser.eval("location.pathname") == "/"
    assert browser.eval("!document.getElementById('practiceModalError').hidden")
    assert "specific subtopic" in browser.eval(
        "document.getElementById('practiceModalError').textContent"
    )

    browser.eval(
        """(() => {
          const t = document.getElementById('practiceTopicSelect');
          t.value = 'differentiation';
          t.dispatchEvent(new Event('change'));
          const s = document.getElementById('practiceSubtopicSelect');
          s.value = 'chain_rule';
          return 1;
        })()"""
    )
    browser.eval("document.getElementById('beginPracticeBtn').click(); 1")
    browser.wait_for("location.pathname === '/whiteboard'")
    browser.wait_for("document.querySelectorAll('.session-q-card').length === 10")
    for _ in range(80):
        if state["gen_posts"]:
            break
        browser.eval("1")
        time.sleep(0.1)
    assert state["gen_posts"], "Drill did not request a question"
    fields = parse_multipart(state["gen_posts"][0])
    assert fields["topic"] == "differentiation"
    assert fields["track"] == "METHODS"
    assert fields["target_sub_skill"] == "chain_rule"
    query = browser.eval("location.search")
    assert "mode=drill" in query
    assert "skill=chain_rule" in query


def test_take_test_modal_creates_shared_test_paper_and_propagates_skill(browser, browser_base_url):
    state = _install_mock(browser, browser_base_url)
    browser.eval("document.getElementById('openTestModalBtn').click(); 1")
    assert browser.eval("!document.getElementById('takeTestModal').hidden")
    assert browser.eval("document.getElementById('testIdInput').value") == ""

    browser.eval(
        """(() => {
          const type = document.getElementById('testTypeSelect');
          type.value = 'mock_exam';
          const track = document.getElementById('testTrackSelect');
          track.value = 'SPECIALIST';
          track.dispatchEvent(new Event('change'));
          const topic = document.getElementById('testTopicSelect');
          topic.value = 'exponentials_logs_and_trig';
          topic.dispatchEvent(new Event('change'));
          const sub = document.getElementById('testSubtopicSelect');
          sub.value = 'linear_trig_combination';
          return 1;
        })()"""
    )
    browser.eval("document.getElementById('beginTestBtn').click(); 1")
    browser.wait_for("location.pathname === '/whiteboard'")
    browser.wait_for("document.querySelectorAll('.session-q-card').length === 10")
    for _ in range(150):
        if len(state["gen_posts"]) >= 10 and state["test_posts"]:
            break
        browser.eval("1")
        time.sleep(0.1)
    assert len(state["test_posts"]) == 1
    create_fields = parse_multipart(state["test_posts"][0])
    assert create_fields["mode"] == "mock_exam"
    assert create_fields["topic"] == "exponentials_logs_and_trig"
    assert create_fields["track"] == "SPECIALIST"
    assert create_fields["target_sub_skill"] == "linear_trig_combination"
    assert create_fields["exam_type"] == "short-answer"
    assert create_fields["total"] == "10"

    query = browser.eval("location.search")
    assert "mode=mock_exam" in query
    assert "topic=exponentials_logs_and_trig" in query
    assert "track=SPECIALIST" in query
    assert "skill=linear_trig_combination" in query
    assert "test=1" in query
    assert "test_id=TST-NEW1" in query

    assert len(state["gen_posts"]) == 10
    for post in state["gen_posts"]:
        fields = parse_multipart(post)
        assert fields["test_id"] == "TST-NEW1"
        assert fields["target_sub_skill"] == "linear_trig_combination"
        assert fields["topic"] == "exponentials_logs_and_trig"
        assert fields["track"] == "SPECIALIST"
        assert fields["session_id"]
        assert fields["question_index"] in {str(i) for i in range(10)}
    assert sorted(parse_multipart(p)["question_index"] for p in state["gen_posts"]) == [str(i) for i in range(10)]

    # Mock Exam gets indigo/sky exam skin distinct from SAC and Practice.
    classes = browser.eval("document.body.className")
    assert "mm-session-exam" in classes
    assert "mm-session-mock" in classes
    assert "mm-session-timed" in classes
    assert "mm-session-sac" not in classes
    assert browser.eval(
        "getComputedStyle(document.getElementById('sessionTimer')).color"
    ) == "rgb(125, 211, 252)"
    assert browser.eval(
        "getComputedStyle(document.querySelector('#mmSplitLeftPane .mm-pane-hdr h3')).color"
    ) == "rgb(125, 211, 252)"


def test_shared_test_id_reuses_stored_paper_and_rejects_unavailable_paper(browser, browser_base_url):
    state = {"gen_posts": [], "test_gets": [], "test_posts": [], "mode": "available"}

    def handler(url, method, post):
        if "/tests/" in url and method == "GET":
            state["test_gets"].append(url)
            if state["mode"] == "missing":
                return (404, "application/json", {"detail": "Test paper not found."})
            if state["mode"] == "unavailable":
                return {
                    "test_id": "TST-SHARED",
                    "available": False,
                    "mode": "sac",
                    "topic": "integration",
                    "track": "METHODS",
                    "exam_type": "short-answer",
                    "target_sub_skill": "",
                }
            return {
                "test_id": "TST-SHARED",
                "available": True,
                "mode": "sac",
                "topic": "integration",
                "track": "SPECIALIST",
                "exam_type": "multiple-choice",
                "target_sub_skill": "integration_by_parts",
            }
        if url.endswith("/tests") and method == "POST":
            state["test_posts"].append(post)
            return paper_from_post(post, "SHOULD-NOT-HAPPEN")
        if "/generate-question" in url:
            state["gen_posts"].append(post)
            return question_payload(len(state["gen_posts"]), topic="integration", track="SPECIALIST")
        return None

    browser.reset(
        browser_base_url,
        patterns=["*/tests*", "*/generate-question*", "*/drafts/*"],
        handler=handler,
    )

    # Unavailable shared id stays in the modal with an explanatory error.
    state["mode"] = "unavailable"
    browser.eval("document.getElementById('openTestModalBtn').click(); 1")
    browser.eval(
        "document.getElementById('testIdInput').value = ' TST-SHARED '; document.getElementById('beginTestBtn').click(); 1"
    )
    browser.wait_for("!document.getElementById('testModalError').hidden")
    assert "already been attempted" in browser.eval(
        "document.getElementById('testModalError').textContent"
    )
    assert browser.eval("location.pathname") == "/"
    assert state["test_gets"] == [f"{browser_base_url}/tests/TST-SHARED"]
    assert browser.eval("document.getElementById('beginTestBtn').disabled") is False
    assert browser.eval("document.getElementById('beginTestBtn').textContent").startswith("Start")

    # Missing shared id reports test not found.
    state["mode"] = "missing"
    browser.eval("document.getElementById('beginTestBtn').click(); 1")
    browser.wait_for(
        "document.getElementById('testModalError').textContent.includes('not found')"
    )
    assert browser.eval("location.pathname") == "/"

    # Available shared paper overrides modal selections and never creates a new paper.
    state["mode"] = "available"
    browser.eval(
        """(() => {
          const type = document.getElementById('testTypeSelect');
          type.value = 'mock_exam';
          const topic = document.getElementById('testTopicSelect');
          topic.value = 'differentiation';
          topic.dispatchEvent(new Event('change'));
          document.getElementById('testTrackSelect').value = 'METHODS';
          return 1;
        })()"""
    )
    browser.eval("document.getElementById('beginTestBtn').click(); 1")
    browser.wait_for("location.pathname === '/whiteboard'")
    browser.wait_for("document.querySelectorAll('.session-q-card').length === 10")
    for _ in range(120):
        if len(state["gen_posts"]) >= 10:
            break
        browser.eval("1")
        time.sleep(0.1)
    assert state["test_posts"] == []
    assert len(state["gen_posts"]) == 10
    for post in state["gen_posts"]:
        fields = parse_multipart(post)
        assert fields["test_id"] == "TST-SHARED"
        assert fields["topic"] == "integration"
        assert fields["track"] == "SPECIALIST"
        assert fields["target_sub_skill"] == "integration_by_parts"
        assert fields["exam_type"] == "multiple-choice"
    query = browser.eval("location.search")
    assert "mode=sac" in query
    assert "topic=integration" in query
    assert "track=SPECIALIST" in query
    assert "skill=integration_by_parts" in query
    assert "exam_type=multiple-choice" in query
    assert "test_id=TST-SHARED" in query
    classes = browser.eval("document.body.className")
    assert "mm-session-sac" in classes and "mm-session-exam" in classes
    assert "mm-session-mock" not in classes
    assert not browser.errors
