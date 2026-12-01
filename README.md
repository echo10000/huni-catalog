# Huni weekly catalog

This is the public data service for Huni Android. The scheduled GitHub Actions job reads the most recent complete worldwide ListenBrainz listening week on Mondays at 10:27 UTC. This measures listens submitted to ListenBrainz. The Android app downloads catalog.json over HTTPS and retains its last valid snapshot.

Run `python -m unittest discover -s tests` and `python update.py` with Python 3.11 or later. The updater reads the [sitewide statistics API](https://api.listenbrainz.org/1/stats/sitewide/recordings?range=week&count=100), the [Cardinote ChordPro collection](https://github.com/cardinote/christmas-chords-lyrics), and reviewed submissions. Cardinote supplies a public-domain carol collection with MIT-licensed arrangements. Each run resolves the current provider revision, checks the declared repertoire and license, and records a revision-specific link for each chart. Its notice is included in the snapshot. The bundled title/artist lookup includes the credited ChoCo index; see CHOCO-NOTICE.txt.

For every ranked track the job first looks for a reviewed recording MBID or normalized title and artist, then prefers lyrics and chords over a bundled chord-only chart. Credits are matched conservatively. queue.json keeps the missing-full-chart backlog, including chord-only results. Rankings and match counts use a single week. The 22 launch editions are available in the songbook independently of chart rank.

## Contribute an arrangement

Open a pull request adding two files under reviewed/, using a stable lowercase kebab-case filename. Supply the complete UTF-8 ChordPro chart (.cho) and a matching .json file with credit (creator and license), source URL, and arrangement name. Optionally include recordingMbid for the specific recording the arrangement accompanies. Window Seat Waltz provides an original example. Reviewers verify the lyrics, chord positions, artist identity, license and offline distribution before merging. Only merged charts are published. Use title, artist, optional key, bracketed guitar chords and verse/chorus directives. Unsupported notation fails the update.

Workflow runs publish both data files in one commit after sources parse and checks pass. The last published commit remains available when a job fails. To onboard another catalog, review its source access, repertoire and license, implement an adapter returning the same chart format, and retain its credits. No credentials are distributed to Android.
