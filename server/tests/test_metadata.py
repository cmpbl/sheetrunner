from metadata import MetadataStore, details_from_filename


def test_details_from_filename():
    assert details_from_filename("Bach - Invention No. 1 (BWV 772).pdf") == {
        "composer": "Bach", "arranger": "", "title": "Invention No. 1 (BWV 772)", "starred": False,
    }
    assert details_from_filename("Pride and Prejudice.pdf")["title"] == "Pride and Prejudice"
    assert details_from_filename("Pride and Prejudice.pdf")["composer"] == ""


def test_store_persists_updates_and_renames(tmp_path):
    path = tmp_path / "metadata.json"
    store = MetadataStore(path)
    assert store.get("Satie - Gymnopédie No. 1.pdf")["composer"] == "Satie"
    store.update("Satie - Gymnopédie No. 1.pdf", {"composer": "Erik Satie", "starred": True})
    store.rename("Satie - Gymnopédie No. 1.pdf", "gymnopedie.pdf")

    reloaded = MetadataStore(path)
    assert reloaded.get("gymnopedie.pdf") == {
        "composer": "Erik Satie", "arranger": "", "title": "Gymnopédie No. 1", "starred": True,
    }
    reloaded.remove("gymnopedie.pdf")
    assert "gymnopedie.pdf" not in MetadataStore(path)._data


def test_unknown_fields_rejected(tmp_path):
    store = MetadataStore(tmp_path / "m.json")
    try:
        store.update("x.pdf", {"tempo": 90})
    except ValueError:
        return
    raise AssertionError("expected ValueError")
