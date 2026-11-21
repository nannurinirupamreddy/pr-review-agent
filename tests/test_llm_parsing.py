from pr_review_agent.llm import parse_llm_output


def test_parses_valid_json():
    out = parse_llm_output("a.py", '[{"line": 3, "category": "bug", "severity": "high", "message": "x"}]')
    assert len(out) == 1 and out[0].line == 3 and out[0].severity == "high"


def test_strips_code_fences_and_accepts_wrapper_object():
    text = '```json\n{"comments": [{"line": "5", "category": "Security", "message": "y"}]}\n```'
    out = parse_llm_output("a.py", text)
    assert out[0].line == 5 and out[0].category == "security" and out[0].severity == "medium"


def test_skips_malformed_items_and_bad_json():
    text = '[{"line": "abc", "category": "bug", "message": "x"}, {"line": 2, "category": "style", "message": "x"}]'
    assert parse_llm_output("a.py", text) == []
    assert parse_llm_output("a.py", "not json") == []
    assert parse_llm_output("a.py", "") == []
