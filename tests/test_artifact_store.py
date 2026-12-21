from engineering_guru.artifacts.store import ArtifactIntegrityError, FileSystemArtifactStore


def test_artifact_round_trip_and_deduplication(tmp_path):
    store = FileSystemArtifactStore(tmp_path)
    first = store.put(b"test report", media_type="text/plain")
    second = store.put(b"test report", media_type="text/plain")
    assert first.digest == second.digest
    assert store.get(first) == b"test report"
    assert store.exists(first)


def test_artifact_size_limit_is_enforced(tmp_path):
    store = FileSystemArtifactStore(tmp_path, max_artifact_bytes=3)
    try:
        store.put(b"four")
    except ValueError as exc:
        assert "size limit" in str(exc)
    else:
        raise AssertionError("Expected size limit failure")


def test_artifact_tampering_is_detected(tmp_path):
    store = FileSystemArtifactStore(tmp_path)
    reference = store.put(b"original")
    path = tmp_path / reference.digest[:2] / reference.digest[2:]
    path.write_bytes(b"tampered")
    try:
        store.get(reference)
    except ArtifactIntegrityError:
        pass
    else:
        raise AssertionError("Expected integrity failure")
