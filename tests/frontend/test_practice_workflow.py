import time

from helpers import parse_multipart, question_payload


PRACTICE_URL = "/whiteboard?topic=differentiation&track=METHODS&mode=practice&auto=1"

VALIDATE_SSE = (
    'event: status\ndata: {"message":"Transcribing","step":1,"total":3}\n\n'
    'event: part1_ocr\ndata: {"problem_type":"DIFFERENTIATION",'
    '"unsolved_problem_latex":"x^2"}\n\n'
    'event: part2_steps\ndata: {"step_by_step":[{"step_number":1,'
    '"valid":true,"message":"OK","latex":"2x"}]}\n\n'
    'event: part3_verdict\ndata: {"final_answer_correct":true,'
    '"overall_feedback":"Correct work!","marks_earned":3,"marks":3,'
    '"targeted_hint":"Nice work on the power rule.",'
    '"reference_solution_latex":"2x"}\n\n'
)


def _install_practice_mocks(browser, base_url):
    state = {"generations": [], "hints": [], "solutions": [], "validations": [], "test_submits": []}

    def handler(url, method, post):
        if "/generate-question" in url:
            state["generations"].append(post)
            return question_payload(len(state["generations"]))
        if "/vcaa-worked-solution" in url:
            if "hints_only" in post:
                state["hints"].append(post)
                return {"steps": ["Hint one", "Hint two", "Answer — final"]}
            state["solutions"].append(post)
            return {
                "steps": ["Method — Step one", "Method — Step two"],
                "exact_answer_latex": "2x",
                "source": "sympy_vcaa",
            }
        if "/validate-stream" in url:
            state["validations"].append(post)
            return (200, "text/event-stream", VALIDATE_SSE)
        if "/test-submit" in url:
            state["test_submits"].append(post)
            return (500, "application/json", {"detail": "Practice must not call test-submit"})
        return None

    browser.reset(
        base_url,
        patterns=[
            "*/generate-question*",
            "*/vcaa-worked-solution*",
            "*/validate-stream*",
            "*/test-submit*",
            "*/drafts/*",
        ],
        handler=handler,
    )
    return state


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


def _wait_for_question(browser, number, timeout=12):
    browser.wait_for(
        f"document.getElementById('genQuestionText').textContent.includes('Question {number}:')",
        timeout=timeout,
    )
    browser.wait_for(
        f"window.__currentQuestion && "
        f"window.__currentQuestion.question_text.includes('Question {number}:')",
        timeout=timeout,
    )


def test_practice_next_question_posts_exactly_one_generation_and_keeps_hints_and_solution(browser, browser_base_url):
    state = _install_practice_mocks(browser, browser_base_url)
    browser.navigate(browser_base_url + PRACTICE_URL)
    _wait_for_question(browser, 1)

    assert len(state["generations"]) == 1
    assert browser.eval("document.querySelectorAll('.session-q-card').length") == 0
    assert browser.eval("document.getElementById('sessionStatus').hidden") is True
    assert browser.eval("document.body.className.includes('mm-session-exam')") is False
    assert browser.eval(
        "window.__wbSessionUsesSeries('practice') === false && "
        "window.__wbSessionUsesSeries('drill') === true && "
        "window.__wbSessionUsesSeries('sac') === true && "
        "window.__wbSessionUsesSeries('mock_exam') === true"
    ) is True
    assert browser.eval(
        "(() => { const h = document.getElementById('getNextHintBtn'); "
        "const s = document.getElementById('showWorkedSolutionBtn'); "
        "return !!h && !!s && getComputedStyle(h).display !== 'none' && "
        "getComputedStyle(s).display !== 'none'; })()"
    ) is True

    # Each Next Question click generates exactly one fresh question.
    browser.eval("document.getElementById('genQuestionBtn').click(); 1")
    _wait_for_question(browser, 2)
    time.sleep(0.3)
    browser.eval("1")
    assert len(state["generations"]) == 2
    assert state["test_submits"] == [] and state["validations"] == []

    browser.eval("document.getElementById('genQuestionBtn').click(); 1")
    _wait_for_question(browser, 3)
    time.sleep(0.3)
    browser.eval("1")
    assert len(state["generations"]) == 3
    for post in state["generations"]:
        fields = parse_multipart(post)
        assert fields["topic"] == "differentiation"
        assert fields["track"] == "METHODS"
        assert fields["exam_type"] == "short-answer"
        assert "question_index" not in fields
        assert "test_id" not in fields
    assert state["test_submits"] == [] and state["validations"] == []

    # Hints and worked solutions stay functional in Practice.
    browser.eval("document.getElementById('getNextHintBtn').click(); 1")
    browser.wait_for("document.getElementById('mmView-hints').classList.contains('active')")
    browser.wait_for("document.getElementById('hintPaneBody').textContent.includes('Hint one')")
    assert len(state["hints"]) == 1
    assert "hints_only" in state["hints"][0]
    assert len(state["solutions"]) == 0

    browser.eval("document.getElementById('showWorkedSolutionBtn').click(); 1")
    browser.wait_for("document.getElementById('mmView-solution').classList.contains('active')")
    browser.wait_for("document.getElementById('solutionPaneBody').textContent.includes('Step one')")
    assert len(state["solutions"]) == 1
    assert not browser.errors


