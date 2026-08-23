def test_workbench_checkpoint_round_trip(client):
    payload = {
        "completed_steps": ["upload-analyze", "keywords"],
        "selected_keywords": [{"word": "перчатки", "heat": "high"}],
        "img_prompt": "clean white product shot",
    }

    saved = client.put("/api/ai-workbench/state/1", json=payload)
    loaded = client.get("/api/ai-workbench/state/1")

    assert saved.json()["success"] is True
    assert loaded.json()["completed_steps"] == payload["completed_steps"]
    assert loaded.json()["selected_keywords"] == payload["selected_keywords"]
    assert loaded.json()["img_prompt"] == payload["img_prompt"]
