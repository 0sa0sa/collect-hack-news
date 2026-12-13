from digest.privacy import find_leaks


def test_flags_personal_info_in_posts(tmp_path):
    posts = tmp_path / "content/posts"
    posts.mkdir(parents=True)
    (posts / "a.md").write_text("ran in /Users/alice/x, ping @alice_dev or a@b.co\n")
    kinds = [l.split(": ")[1] for l in find_leaks(tmp_path)]
    assert sorted(kinds) == ["email", "home path", "x handle"]


def test_clean_post_passes(tmp_path):
    posts = tmp_path / "content/posts"
    posts.mkdir(parents=True)
    (posts / "a.md").write_text("Show HN demo, see https://example.com/@scope/pkg\n")
    assert find_leaks(tmp_path) == []
