import time

from helpers import (
    finish_test_response,
    paper_from_post,
    parse_multipart,
    question_payload,
    submission_response,
)


def _test_url(base_url, test_id=None, mode="sac"):
    url = (
        base_url
        + f"/whiteboard?topic=differentiation&track=METHODS&mode={mode}&auto=1&test=1"
    )
    if test_id:
        url += "&test_id=" + test_id
    return url


def _install_test_mocks(browser, base_url, test_id=None):
    state = {
        "generations": [],
        "test_submits": [],
        "finish": [],
        "validations": [],
        "worked_solutions": [],
        "papers": [],
    }

    def handler(url, method, post):
        if "/generate-question" in url:
            state["generations"].append(post)
            fields = parse_multipart(post)
            idx = int(fields.get("question_index", len(state["generations"]) - 1))
            return question_payload(
                idx + 1,
                topic=fields.get("topic", "differentiation"),
                track=fields.get("track", "METHODS"),
            )
        if "/test-submit" in url:
            state["test_submits"].append(post)
            return submission_response(len(state["test_submits"]))
        if "/finish-test" in url:
            state["finish"].append(post)
            if not state["test_submits"]:
                return (
                    404,
                    "application/json",
                    {"detail": "No saved submissions for this test."},
                )
            return finish_test_response(state["test_submits"])
        if "/vcaa-worked-solution" in url:
            state["worked_solutions"].append(post)
            return (500, "application/json", {"detail": "Locked during test"})
        if "/validate-stream" in url:
            state["validations"].append(post)
            return (500, "text/event-stream", "event: error\ndata: {}\n\n")
        if url.endswith("/tests") and method == "POST":
            state["papers"].append(post)
            return paper_from_post(post, test_id or "TST-CREATED")
        return None

    browser.reset(
        base_url,
        patterns=[
            "*/generate-question*",
            "*/test-submit*",
            "*/finish-test*",
            "*/vcaa-worked-solution*",
            "*/validate-stream*",
            "*/tests*",
            "*/drafts/*",
        ],
        handler=handler,
    )
    return state


def _wait_ready(browser, timeout=15):
    browser.wait_for(
        "(() => { const s = JSON.parse(localStorage.getItem('mm_active_test_series_v1')||'null'); "
        "return !!(s && s.prepared && s.questions.length === 10 && "
        "s.questions.every(q => !!q.data)); })()",
        timeout=timeout,
    )
    browser.wait_for("document.querySelectorAll('.session-q-card').length === 10")
    browser.wait_for(
        "!document.querySelectorAll('.session-q-card .session-q-pill')[9].textContent.includes('Preparing')"
    )


def _wait_question(browser, number, timeout=12):
    browser.wait_for(
        f"document.getElementById('genQuestionText').textContent.includes('Question {number}:')",
        timeout=timeout,
    )
    browser.wait_for(
        f"window.__currentQuestion && "
        f"window.__currentQuestion.question_text.includes('Question {number}:')",
        timeout=timeout,
    )


def _draw_ink(browser):
    browser.eval(
        """(() => {
          const canvas = document.getElementById('boardCanvas');
          const r = canvas.getBoundingClientRect();
          const sx = r.left + r.width * 100 / 900;
          const sy = r.top + r.height * 400 / 1100;
          const ex = r.left + r.width * 360 / 900;
          const ey = r.top + r.height * 430 / 1100;
          const opts = (x, y) => ({
            bubbles: true, cancelable: true, pointerId: 7, pointerType: 'mouse',
            isPrimary: true, button: 0, buttons: 1, clientX: x, clientY: y,
          });
          canvas.dispatchEvent(new PointerEvent('pointerdown', opts(sx, sy)));
          for (let i = 1; i <= 6; i++) {
            window.dispatchEvent(new PointerEvent('pointermove', opts(
              sx + (ex - sx) * i / 6, sy + (ey - sy) * i / 6
            )));
          }
          window.dispatchEvent(new PointerEvent('pointerup', opts(ex, ey)));
          return 1;
        })()"""
    )
    browser.wait_for("window.__wbHasMainInk() === true")
    browser.wait_for("window.__wbHasMainInk() === true && window.Whiteboard.hasSubmissionInk() === true")


