

def test_an_image_a_post_uses_must_be_committed_not_just_on_disk(tmp_path):
    import subprocess
    from digest.media import untracked_images
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/media").mkdir(parents=True)
    (tmp_path / "content/posts/p.md").write_text('<img src="../../media/x-chart.svg"> <video src="../../media/x.mp4">')
    (tmp_path / "content/media/x-chart.svg").write_text("<svg/>")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    assert untracked_images(tmp_path) == ["x-chart.svg"]
    subprocess.run(["git", "add", "content/media/x-chart.svg"], cwd=tmp_path, check=True)
    assert untracked_images(tmp_path) == []