def test_practice_submit_posts_validate_stream_not_test_submit_and_shows_feedback(browser, browser_base_url):
    state = _install_practice_mocks(browser, browser_base_url)
    browser.navigate(browser_base_url + PRACTICE_URL)
    _wait_for_question(browser, 1)
    _draw_ink(browser)
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 1

    browser.eval("document.getElementById('submitBtn').click(); 1")
    browser.wait_for("document.getElementById('statusTitle').textContent === 'Correct Answer!'")
    assert len(state["validations"]) == 1
    assert state["test_submits"] == []
    assert len(state["generations"]) == 1
    post = state["validations"][0]
    assert 'name="image"' in post
    fields = parse_multipart(post)
    assert fields["session_mode"] == "practice"
    assert fields["topic"] == "differentiation"
    assert fields["track"] == "METHODS"
    assert fields["curriculum"] == "VCE"
    assert "Question 1:" in fields["question_text"]
    assert fields["marks"] == "3"
    assert "ground_truth_problem" in fields
    assert int(fields["stroke_count"]) >= 1
    browser.wait_for("document.getElementById('mmView-results').classList.contains('active')")
    assert browser.eval("document.getElementById('mmSplitLeftPane').className.includes('mm-view-section') || !!document.getElementById('mmView-results')") is True
    assert browser.eval("document.getElementById('statusFeedback').textContent.includes('Correct work')") is True
    assert browser.eval("document.getElementById('hintText').textContent.includes('Nice work')") is True
    assert browser.eval("document.getElementById('finalRefContainer').textContent.includes('2x')") is True
    assert browser.eval("document.getElementById('resultScore').textContent") == "Score: 3 / 3 marks"
    assert browser.eval("document.getElementById('submitBtn').disabled") is False
    assert not browser.errors


def test_practice_next_question_autosubmits_ink_via_validate_stream_before_generating_once(browser, browser_base_url):
    state = _install_practice_mocks(browser, browser_base_url)
    browser.navigate(browser_base_url + PRACTICE_URL)
    _wait_for_question(browser, 1)
    _draw_ink(browser)

    browser.eval("document.getElementById('genQuestionBtn').click(); 1")
    _wait_for_question(browser, 2)
    browser.wait_for("window.Whiteboard.serializeState().ops.length === 0")
    time.sleep(0.3)
    browser.eval("1")
    assert len(state["validations"]) == 1
    assert len(state["test_submits"]) == 0
    assert len(state["generations"]) == 2
    assert parse_multipart(state["validations"][0])["session_mode"] == "practice"
    assert browser.eval("document.getElementById('genQuestionBtn').disabled") is False
    assert not browser.errors
