"""Publish Huni's weekly catalog using Python 3.11+. Run from any directory."""
import concurrent.futures
import datetime as dt
import io
import json
import os
import re
import tempfile
import unicodedata
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEEK = "https://api.listenbrainz.org/1/stats/sitewide/recordings?range=week&count=100"
CARDINOTE = "https://github.com/cardinote/christmas-chords-lyrics"
REF = "https://api.github.com/repos/cardinote/christmas-chords-lyrics/commits/master"
CHORD = re.compile(r"[A-G](?:[#b♯♭])?(?:maj7|m7|m9|m|7|dim7|dim|aug|sus2|sus4|5)?")
PITCH = "C C♯ D E♭ E F F♯ G A♭ A B♭ B".split()


def fetch(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "HuniWeekly/1.0 (+https://github.com/echo10000/huni-catalog)"})
    with urllib.request.urlopen(req, timeout=45) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Oversized response from {url}")
    return data


def identity(s):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", s).casefold()))


def normalized(symbol):
    if not CHORD.fullmatch(symbol):
        raise ValueError(f"Unsupported chord: {symbol}")
    letter, accidental, suffix = re.fullmatch(r"([A-G])([#b♯♭]?)(.*)", symbol).groups()
    pitch = PITCH.index(letter) + int(accidental in ("#", "♯")) - int(accidental in ("b", "♭"))
    return PITCH[pitch % 12] + suffix


def parse_chordpro(text):
    meta, score, chorus = {}, [], []
    capture = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            continue
        if line.startswith("{"):
            if not line.endswith("}"):
                raise ValueError(f"Malformed directive: {line}")
            name, _, arg = line[1:-1].partition(":")
            name = name.strip().lower()
            if name in ("title", "subtitle", "artist", "key"):
                meta[name] = arg.strip()
            elif name in ("start_of_verse", "sov", "start_of_chorus", "soc"):
                is_chorus = name in ("start_of_chorus", "soc")
                score.append(arg.strip() or ("Chorus" if is_chorus else "Verse"))
                if is_chorus:
                    capture = len(score) - 1
            elif name in ("end_of_chorus", "eoc") and capture is not None:
                chorus, capture = score[capture:].copy(), None
            elif name in ("repeat", "chorus"):
                if chorus:
                    score.extend(chorus)
                else:
                    score.append(arg.strip() or "Repeat")
            elif name in ("comment", "c"):
                score.append(arg.strip())
            elif name not in ("define","end_of_verse","eov","end_of_chorus","eoc"):
                raise ValueError(f"Unsupported directive: {name}")
            continue
        if not line:
            score.append("")
            continue
        # [] marks lyric text before the first chord (or a chordless lyric line).
        lyric = re.sub(r"\[([^]]+)]", lambda m: "[" + normalized(m[1]) + "]", line)
        if "[" in re.sub(r"\[[^]]*]", "", lyric) or "]" in re.sub(r"\[[^]]*]", "", lyric):
            raise ValueError("Unpaired chord delimiter")
        score.append(lyric if lyric.startswith("[") else "[]" + lyric)
    body = "\n".join(score).strip()
    if not meta.get("title") or not re.search(r"\[[A-G]", body) or not any(
            any(c.isalpha() for c in re.sub(r"\[[^]]*]", "", line))
            for line in score if line.startswith("[")):
        raise ValueError("Chart needs title, lyrics and chords")
    return dict(title=meta["title"], artist=meta.get("artist") or meta.get("subtitle") or "Traditional",
                key=normalized(meta["key"]) if meta.get("key") else "", score=body)


def cardinote():
    revision = json.loads(fetch(REF, 2_000_000))["sha"]
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Invalid provider revision")
    data = fetch(f"https://codeload.github.com/cardinote/christmas-chords-lyrics/zip/{revision}", 32_000_000)
    charts = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        readme = archive.read(next(p for p in archive.namelist() if p.endswith("/README.md"))).decode()
        if "songs in the public domain" not in readme.lower():
            raise ValueError("Recheck the provider repertoire terms")
        for name in sorted(archive.namelist()):
            if "/src/" not in name or not name.endswith(".txt"):
                continue
            chart = parse_chordpro(archive.read(name).decode("utf-8-sig"))
            chart.update(id="live-cardinote-" + Path(name).stem.lower(), arrangement="Cardinote songbook",
                         credit="Cardinote Inc. · MIT", source=f"{CARDINOTE}/blob/{revision}/src/{Path(name).name}")
            charts.append(chart)
        notice = archive.read(next(p for p in archive.namelist() if p.endswith("/LICENSE"))).decode()
    if not charts or "MIT License" not in notice:
        raise ValueError("Missing Cardinote source or license")
    return charts, notice


