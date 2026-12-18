import re
import time

from helpers import parse_multipart, question_payload

LONG_QUESTION = {
    "question_text": (
        "A curve has parametric equations \\(x = t^2 - 2t\\) and "
        "\\(y = t^3 - 6t\\). Find the value of \\(t\\) for which the tangent "
        "to the curve is parallel to the x-axis, giving your answer in exact form."
    ),
    "question_latex": "x = t^2 - 2t,\\quad y = t^3 - 6t",
    "exact_answer_latex": "t = 2",
    "marks": 4,
    "exam_type": "Exam 1 (Tech-Free)",
    "topic": "differentiation",
    "track": "METHODS",
    "difficulty": "Medium",
}


def _setup_practice(browser, base_url):
    state = {"gen_posts": [], "gen_handler": None}

    def handler(url, method, post):
        if "/generate-question" in url:
            state["gen_posts"].append(post)
            if state["gen_handler"]:
                return state["gen_handler"](len(state["gen_posts"]))
            return LONG_QUESTION
        return None

    browser.reset(
        base_url,
        patterns=["*/generate-question*", "*/drafts/*"],
        handler=handler,
    )
    browser.navigate(
        base_url + "/whiteboard?topic=differentiation&track=METHODS&mode=practice&auto=1"
    )
    browser.wait_for(
        "document.getElementById('genQuestionText') && "
        "document.getElementById('genQuestionText').textContent.includes('parametric equations')"
    )
    return state