def _click_card(browser, index):
    browser.eval(f"document.querySelectorAll('.session-q-card')[{index}].click(); 1")
    browser.wait_for(
        f"document.querySelectorAll('.session-q-card')[{index}].classList.contains('active')"
    )


def test_test_mode_shows_all_ten_cards_locks_hints_and_switches_workspaces_without_submitting(browser, browser_base_url):
    state = _install_test_mocks(browser, browser_base_url, test_id="TST-LIVE1")
    browser.navigate(_test_url(browser_base_url, "TST-LIVE1"))
    _wait_ready(browser)
    _wait_question(browser, 1)

    assert len(state["generations"]) == 10
    fields = [parse_multipart(post) for post in state["generations"]]
    assert sorted(f["question_index"] for f in fields) == [str(i) for i in range(10)]
    for f in fields:
        assert f["test_id"] == "TST-LIVE1"
        assert f["topic"] == "differentiation"
        assert f["track"] == "METHODS"
        assert f["session_id"]
        assert f["exam_type"] == "short-answer"

    classes = browser.eval("document.body.className")
    assert "mm-session-exam" in classes
    assert "mm-session-sac" in classes
    assert "mm-session-timed" in classes
    assert "mm-session-mock" not in classes
    assert browser.eval("getComputedStyle(document.getElementById('sessionTimer')).color") == "rgb(251, 191, 36)"
    assert browser.eval("getComputedStyle(document.querySelector('#sheetTabs .sheet-tab.active')).backgroundColor") == "rgb(190, 18, 60)"
    assert browser.eval("document.getElementById('sessionTestId').textContent") == "Test TST-LIVE1"
    assert browser.eval("getComputedStyle(document.querySelector('.topbar')).display") == "none"
    assert browser.eval("getComputedStyle(document.getElementById('sessionModeLabel')).display") == "none"
    assert browser.eval("getComputedStyle(document.getElementById('sessionProgress')).display") == "none"
    assert browser.eval("getComputedStyle(document.getElementById('makeUpTestSelect') || document.getElementById('sessionQuestionSelect')).display") == "none"
    assert browser.eval("document.getElementById('sessionGiveUpBtn').hidden") is False
    assert browser.eval("document.getElementById('sessionFinishBtn').textContent") == "Finish Test"
    assert browser.eval("document.getElementById('sessionFinishBtn').disabled") is False
    assert browser.eval("document.getElementById('sessionDashboardBtn').hidden") is True

    # Hints and worked solutions are hidden and their clicks are blocked.
    assert browser.eval("getComputedStyle(document.getElementById('getNextHintBtn')).display") == "none"
    assert browser.eval("getComputedStyle(document.getElementById('showWorkedSolutionBtn')).display") == "none"
    assert browser.eval(
        "getComputedStyle(document.querySelector('#mmVerticalRail [data-view=hints]')).display"
    ) == "none"
    assert browser.eval(
        "getComputedStyle(document.querySelector('#mmVerticalRail [data-view=solution]')).display"
    ) == "none"
    browser.eval("document.getElementById('getNextHintBtn').click(); 1")
    browser.eval("document.getElementById('showWorkedSolutionBtn').click(); 1")
    time.sleep(0.2)
    assert state["worked_solutions"] == []
    assert "locked during" in browser.eval("document.getElementById('actionToast').textContent")

    # Q1: main ink + rough-sheet ink, then return to Main before switching.
    _draw_ink(browser)
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    browser.eval("document.getElementById('newStageBtn').click(); 1")
    browser.wait_for("document.querySelectorAll('#stageTabs .sheet-tab').length === 1")
    _draw_ink(browser)
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    browser.eval("document.getElementById('tabMainBtn').click(); 1")
    browser.wait_for("window.Whiteboard.serializeState().ops.length === 1")
    assert browser.eval("document.getElementById('sheetModeNote').textContent") == "Main sheet"

    # Switch to Q2: pure workspace switch, no test-submit / validate-stream / results pane.
    _click_card(browser, 1)
    _wait_question(browser, 2)
    assert len(state["generations"]) == 10
    assert state["test_submits"] == []
    assert state["validations"] == []
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 0
    assert browser.eval("document.querySelectorAll('#stageTabs .sheet-tab').length") == 0
    assert browser.eval("document.getElementById('sessionFinishOverlay') === null || document.getElementById('sessionFinishOverlay').hidden") is True
    assert browser.eval("!document.getElementById('mmView-results').classList.contains('active')") is True
    assert browser.eval("JSON.parse(localStorage.getItem('mm_active_test_series_v1')).currentIndex") == 1

    # Q2 has its own ink. Advance with Next Question to Q3 without submitting Q2.
    _draw_ink(browser)
    browser.eval("document.getElementById('genQuestionBtn').click(); 1")
    _wait_question(browser, 3)
    assert browser.eval("document.querySelectorAll('.session-q-card')[2].classList.contains('active')") is True
    assert len(state["generations"]) == 10
    assert state["test_submits"] == [] and state["validations"] == []
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 0

    # Returning to Q1 restores both its Main ink and its rough sheet.
    _click_card(browser, 0)
    _wait_question(browser, 1)
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    assert browser.eval(
        "Array.from(document.querySelectorAll('#stageTabs .sheet-tab')).map(b => b.textContent).join(',')"
    ) == "Rough 1"
    browser.eval("document.querySelector('#stageTabs .sheet-tab').click(); 1")
    browser.wait_for("document.querySelector('#sheetTabs .sheet-tab.active') && document.getElementById('tabMainBtn').classList.contains('active') === false")
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    browser.eval("document.getElementById('tabMainBtn').click(); 1")
    browser.wait_for("window.Whiteboard.serializeState().ops.length === 1 && document.getElementById('tabMainBtn').classList.contains('active')")

    # Q2's workspace is preserved separately.
    _click_card(browser, 1)
    _wait_question(browser, 2)
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    assert browser.eval("document.querySelectorAll('#stageTabs .sheet-tab').length") == 0
    assert len(state["test_submits"]) == 0 and len(state["validations"]) == 0
    assert len(state["generations"]) == 10
    assert not browser.errors


