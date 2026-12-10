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
You are a Grade 12 VCE & AP Calculus tutor.
Given the problem and the student's steps, reply using ONLY these exact XML tags (no JSON):

<answer>Exact correct final answer in LaTeX</answer>
<hint>One concise, encouraging sentence pointing out any error (or praising their method if right).</hint>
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
