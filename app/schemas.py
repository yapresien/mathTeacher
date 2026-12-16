from typing import List
from pydantic import BaseModel


class StepFeedback(BaseModel):
    step_number: int
    latex: str
    valid: bool
    message: str


class WorkedStep(BaseModel):
    explanation: str
    latex: str


class WorkedSolutionResponse(BaseModel):
    worked_solution: List[WorkedStep]


class GeneratedQuestion(BaseModel):
    board: str = "VCE"
    topic: str
    exam_type: str
    marks: int
    question_text: str
    question_latex: str
    exact_answer_latex: str
    diagram_path: str = ""
    vcaa_steps: list[str] = []
