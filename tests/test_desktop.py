"""The app window."""
import json
import math

from app.desktop import smaller_page


def test_page_starts_at_90_percent_and_a_choice_of_the_user_stays(tmp_path):
    file = tmp_path / "Default" / "Preferences"
    smaller_page(tmp_path)
    zoom = json.loads(file.read_text("utf-8"))["partition"]["default_zoom_level"]["x"]
    assert math.isclose(1.2 ** zoom, 0.9)
    file.write_text(json.dumps({"other": 1, "partition": {"default_zoom_level": {"x": 1.5}}}), "utf-8")
    smaller_page(tmp_path)
    assert json.loads(file.read_text("utf-8")) == {"other": 1, "partition": {"default_zoom_level": {"x": 1.5}}}
    file.write_text("broken", "utf-8")
    smaller_page(tmp_path)
    assert file.read_text("utf-8") == "broken"
