import pytest
from training.topics import vectors as vec_topic


@pytest.mark.parametrize(
    "topic_str",
    ["vectors", "Vectors & Vector Calculus", "dot product", "skew lines", "position vector"],
)
def test_topic_filter_matches_full_words(topic_str):
    assert vec_topic.TOPIC_FILTER_RE.search(topic_str) is not None


@pytest.mark.parametrize(
    "text,expected_reason",
    [
        ("Find the scalar resolute of \\mathbf{a} in the direction of \\mathbf{b}.", "vector_products_and_projections"),
        ("Find the Cartesian equation of the plane through (1, 0, 2) with normal vector (2, -1, 3).", "lines_and_planes_3d"),
        ("Given position vector \\mathbf{r}(t) = t^2\\mathbf{i} + 3t\\mathbf{j}, find the speed at t = 2.", "vector_calculus"),
    ],
)
def test_specialist_vector_classifications(text, expected_reason):
    cls = vec_topic.classify(text, text)
    assert cls.track == "SPECIALIST"
    assert expected_reason in cls.promoted_reasons