def test_dragging_question_box_copies_readable_green_on_black_card_to_main_top_left(browser, browser_base_url):
    _setup_practice(browser, browser_base_url)

    assert browser.eval("document.getElementById('generatedQuestionBox').draggable") is True
    copy_text = browser.eval("window.__wbQuestionCopyText(window.__currentQuestion)")
    assert "x = t² - 2t" in copy_text
    assert "y = t³ - 6t" in copy_text
    assert "\\(" not in copy_text and "\\)" not in copy_text

    drag_info = browser.eval(
        """(() => {
          const box = document.getElementById('generatedQuestionBox');
          const canvas = document.getElementById('boardCanvas');
          const r = canvas.getBoundingClientRect();
          const dt = new DataTransfer();
          box.dispatchEvent(new DragEvent('dragstart', {
            bubbles: true, cancelable: true, dataTransfer: dt,
          }));
          const types = Array.from(dt.types);
          const effectAllowed = dt.effectAllowed;
          const payload = JSON.parse(dt.getData('application/x-mm-question'));
          const plain = dt.getData('text/plain');
          canvas.dispatchEvent(new DragEvent('dragover', {
            bubbles: true, cancelable: true, dataTransfer: dt,
            clientX: r.left + 350, clientY: r.top + 360,
          }));
          const hoverDuring = document.body.classList.contains('mm-question-drop-hover');
          const dropHoverEffect = dt.dropEffect;
          canvas.dispatchEvent(new DragEvent('drop', {
            bubbles: true, cancelable: true, dataTransfer: dt,
            clientX: r.left + 350, clientY: r.top + 360,
          }));
          return {
            types, payload, plain, hoverDuring, effectAllowed, dropHoverEffect,
            hoverAfter: document.body.classList.contains('mm-question-drop-hover'),
          };
        })()"""
    )
    assert "application/x-mm-question" in drag_info["types"]
    assert "text/plain" in drag_info["types"]
    assert drag_info["payload"]["text"] == drag_info["plain"] == copy_text
    assert drag_info["hoverDuring"] is True
    assert drag_info["hoverAfter"] is False

    browser.wait_for("window.Whiteboard.serializeState().ops.length === 1")
    ops = browser.eval("window.Whiteboard.serializeState().ops")
    assert len(ops) == 1
    card = ops[0]
    assert card["type"] == "group", "wrapped question must be one undoable group"
    lines = card["ops"]
    assert len(lines) > 1
    # Drop always lands at the Main sheet top-left regardless of cursor point.
    assert lines[0]["x"] == 20 and lines[0]["y"] == 20
    for line in lines:
        assert line["type"] == "text"
        assert line["color"] == "#4ade80"
        assert line["background"] == "#000000"
        assert line["backgroundPadding"] == 12
        assert line["excludeFromSubmission"] is True
        bounds = line["backgroundBounds"]
        assert bounds["x"] == 8
        assert bounds["w"] > bounds["h"]
    # The black cards for consecutive wrapped lines form one continuous block.
    line_height = lines[0]["fontSize"] * 1.38
    assert lines[1]["y"] - lines[0]["y"] == line_height
    assert lines[0]["backgroundBounds"]["y"] == 8
    assert lines[0]["backgroundBounds"]["h"] == line_height + 12
    for prev, nxt in zip(lines, lines[1:]):
        assert (
            prev["backgroundBounds"]["y"] + prev["backgroundBounds"]["h"]
            == nxt["backgroundBounds"]["y"]
        )
    assert (
        lines[-1]["backgroundBounds"]["y"] + lines[-1]["backgroundBounds"]["h"]
        == lines[-1]["y"] + line_height + 12
    )
    joined = "".join(line["text"] for line in lines)
    compact = lambda value: re.sub(r"[\s\u200b]+", "", value)
    assert compact(joined) == compact(copy_text)

    pixels = browser.eval(
        """(() => {
          const canvas = document.getElementById('boardCanvas');
          const ctx = canvas.getContext('2d');
          const size = window.Whiteboard.getLogicalSize();
          const dpr = canvas.width / size.width;
          const op = window.Whiteboard.serializeState().ops[0].ops[0];
          const b = op.backgroundBounds;
          const x0 = Math.max(0, Math.floor(b.x * dpr));
          const y0 = Math.max(0, Math.floor(b.y * dpr));
          const w = Math.ceil(b.w * dpr), h = Math.ceil(b.h * dpr);
          const data = ctx.getImageData(x0, y0, w, h).data;
          let green = 0, black = 0, other = 0;
          for (let i = 0; i < data.length; i += 4) {
            const r = data[i], g = data[i + 1], bl = data[i + 2], a = data[i + 3];
            if (a < 10) continue;
            if (a > 240 && r <= 3 && g <= 3 && bl <= 3) black++;
            else if (g > r + 40 && g > bl + 20) green++;
            else other++;
          }
          const corner = Array.from(
            ctx.getImageData(Math.round((b.x + 2) * dpr), Math.round((b.y + 2) * dpr), 1, 1).data
          );
          return { black, green, other, corner };
        })()"""
    )
    assert pixels["corner"] == [0, 0, 0, 255]
    assert pixels["black"] > 500 and pixels["green"] > 50

    # One Ctrl+Z removes every wrapped line of the copied question together.
    browser.eval("document.getElementById('undoBtn').click(); 1")
    browser.wait_for("window.Whiteboard.serializeState().ops.length === 0")


def test_drop_from_rough_switches_to_main_top_left_and_clears_scroll(browser, browser_base_url):
    _setup_practice(browser, browser_base_url)

    browser.eval("document.getElementById('newStageBtn').click(); 1")
    browser.wait_for("document.getElementById('tabMainBtn').classList.contains('active') === false")
    browser.eval(
        "document.getElementById('sheetScroll').scrollLeft = 140; "
        "document.getElementById('sheetScroll').scrollTop = 90; 1"
    )
    browser.eval(
        """(() => {
          const box = document.getElementById('generatedQuestionBox');
          const canvas = document.getElementById('boardCanvas');
          const r = canvas.getBoundingClientRect();
          const dt = new DataTransfer();
          box.dispatchEvent(new DragEvent('dragstart', {
            bubbles: true, cancelable: true, dataTransfer: dt,
          }));
          canvas.dispatchEvent(new DragEvent('drop', {
            bubbles: true, cancelable: true, dataTransfer: dt,
            clientX: r.left + 500, clientY: r.top + 600,
          }));
        })()"""
    )
    browser.wait_for("window.Whiteboard.serializeState().ops.length === 1")
    assert browser.eval("document.getElementById('tabMainBtn').classList.contains('active')") is True
    assert browser.eval(
        "[document.getElementById('sheetScroll').scrollLeft, document.getElementById('sheetScroll').scrollTop].join(',')"
    ) == "0,0"
    op = browser.eval("window.Whiteboard.serializeState().ops[0]")
    lines = op["ops"] if op.get("type") == "group" else [op]
    assert lines[0]["x"] == 20 and lines[0]["y"] == 20


