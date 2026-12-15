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


def test_versioned_package_is_not_an_email(tmp_path):
    posts = tmp_path / "content/posts"
    posts.mkdir(parents=True)
    (posts / "a.md").write_text("npx skills@1.10.1 add x; mail me at dev@mail.example.org\n")
    assert [l.split(": ")[2] for l in find_leaks(tmp_path)] == ["dev@mail.example.org"]


def test_an_npm_package_scope_is_not_a_handle_but_a_handle_still_is():
    from digest.privacy import scan_text
    assert scan_text("型の検査に typescript と @types/node 24.10.1 を使った") == []
    assert [k for _, k, _ in scan_text("詳しくは @someone まで")] == ["x handle"]


def test_an_ssh_algorithm_name_is_not_an_email_but_an_email_still_is():
    from digest.privacy import scan_text
    assert scan_text("Ciphers chacha20-poly1305@openssh.com,aes256-gcm@openssh.com") == []
    assert scan_text("mail someone@example.com") != []