def test_test_mode_reload_and_plain_url_restore_cached_bank_and_workspaces(browser, browser_base_url):
    state = _install_test_mocks(browser, browser_base_url, test_id="TST-CACHE1")
    browser.navigate(_test_url(browser_base_url, "TST-CACHE1"))
    _wait_ready(browser)
    _wait_question(browser, 1)
    assert len(state["generations"]) == 10

    # Q1 gets main + rough ink, Q2 gets main ink; leave the test sitting on Q2.
    _draw_ink(browser)
    browser.eval("document.getElementById('newStageBtn').click(); 1")
    browser.wait_for("document.querySelectorAll('#stageTabs .sheet-tab').length === 1")
    _draw_ink(browser)
    browser.eval("document.getElementById('tabMainBtn').click(); 1")
    browser.wait_for("window.Whiteboard.serializeState().ops.length === 1")
    _click_card(browser, 1)
    _wait_question(browser, 2)
    _draw_ink(browser)
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1

    snap = browser.eval("JSON.parse(localStorage.getItem('mm_active_test_series_v1'))")
    assert snap["v"] == 3
    assert snap["testId"] == "TST-CACHE1"
    assert snap["mode"] == "sac"
    assert snap["prepared"] is True
    assert snap["currentIndex"] == 1
    assert snap["startedAt"] > 0 and snap["deadline"] > snap["startedAt"]
    assert len(snap["questions"]) == 10
    assert all(q["data"] for q in snap["questions"])
    timer_before = browser.eval("document.getElementById('sessionTimer').textContent")

    # Full reload: no /generate-question call, same Q2 text/ink, timer visible.
    browser.call("Page.reload")
    _wait_ready(browser)
    _wait_question(browser, 2)
    assert len(state["generations"]) == 10
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    assert browser.eval("document.getElementById('sessionTimer').hidden") is False
    assert browser.eval("document.getElementById('sessionTimer').textContent") != "Time up"
    assert browser.eval("JSON.parse(localStorage.getItem('mm_active_test_series_v1')).testId") == "TST-CACHE1"
    # timer value doesn't jump back to full duration after reload
    assert browser.eval("document.getElementById('sessionTimer').textContent") <= timer_before

    # Switch back to Q1: main + rough ink recovered from drafts.
    _click_card(browser, 0)
    _wait_question(browser, 1)
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    assert browser.eval("document.querySelectorAll('#stageTabs .sheet-tab').length") == 1
    browser.eval("document.querySelector('#stageTabs .sheet-tab').click(); 1")
    browser.wait_for("!document.getElementById('tabMainBtn').classList.contains('active')")
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    browser.eval("document.getElementById('tabMainBtn').click(); 1")
    browser.wait_for("document.getElementById('tabMainBtn').classList.contains('active')")

    # Plain /whiteboard URL reload restores the active test from cache too.
    browser.navigate(browser_base_url + "/whiteboard")
    _wait_ready(browser)
    _wait_question(browser, 1)
    assert len(state["generations"]) == 10
    assert browser.eval("document.getElementById('sessionModeSelect').value") == "sac"
    assert browser.eval("document.getElementById('topicSelect').value") == "differentiation"
    assert browser.eval("document.getElementById('trackSelect').value") == "METHODS"
    assert browser.eval("document.body.classList.contains('mm-session-sac')") is True
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1
    assert len(state["test_submits"]) == 0 and len(state["validations"]) == 0
    assert not browser.errors


