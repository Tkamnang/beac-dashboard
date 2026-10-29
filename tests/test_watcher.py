from app.watcher import wait_until_stable


def test_wait_until_stable(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"x" * 10)
    assert wait_until_stable(f, timeout=3, interval=0.1)
    assert not wait_until_stable(tmp_path / "missing.pdf", timeout=1, interval=0.1)