def reviewed():
    charts = []
    for path in sorted((ROOT/"reviewed").glob("*.cho")):
        sidecar = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        if not all(sidecar.get(k) for k in ("credit","source","arrangement")):
            raise ValueError(f"Incomplete credits for {path}")
        chart = parse_chordpro(path.read_text(encoding="utf-8-sig"))
        chart.update(id="live-reviewed-" + path.stem, **{k:sidecar[k] for k in ("credit","source","arrangement")})
        if sidecar.get("recordingMbid"):
            chart["recordingMbid"] = sidecar["recordingMbid"]
        charts.append(chart)
    return charts


def generate(payload, charts, notice, bundled):
    tracks = payload["recordings"]
    if len(tracks) != 100 or payload["range"] != "week" or not payload["from_ts"] < payload["to_ts"]:
        raise ValueError("Incomplete weekly ranking")
    by_name, by_id = {}, {}
    for entry in [*bundled, *charts]:
        pair = identity(entry["title"]), identity(entry["artist"])
        by_name.setdefault(pair, []).append(entry)
        if entry.get("recordingMbid"):
            by_id.setdefault(entry["recordingMbid"], []).append(entry)
    rankings = []
    for rank, track in enumerate(tracks, 1):
        title, artist = track["track_name"].strip(), track["artist_name"].strip()
        if not title or not artist:
            raise ValueError("Missing track identity")
        mbid = track.get("recording_mbid") or ""
        candidates = by_id.get(mbid) or by_name.get((identity(title), identity(artist)), [])
        choice = next((c for c in candidates if not c["id"].startswith("choco-")), None)
        choice = choice or next(iter(candidates), None)
        status = "unmatched" if not choice else ("chordOnly" if choice["id"].startswith("choco-") else "full")
        rankings.append(dict(rank=rank, title=title, artist=artist, mbid=mbid, status=status,
                             chartId=choice["id"] if choice else ""))
    counts = Counter(t["status"] for t in rankings)
    return dict(schema=1, source="ListenBrainz", market="Global",
                start=dt.datetime.fromtimestamp(payload["from_ts"],dt.timezone.utc).date().isoformat(),
                end=dt.datetime.fromtimestamp(payload["to_ts"]-1,dt.timezone.utc).date().isoformat(),
                charts=charts, rankings=rankings, notice=notice,
                counts={k:counts[k] for k in ("full","chordOnly","unmatched")})


def atomic(path, value):
    content = json.dumps(value,ensure_ascii=False,separators=(",",":")) + "\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",delete=False) as f:
        f.write(content)
    os.replace(f.name,path)


def main():
    bundled = []
    for line in (ROOT/"bundled.tsv").read_text(encoding="utf-8").splitlines():
        uid,title,artist=line.split("\t")
        bundled.append(dict(id=uid,title=title,artist=artist))
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        ranks = pool.submit(fetch,WEEK,2_000_000)
        upstream,notice = cardinote()
        payload = json.loads(ranks.result())["payload"]
    result = generate(payload, upstream+reviewed(),notice,bundled)
    queue_path = ROOT/"queue.json"
    prior = json.loads(queue_path.read_text(encoding="utf-8")) if queue_path.exists() else []
    queue = {(identity(t["title"]),identity(t["artist"])):t for t in prior}
    for track in result["rankings"]:
        if track["status"] != "full":
            queue[identity(track["title"]),identity(track["artist"])] = dict(track,lastSeen=result["end"])
    full = {(identity(c["title"]),identity(c["artist"])) for c in [*bundled,*result["charts"]] if not c["id"].startswith("choco-")}
    resolved = {t["mbid"] for t in result["rankings"] if t["status"]=="full" and t["mbid"]}
    resolved.update(c["recordingMbid"] for c in result["charts"] if c.get("recordingMbid"))
    current=ROOT/"catalog.json"
    if current.exists() and json.loads(current.read_text(encoding="utf-8"))["end"] > result["end"]:
        raise ValueError("Upstream ranking moved backwards")
    atomic(queue_path,[t for key,t in queue.items() if key not in full and t.get("mbid") not in resolved])
    atomic(current,result)
    print(result["start"],result["end"],result["counts"],"full editions imported:",len(result["charts"]))


if __name__=="__main__":
    main()
