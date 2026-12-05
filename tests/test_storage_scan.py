from tests.storage_scan import stored_bytes


def test_reads_side_files_before_the_database_and_skips_files_that_vanish(tmp_path):
    (tmp_path / "farm.sqlite3").write_bytes(b"main")
    (tmp_path / "farm.sqlite3-wal").write_bytes(b"wal")
    order = []

    def read(path):
        order.append(path.name)
        if path.name == "farm.sqlite3-wal":
            raise FileNotFoundError(path)  # SQLite checkpointed and removed it after listing
        return path.read_bytes()

    assert stored_bytes(tmp_path / "farm.sqlite3", read=read) == [b"main"]
    assert order == ["farm.sqlite3-wal", "farm.sqlite3"]


def test_a_missing_main_database_is_an_error(tmp_path):
    import pytest

    with pytest.raises(FileNotFoundError):
        stored_bytes(tmp_path / "farm.sqlite3")
