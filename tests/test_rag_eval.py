from eval.run_rag_eval import load_cases, run_mock_case, summarize


def test_mock_rag_eval_cases_load_and_summarize():
    cases = load_cases(__import__("pathlib").Path("eval/rag_cases.jsonl"))
    rows = [run_mock_case(case) for case in cases]
    summary = summarize(rows)

    assert cases
    assert len(cases) >= 20, f"评测用例应至少20条，当前{len(cases)}条"
    assert "recall@5" in summary
    assert "mrr" in summary
    assert "refuse_correct" in summary
