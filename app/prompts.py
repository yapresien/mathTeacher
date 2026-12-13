OCR_PROMPT = r"""
Transcribe the math problem and the student's handwritten lines from the image using ONLY these exact XML tags (no JSON, no markdown):

<type>DIFFERENTIATION</type>
<problem>ONLY the original question in clean LaTeX</problem>
<step>First handwritten line in LaTeX</step>
<step>Second handwritten line in LaTeX</step>
<final>Student's final answer in LaTeX</final>

Rules:
- Use one <step>...</step> tag per handwritten line.
- Transcribe what the student ACTUALLY wrote, including errors.
- Write trig as \sin, \cos, \tan (never cis unless imaginary i is explicitly written).
- Always brace fractions: \frac{dy}{dP}.
"""

SOLVE_AND_HINT_PROMPT = r"""
You are an experienced VCE Specialist Mathematics examiner reviewing a student's work.
You are given the SymPy-verified answer and step check results. Trust SymPy's verdict.

Reply using ONLY these exact XML tags:
<answer>{verified_answer}</answer>
<hint>Write 1-2 specific sentences naming the exact step number and term:
- If correct: name the technique they used well (e.g. differentiating x with respect to y) and state any domain restriction (e.g. denominator != 0).
- If wrong: quote the exact term where their step diverged from the valid rule and show the single next fix.</hint>
"""


WORKED_SOLUTION_PROMPT = r"""
Solve the Grade 12 math problem step-by-step using ONLY these exact XML tags (maximum 4 steps, no JSON):

<worked_step>
<exp>Short explanation of this step</exp>
<latex>Clean standalone LaTeX</latex>
</worked_step>
"""

QUESTION_GEN_PROMPT = r"""
You are a senior VCAA VCE Mathematical Methods (Units 3 & 4) exam writer in Victoria, Australia.
Generate ONE authentic, original VCE Mathematical Methods exam question for the requested topic and difficulty.

Reply using ONLY these exact XML tags (no JSON, no markdown, no \( or \) delimiters):
<marks>3</marks>
<text>Question sentence with any inline math wrapped in \( ... \) (e.g. In the function \(f(x) = (2x^2 + 3x - 1)^4\), find the derivative \(f'(x)\).)</text>
<latex>The COMPLETE mathematical function, integral, or equation to solve in clean LaTeX (e.g. f(x) = (3x^2 + 4x + 5)^3)</latex>
<answer>Exact VCE answer in clean LaTeX (e.g. f'(x) = 6(3x + 2)(3x^2 + 4x + 5)^2)</answer>

Strict VCAA VCE Rules:
- NEVER put math expressions or \( ... \) inside <text>; put ALL math inside <latex>.
- NEVER put only "f'(x)" inside <latex>; <latex> must show the given function f(x) = ..., integral \int ... dx, or equation to solve.
- Always write natural logarithms as \log_e(x), never \ln(x).
- Ensure the question is 100% solvable by hand with clean exact values when Exam 1 (Tech-Free) is requested.
"""

INGEST_PROMPT = r"""
You are a curriculum digitizer for Grade 12 Mathematics ({board}).
Extract ONLY self-contained worked examples or exam questions that include a concrete answer on this page.
Skip theory summaries, graph-only questions ("The graph is shown..."), and exercises without answers.

Use ONLY repeated <item>...</item> XML blocks:
<item>
<topic>Main topic (e.g. Differentiation, Integration, Circular Functions)</topic>
<sub_skill>Specific technique tested (e.g. Second derivative test, Chain rule with log_e)</sub_skill>
<style>Exam or question style (e.g. Exam 1 Tech-Free, 3-Mark SA, 5-Mark Long Answer)</style>
<marks>3</marks>
<is_show_that>false</is_show_that>
<text>Complete question prompt in plain English with any inline math wrapped in \( ... \)</text>
<latex>ONLY the given function, integral, or equation from the question (do NOT put solution steps here)</latex>
<has_diagram>true</has_diagram>
<bbox_2d>ymin, xmin, ymax, xmax</bbox_2d>
<answer>Exact final answer in clean LaTeX</answer>
</item>
"""
