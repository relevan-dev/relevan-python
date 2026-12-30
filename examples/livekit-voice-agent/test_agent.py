from agent import best_passage


def test_no_matching_terms_returns_the_start_of_the_text() -> None:
    text = "\n".join(f"line {i} about search indexes and sitemaps" for i in range(200))

    passage = best_passage(text, "which credential is safe client side", limit=300)

    assert text.startswith(passage)
    assert 250 < len(passage) <= 300


def test_empty_query_returns_the_start_of_the_text() -> None:
    text = "\n".join(f"line {i} about search indexes and sitemaps" for i in range(200))

    passage = best_passage(text, "", limit=300)

    assert text.startswith(passage)
    assert 250 < len(passage) <= 300


def test_a_single_huge_line_is_cut_to_the_limit() -> None:
    passage = best_passage("x" * 5000, "publishable key", limit=300)

    assert passage == "x" * 299


def test_the_window_with_the_query_terms_wins() -> None:
    filler = [f"filler line {i}" for i in range(300)]
    text = "\n".join([*filler, "Use a publishable key in the browser.", *filler])

    passage = best_passage(text, "publishable key", limit=300)

    assert "Use a publishable key in the browser." in passage
    assert not text.startswith(passage)
    assert len(passage) <= 300


def test_a_short_text_is_returned_whole() -> None:
    assert best_passage("short page", "anything") == "short page"