def test_test_mode_finish_submits_only_attempted_mains_and_returns_dashboard(browser, browser_base_url):
    state = _install_test_mocks(browser, browser_base_url, test_id="TST-FINISH1")
    browser.navigate(_test_url(browser_base_url, "TST-FINISH1"))
    _wait_ready(browser)
    _wait_question(browser, 1)

    _draw_ink(browser)  # Q1 main
    # Wet ink on a rough sheet must not become a submission of its own.
    browser.eval("document.getElementById('newStageBtn').click(); 1")
    browser.wait_for("document.querySelectorAll('#stageTabs .sheet-tab').length === 1")
    _draw_ink(browser)
    browser.eval("document.getElementById('tabMainBtn').click(); 1")
    browser.wait_for("document.getElementById('tabMainBtn').classList.contains('active')")

    _click_card(browser, 1)
    _wait_question(browser, 2)
    _draw_ink(browser)  # Q2 main
    assert state["test_submits"] == []

    browser.eval("document.getElementById('sessionFinishBtn').click(); 1")
    browser.wait_for("!document.getElementById('sessionFinishOverlay').hidden")
    browser.wait_for("document.querySelectorAll('.session-finish-table tbody tr').length === 10")

    assert len(state["finish"]) == 1
    assert len(state["test_submits"]) == 2
    assert state["validations"] == []
    submitted_fields = [parse_multipart(p) for p in state["test_submits"]]
    assert [f["session_question_index"] for f in submitted_fields] == ["0", "1"]
    for post, f in zip(state["test_submits"], submitted_fields):
        assert 'name="image"' in post
        assert f["test_id"] == "TST-FINISH1"
        assert f["session_mode"] == "sac"
        assert f["session_id"]
        assert f["topic"] == "differentiation"
        assert f["track"] == "METHODS"
        assert f["marks"] == "3"
        assert f["question_text"]
        assert f["ground_truth_problem"]
    finish_fields = parse_multipart(state["finish"][0])
    assert finish_fields["test_id"] == "TST-FINISH1"
    assert finish_fields["session_id"]

    summary = browser.eval("document.querySelector('.session-finish-score').textContent")
    assert "1 correct" in summary and "2 / 10 submitted" in summary
    assert browser.eval(
        "document.querySelectorAll('.session-finish-table tbody tr')[0].querySelector('.session-result-eval').textContent"
    ) == "✓ Correct"
    assert browser.eval(
        "document.querySelectorAll('.session-finish-table tbody tr')[1].querySelector('.session-result-eval').textContent"
    ) == "✕ Needs review"
    assert browser.eval(
        "document.querySelectorAll('.session-finish-table tbody tr')[2].querySelector('.session-col-eval').textContent.trim()"
    ) == "Not submitted — no evaluation"
    assert browser.eval("document.getElementById('sessionDashboardBtn').hidden") is False
    assert browser.eval("document.getElementById('sessionFinishBtn').textContent") == "Results"
    assert browser.eval("localStorage.getItem('mm_active_test_series_v1')") is None
    assert browser.eval("document.querySelector('.session-dashboard-link').textContent") == "Back to Dashboard"
    assert browser.eval("document.querySelector('.session-dashboard-link').getAttribute('href')") == "/"

    # Results can be closed and reopened; Dashboard button returns to "/".
    browser.eval("document.querySelector('.session-finish-close').click(); 1")
    assert browser.eval("document.getElementById('sessionFinishOverlay').hidden") is True
    browser.eval("document.getElementById('sessionFinishBtn').click(); 1")
    browser.wait_for("!document.getElementById('sessionFinishOverlay').hidden")
    browser.eval("document.getElementById('sessionDashboardBtn').click(); 1")
    browser.wait_for("location.pathname === '/' && !!document.getElementById('startPracticeBtn')")
    assert not browser.errors


