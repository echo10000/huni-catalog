import unittest
import update


class CatalogTests(unittest.TestCase):
    def test_chordpro_keeps_pickups_alignment_and_chorus(self):
        chart = update.parse_chordpro("{title: Test}\n{soc}\nBefore [Bb]one and [F#]two\n{eoc}\n{chorus}")
        self.assertEqual(chart["score"].count("[]Before [B♭]one and [F♯]two"), 2)

    def test_preference_artist_identity_and_queue(self):
        tracks = [dict(track_name="T",artist_name="A",recording_mbid=""),
                  dict(track_name="T",artist_name="Different",recording_mbid=""),
                  dict(track_name="Alternate name",artist_name="A",recording_mbid="recording"),
                  dict(track_name="C",artist_name="A",recording_mbid="")]
        payload = dict(range="week",from_ts=0,to_ts=604800,recordings=tracks*25)
        archive=[dict(title="T",artist="A",id="choco-1"),dict(title="C",artist="A",id="choco-2")]
        full=[dict(title="T",artist="A",id="live-full",recordingMbid="recording")]
        result=update.generate(payload,full,"license",archive)
        self.assertEqual(result["counts"],dict(full=50,chordOnly=25,unmatched=25))
        self.assertEqual([r["chartId"] for r in result["rankings"][:4]],["live-full","","live-full","choco-2"])
        with self.assertRaises(ValueError):
            update.generate(dict(payload,recordings=[]),full,"license",archive)