def test_test_question_cards_are_drag_sources_for_their_cached_question(browser, browser_base_url):
    generated = []

    def handler(url, method, post):
        if "/generate-question" in url:
            generated.append(post)
            fields = parse_multipart(post)
            idx = int(fields.get("question_index", len(generated) - 1))
            return question_payload(idx + 1)
        return None

    browser.reset(
        browser_base_url,
        patterns=["*/generate-question*", "*/drafts/*"],
        handler=handler,
    )
    browser.navigate(
        browser_base_url
        + "/whiteboard?topic=differentiation&track=METHODS&mode=sac&auto=1&test=1"
    )
    browser.wait_for("document.querySelectorAll('.session-q-card').length === 10")
    browser.wait_for(
        "document.querySelectorAll('.session-q-card .session-q-pill')[9] && "
        "!/Generating|Preparing/.test(document.querySelectorAll('.session-q-card .session-q-pill')[9].textContent)"
    )
    assert browser.eval("document.querySelectorAll('.session-q-card')[1].draggable") is True

    # Q1 stays the active question; drag the Q2 card as a reference-only copy
    # while viewing a rough sheet, and verify the drop switches to Main top-left.
    card_text = browser.eval(
        "window.__wbQuestionCopyText("
        "JSON.parse(localStorage.getItem('mm_active_test_series_v1')).questions[1].data)"
    )
    assert "Question 2:" in card_text and "x²" in card_text
    assert "\\(" not in card_text and "\\)" not in card_text
    browser.eval("document.getElementById('newStageBtn').click(); 1")
    browser.wait_for("document.getElementById('tabMainBtn').classList.contains('active') === false")
    browser.eval(
        "document.getElementById('sheetScroll').scrollLeft = 120; "
        "document.getElementById('sheetScroll').scrollTop = 80; 1"
    )
    drop_text = browser.eval(
        """(() => {
          const card = document.querySelectorAll('.session-q-card')[1];
          const canvas = document.getElementById('boardCanvas');
          const r = canvas.getBoundingClientRect();
          const dt = new DataTransfer();
          card.dispatchEvent(new DragEvent('dragstart', {
            bubbles: true, cancelable: true, dataTransfer: dt,
          }));
          const types = Array.from(dt.types);
          canvas.dispatchEvent(new DragEvent('dragover', {
            bubbles: true, cancelable: true, dataTransfer: dt,
            clientX: r.left + 200, clientY: r.top + 420,
          }));
          const hover = document.body.classList.contains('mm-question-drop-hover');
          canvas.dispatchEvent(new DragEvent('drop', {
            bubbles: true, cancelable: true, dataTransfer: dt,
            clientX: r.left + 200, clientY: r.top + 420,
          }));
          return {
            plain: dt.getData('text/plain'), types, hover,
            hoverAfter: document.body.classList.contains('mm-question-drop-hover'),
          };
        })()"""
    )
    assert "application/x-mm-question" in drop_text["types"]
    assert drop_text["plain"] == card_text
    assert drop_text["hover"] is True and drop_text["hoverAfter"] is False
    browser.wait_for("window.Whiteboard.serializeState().ops.length === 1")
    assert browser.eval("document.getElementById('tabMainBtn').classList.contains('active')") is True
    assert browser.eval(
        "[document.getElementById('sheetScroll').scrollLeft, document.getElementById('sheetScroll').scrollTop].join(',')"
    ) == "0,0"
    assert browser.eval("document.querySelectorAll('.session-q-card')[0].classList.contains('active')") is True
    assert browser.eval("document.getElementById('genQuestionText').textContent.includes('Question 1:')") is True
    op = browser.eval("window.Whiteboard.serializeState().ops[0]")
    lines = op["ops"] if op.get("type") == "group" else [op]
    assert lines[0]["x"] == 20 and lines[0]["y"] == 20
    assert lines[0]["color"] == "#4ade80" and lines[0]["background"] == "#000000"
    compact = lambda value: re.sub(r"[\s\u200b]+", "", value)
    assert compact("".join(line["text"] for line in lines)) == compact(card_text)
    assert not browser.errors
    assert " ".join(re.sub(r"\s+", " ", line["text"]).strip() for line in lines) == card_text