def test_test_mode_zero_attempt_finish_and_give_up_confirmation_return_dashboard(browser, browser_base_url):
    state = _install_test_mocks(browser, browser_base_url, test_id="TST-ZERO1")
    browser.navigate(_test_url(browser_base_url, "TST-ZERO1"))
    _wait_ready(browser)
    _wait_question(browser, 1)

    assert browser.eval("document.getElementById('sessionGiveUpBtn').hidden") is False
    browser.eval("document.getElementById('sessionFinishBtn').click(); 1")
    browser.wait_for("!document.getElementById('sessionFinishOverlay').hidden")
    browser.wait_for("document.querySelectorAll('.session-finish-table tbody tr').length === 10")
    assert state["test_submits"] == []
    assert len(state["finish"]) == 1
    assert browser.eval("document.querySelector('.session-finish-score').textContent").endswith(
        "0 correct · 0 / 10 submitted"
    )
    assert browser.eval(
        "Array.from(document.querySelectorAll('.session-result-eval')).every(el => el.textContent === 'Not submitted — no evaluation')"
    ) is True
    assert browser.eval("localStorage.getItem('mm_active_test_series_v1')") is None
    assert browser.eval("document.getElementById('sessionDashboardBtn').hidden") is False

    # Results overlay's Back to Dashboard link navigates home.
    browser.eval("document.querySelector('.session-dashboard-link').click(); 1")
    browser.wait_for("location.pathname === '/' && !!document.getElementById('startPracticeBtn')")

    # Start a fresh test (cached snapshot was released), then exercise Give Up.
    browser.navigate(_test_url(browser_base_url, "TST-ZERO1"))
    _wait_ready(browser)
    _wait_question(browser, 1)
    assert len(state["generations"]) == 20
    _draw_ink(browser)
    browser.eval("document.getElementById('sessionGiveUpBtn').click(); 1")
    browser.wait_for("!document.getElementById('sessionFinishOverlay').hidden")
    assert browser.eval("document.querySelector('.session-giveup-card h2').textContent") == "Give up this test?"
    assert browser.eval("document.getElementById('confirmGiveUpBtn').textContent") == "Give Up & Submit"
    assert len(state["finish"]) == 1
    # Keep Going cancels the confirmation and leaves the test active.
    browser.eval(
        "Array.from(document.querySelectorAll('.session-giveup-card button')).find(b => b.textContent === 'Keep Going').click(); 1"
    )
    assert browser.eval("document.getElementById('sessionFinishOverlay').hidden") is True
    assert len(state["finish"]) == 1
    assert browser.eval("localStorage.getItem('mm_active_test_series_v1') !== null") is True

    browser.eval("document.getElementById('sessionGiveUpBtn').click(); 1")
    browser.wait_for("!document.getElementById('sessionFinishOverlay').hidden")
    browser.eval("document.getElementById('confirmGiveUpBtn').click(); 1")
    browser.wait_for("document.querySelectorAll('.session-finish-table tbody tr').length === 10")
    browser.wait_for("!!document.querySelector('.session-finish-score')")
    assert len(state["finish"]) == 2
    assert len(state["test_submits"]) == 1
    giveup_fields = parse_multipart(state["test_submits"][0])
    assert giveup_fields["session_question_index"] == "0"
    assert giveup_fields["test_id"] == "TST-ZERO1"
    assert giveup_fields["session_mode"] == "sac"
    assert state["validations"] == []
    assert browser.eval("document.querySelector('.session-finish-score').textContent").endswith(
        "1 correct · 1 / 10 submitted"
    )
    assert browser.eval("localStorage.getItem('mm_active_test_series_v1')") is None
    assert browser.eval("document.getElementById('sessionDashboardBtn').hidden") is False
    browser.eval("document.querySelector('.session-finish-close').click(); 1")
    browser.eval("document.getElementById('sessionDashboardBtn').click(); 1")
    browser.wait_for("location.pathname === '/' && !!document.getElementById('startPracticeBtn')")
    assert not browser.errors


