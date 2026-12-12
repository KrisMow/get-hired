"""A Sighting's text keeps its line breaks, so the ad's bullet lists stay lines the
requirement extractor can read."""

from __future__ import annotations

from jobpipe.fit import requirement_lines
from jobpipe.sightings import normalise

AD = ("Vos missions :\r\n"
      "- Développer   des connecteurs API\n"
      "-  Documenter les scénarios\n\n\n\n"
      "Profil recherché :\n"
      "- Python exigé\n"
      "- 3 ans d'expérience minimum\n")


def test_text_keeps_its_lines_and_bullets_reach_the_requirement_extractor():
    sighting = normalise({"title": "Intégrateur", "company": "Garonne", "location": "Toulouse",
                          "text": AD, "url": "https://example.fr/o/1", "source": "x"})

    assert sighting.text == ("Vos missions :\n- Développer des connecteurs API\n"
                             "- Documenter les scénarios\n\nProfil recherché :\n"
                             "- Python exigé\n- 3 ans d'expérience minimum")
    assert len(requirement_lines(sighting.text)) >= 2