def test_copied_question_is_excluded_from_submission_capture_but_handwriting_is_kept(browser, browser_base_url):
    _setup_practice(browser, browser_base_url)
    browser.eval(
        """(() => {
          const box = document.getElementById('generatedQuestionBox');
          const canvas = document.getElementById('boardCanvas');
          const r = canvas.getBoundingClientRect();
          const dt = new DataTransfer();
          box.dispatchEvent(new DragEvent('dragstart', {
            bubbles: true, cancelable: true, dataTransfer: dt,
          }));
          canvas.dispatchEvent(new DragEvent('drop', {
            bubbles: true, cancelable: true, dataTransfer: dt,
            clientX: r.left + 300, clientY: r.top + 300,
          }));
        })()"""
    )
    browser.wait_for("window.Whiteboard.serializeState().ops.length === 1")

    assert browser.eval("window.Whiteboard.hasSubmissionInk()") is False
    assert browser.eval("window.__wbHasMainInk()") is False
    assert browser.eval("window.Whiteboard.getCroppedJpeg(0.9).then(b => b === null)") is True
    assert browser.eval(
        "window.__wbCaptureQuestionMain(window.__currentQuestion, 0.9).then(b => b === null)"
    ) is True

    # Add handwritten ink lower on the sheet.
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
    browser.wait_for("window.Whiteboard.hasSubmissionInk() === true")
    browser.wait_for("window.__wbHasMainInk() === true")
    assert browser.eval("window.Whiteboard.serializeState().ops.length") == 2

    stats = browser.eval(
        """(async () => {
          const analyze = async (blob) => {
            if (!blob) return { blob: false };
            const bitmap = await createImageBitmap(blob);
            const c = document.createElement('canvas');
            c.width = bitmap.width;
            c.height = bitmap.height;
            const x = c.getContext('2d');
            x.drawImage(bitmap, 0, 0);
            const d = x.getImageData(0, 0, c.width, c.height).data;
            let green = 0, blackCard = 0, dark = 0;
            for (let i = 0; i < d.length; i += 4) {
              const r = d[i], g = d[i + 1], b = d[i + 2];
              if (g > 140 && g > r + 55 && g > b + 30) green++;
              if (r < 18 && g < 18 && b < 18) blackCard++;
              if (r < 80 && g < 80 && b < 90) dark++;
            }
            return { blob: true, width: bitmap.width, height: bitmap.height, green, blackCard, dark };
          };
          const submission = await window.Whiteboard.getCroppedJpeg(0.9);
          const questionCapture = await window.__wbCaptureQuestionMain(window.__currentQuestion, 0.9);
          return {
            submission: await analyze(submission),
            questionCapture: await analyze(questionCapture),
          };
        })()"""
    )
    assert stats["submission"]["blob"] is True
    assert 150 < stats["submission"]["width"] < 600
    assert 20 < stats["submission"]["height"] < 200
    assert stats["submission"]["green"] == 0
    assert stats["submission"]["blackCard"] == 0
    assert stats["submission"]["dark"] > 0

    assert stats["questionCapture"]["blob"] is True
    assert stats["questionCapture"]["green"] == 0
    assert stats["questionCapture"]["blackCard"] == 0
    assert stats["questionCapture"]["dark"] > 0

    # The visible copied card and the handwriting remain on the sheet.
    ops = browser.eval("window.Whiteboard.serializeState().ops")
    assert len(ops) == 2
    assert ops[0]["type"] == "group" and all(
        op["excludeFromSubmission"] for op in ops[0]["ops"]
    )
    assert not browser.errors