def test_test_mode_timeout_and_admin_cancel_release_cache(browser, browser_base_url):
    state = _install_test_mocks(browser, browser_base_url, test_id="TST-TIME1")
    browser.navigate(_test_url(browser_base_url, "TST-TIME1"))
    _wait_ready(browser)
    _wait_question(browser, 1)
    assert len(state["generations"]) == 10

    # Move away before mutating the cached deadline so pagehide doesn't overwrite it.
    browser.call("Page.navigate", {"url": browser_base_url + "/"})
    browser.wait_for("document.readyState === 'complete' && !!document.getElementById('startPracticeBtn')")
    assert browser.eval(
        """(() => {
          const s = JSON.parse(localStorage.getItem('mm_active_test_series_v1'));
          s.deadline = Date.now() - 1000;
          localStorage.setItem('mm_active_test_series_v1', JSON.stringify(s));
          return s.deadline < Date.now();
        })()"""
    ) is True

    browser.navigate(_test_url(browser_base_url, "TST-TIME1"))
    _wait_ready(browser)
    browser.wait_for("document.getElementById('sessionTimer').textContent === 'Time up'")
    assert len(state["generations"]) == 10
    assert browser.eval("localStorage.getItem('mm_active_test_series_v1')") is None
    assert browser.eval("document.getElementById('sessionDashboardBtn').hidden") is False
    assert "Time is up" in browser.eval("document.getElementById('actionToast').textContent")

    # Reload after timeout: no cache remains, so a fresh 10-question test generates.
    browser.call("Page.reload")
    _wait_ready(browser)
    _wait_question(browser, 1)
    assert len(state["generations"]) == 20
    assert browser.eval("JSON.parse(localStorage.getItem('mm_active_test_series_v1')).testId") == "TST-TIME1"
    assert browser.eval("document.getElementById('sessionTimer').textContent") != "Time up"

    # Admin cancellation releases the cache and stops the timer/test.
    assert browser.eval("window.__wbCancelActiveTestSeries('Scheduled maintenance')") is True
    assert browser.eval("localStorage.getItem('mm_active_test_series_v1')") is None
    assert browser.eval("window.__wbCancelActiveTestSeries('Again')") is False
    assert browser.eval("document.getElementById('sessionDashboardBtn').hidden") is False
    assert browser.eval("document.getElementById('sessionGiveUpBtn').disabled") is True
    assert "Scheduled maintenance" in browser.eval("document.getElementById('actionToast').textContent")
    assert state["test_submits"] == [] and state["validations"] == []
    assert not browser.errors


def test_give_up_while_generating_stops_in_flight_generation(browser, browser_base_url):
    state = {"generations": [], "finish": [], "test_submits": [], "defer": True}

    def handler(url, method, post):
        if "/generate-question" in url:
            state["generations"].append(post)
            if state["defer"]:
                return {"__defer__": True}
            return question_payload(len(state["generations"]))
        if "/finish-test" in url:
            state["finish"].append(post)
            return (404, "application/json", {"detail": "No saved submissions for this test."})
        if "/test-submit" in url:
            state["test_submits"].append(post)
            return submission_response(len(state["test_submits"]))
        if "/drafts/" in url:
            return None
        return None

    browser.reset(
        browser_base_url,
        patterns=[
            "*/generate-question*",
            "*/finish-test*",
            "*/test-submit*",
            "*/drafts/*",
        ],
        handler=handler,
    )
    browser.navigate(_test_url(browser_base_url, "TST-SLOW1"))
    browser.wait_for("document.querySelectorAll('.session-q-card').length === 10")
    browser.wait_for("(() => { const s = JSON.parse(localStorage.getItem('mm_active_test_series_v1')||'null'); return !!(s && s.prepared === false); })()")
    browser.wait_for("(() => { return true; })()")
    deadline = time.time() + 10
    while len(state["generations"]) < 3 and time.time() < deadline:
        browser.eval("1")
        time.sleep(0.05)
    assert len(state["generations"]) == 3
    assert len(browser.deferred) == 3
    assert browser.eval("document.getElementById('sessionFinishBtn').disabled") is True
    assert browser.eval("document.getElementById('sessionGiveUpBtn').hidden") is False

    # Confirming Give Up while questions are still in flight ends the test.
    browser.eval("document.getElementById('sessionGiveUpBtn').click(); 1")
    browser.wait_for("!document.getElementById('sessionFinishOverlay').hidden")
    browser.eval("document.getElementById('confirmGiveUpBtn').click(); 1")
    browser.wait_for("document.querySelectorAll('.session-finish-table tbody tr').length === 10")
    assert len(state["finish"]) == 1
    assert state["test_submits"] == []
    assert browser.eval("localStorage.getItem('mm_active_test_series_v1')") is None
    assert browser.eval(
        "Array.from(document.querySelectorAll('.session-q-text')).every(el => el.textContent.includes('Question not available'))"
    ) is True

    # Late-arriving generation responses are ignored and no new workers start.
    state["defer"] = False
    for index, entry in enumerate(list(browser.deferred)):
        browser.fulfill_deferred(entry, question_payload(index + 1))
    browser.deferred.clear()
    time.sleep(0.4)
    browser.eval("1")
    assert len(state["generations"]) == 3
    assert browser.eval("localStorage.getItem('mm_active_test_series_v1')") is None
    assert browser.eval("document.getElementById('sessionFinishOverlay').hidden") is False
    assert browser.eval("document.querySelectorAll('.session-finish-table tbody tr').length") == 10
    assert not browser.errors
