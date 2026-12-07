"""Tests hors ligne : une fausse API Instagram remplace graph.instagram.com."""
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from robot import ig as IGM
from robot import planning as P
from robot import publier, stats

TOKEN = "SECRET-TOKEN-123"


class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status
        self.text = json.dumps(data)
        self.content = self.text.encode()

    def json(self):
        return self._d


class FakeAPI:
    """Imite les réponses utiles de l'API et note les appels."""

    def __init__(self, fail_metric=None):
        self.headers = {}
        self.calls = []
        self.n = 0
        self.status_polls = {}
        self.published = []
        self.fail_metric = fail_metric

    def get(self, url, params=None, timeout=None):
        assert TOKEN not in url and TOKEN not in json.dumps(params)
        self.calls.append(("GET", url, params))
        if url.endswith("/me"):
            return Resp({"user_id": "1784", "username": "salamtokyo.jp", "account_type": "BUSINESS",
                         "followers_count": 42, "media_count": 3})
        if url.endswith("content_publishing_limit"):
            return Resp({"data": [{"quota_usage": 1, "config": {"quota_total": 100}}]})
        if url.endswith("/1784/media"):
            return Resp({"data": [{"id": m, "caption": c, "media_type": "IMAGE", "permalink": f"https://ig/p/{m}",
                                   "timestamp": "2026-11-28T18:00:00+0000", "like_count": 5,
                                   "comments_count": 1} for m, c in self.published]})
        if url.endswith("/insights"):
            metrics = params["metric"].split(",")
            if self.fail_metric and self.fail_metric in metrics:
                return Resp({"error": {"message": "metric not supported", "code": 100}}, 400)
            return Resp({"data": [{"name": m, "total_value": {"value": 7}} for m in metrics]})
        cid = url.rsplit("/", 1)[1]
        if params and params.get("fields") == "status_code,status":
            k = self.status_polls.get(cid, 0)
            self.status_polls[cid] = k + 1
            return Resp({"status_code": "IN_PROGRESS" if k == 0 else "FINISHED"})
        if params and "permalink" in params.get("fields", ""):
            return Resp({"id": cid, "permalink": f"https://ig/p/{cid}"})
        return Resp({"error": {"message": "unknown"}}, 404)

    def post(self, url, data=None, timeout=None):
        assert TOKEN not in json.dumps(data)
        self.calls.append(("POST", url, data))
        if url.endswith("/media"):
            self.n += 1
            self.last_caption = data.get("caption")
            return Resp({"id": f"c{self.n}"})
        if url.endswith("/media_publish"):
            mid = f"m{data['creation_id']}"
            self.published.insert(0, (mid, self.last_caption))
            return Resp({"id": mid})
        return Resp({"error": {"message": "unknown"}}, 404)


def jpeg(path, size=(1080, 1350)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (120, 200, 170)).save(path, "JPEG")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for d in ("medias", "legendes", "etat"):
        (tmp_path / d).mkdir()
    monkeypatch.setattr(P, "ROOT", tmp_path)
    monkeypatch.setattr(publier, "reachable", lambda url: True)
    monkeypatch.setenv("IG_TOKEN", TOKEN)
    return tmp_path


def write_plan(root, rows):
    head = "id,date,heure,type,titre,statut,feed\n# commentaire,,,,,,\n"
    (root / "planning.csv").write_text(head + "\n".join(rows) + "\n")


def make_ig(api):
    return IGM.IG(token=TOKEN, session=api, sleep=lambda s: None)


def test_carrousel_publie_une_seule_fois(repo):
    write_plan(repo, ["car1,2026-11-28,19:00,carrousel,6 words,pret,",
                      "car2,2026-11-29,19:00,carrousel,Pray,pret,"])
    for i in range(1, 9):
        jpeg(repo / "medias/car1" / f"{i:02d}.jpg")
    (repo / "medias/car1/alt.txt").write_text("Couverture\nMot 1\n")
    (repo / "legendes/car1.txt").write_text("6 words to read any label 🇯🇵\n#halaltokyo")
    api = FakeAPI()
    now = datetime(2026, 11, 28, 19, 5, tzinfo=P.PARIS)
    assert publier.run(now=now, ig=make_ig(api)) == 0
    posts = [c for c in api.calls if c[0] == "POST"]
    assert len(posts) == 10  # 8 enfants + carrousel + publication
    car = [c for c in posts if c[2].get("media_type") == "CAROUSEL"][0][2]
    assert car["children"] == ",".join(f"c{i}" for i in range(1, 9))
    assert posts[0][2]["alt_text"] == "Couverture"
    assert posts[0][2]["image_url"].endswith("/medias/car1/01.jpg")
    st = json.loads((repo / "etat/publies.json").read_text())
    assert st["car1"]["lien"] == "https://ig/p/mc9" and "car2" not in st
    # Deuxième passage 10 min plus tard : rien de neuf
    api2 = FakeAPI()
    assert publier.run(now=now.replace(minute=15), ig=make_ig(api2)) == 0
    assert not [c for c in api2.calls if c[0] == "POST"]


def test_reel_avec_couverture(repo):
    write_plan(repo, ["ep2,2026-11-30,19:00,reel,EP2,pret,non"])
    d = repo / "medias/ep2"
    d.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=green:s=540x960:d=4:r=30",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(d / "video.mp4")], check=True)
    jpeg(d / "cover.jpg", (1080, 1920))
    (repo / "legendes/ep2.txt").write_text("EP2 Konbini")
    assert P.check(P.load()[0]) == []
    api = FakeAPI()
    assert publier.run(now=datetime(2026, 11, 30, 19, 1, tzinfo=P.PARIS), ig=make_ig(api)) == 0
    c = [x for x in api.calls if x[0] == "POST"][0][2]
    assert c["media_type"] == "REELS" and c["share_to_feed"] == "false"
    assert c["video_url"].endswith("/medias/ep2/video.mp4") and c["cover_url"].endswith("cover.jpg")


def test_controles_bloquent(repo):
    write_plan(repo, ["bad,2026-11-28,19:00,carrousel,Bad,pret,"])
    d = repo / "medias/bad"
    jpeg(d / "01.jpg", (1080, 1920))  # 9:16 interdit en image
    Image.new("RGB", (1080, 1350)).save(d / "02.jpg", "PNG")  # PNG déguisé
    (repo / "legendes/bad.txt").write_text("x " + "#tag " * 31)
    pbs = " | ".join(P.check(P.load()[0]))
    assert "ratio" in pbs and "PNG" in pbs and "30 hashtags" in pbs
    api = FakeAPI()
    assert publier.run(now=datetime(2026, 11, 28, 19, 5, tzinfo=P.PARIS), ig=make_ig(api)) == 1
    assert not [c for c in api.calls if c[0] == "POST"]


def test_retard_signale_une_fois(repo):
    write_plan(repo, ["late,2026-11-28,12:00,image,Late,pret,"])
    jpeg(repo / "medias/late/01.jpg")
    (repo / "legendes/late.txt").write_text("late")
    now = datetime(2026, 11, 28, 19, 0, tzinfo=P.PARIS)
    assert publier.run(now=now, ig=make_ig(FakeAPI())) == 1
    assert publier.run(now=now, ig=make_ig(FakeAPI())) == 0
    assert P.load_state() == {}


def test_brouillon_et_futur_ignores(repo):
    write_plan(repo, ["b,2026-11-28,10:00,image,B,brouillon,", "f,2026-12-01,19:00,image,F,pret,"])
    for i in ("b", "f"):
        jpeg(repo / f"medias/{i}/01.jpg")
        (repo / f"legendes/{i}.txt").write_text(i)
    api = FakeAPI()
    assert publier.run(now=datetime(2026, 11, 28, 19, 0, tzinfo=P.PARIS), ig=make_ig(api)) == 0
    assert not api.calls  # aucun appel réseau quand rien n'est dû


def test_anti_doublon(repo):
    write_plan(repo, ["d,2026-11-28,19:00,image,D,pret,"])
    jpeg(repo / "medias/d/01.jpg")
    (repo / "legendes/d.txt").write_text("Déjà en ligne")
    api = FakeAPI()
    api.published = [("m99", "Déjà en ligne")]
    assert publier.run(now=datetime(2026, 11, 28, 19, 1, tzinfo=P.PARIS), ig=make_ig(api)) == 0
    assert not [c for c in api.calls if c[0] == "POST"]
    assert json.loads((repo / "etat/publies.json").read_text())["d"]["media_id"] == "m99"


def test_verifier_et_cle_masquee(repo, capsys):
    write_plan(repo, ["v,2026-12-01,19:00,image,V,pret,"])
    jpeg(repo / "medias/v/01.jpg")
    (repo / "legendes/v.txt").write_text("v")
    assert publier.run(verify=True, ig=make_ig(FakeAPI())) == 0
    out = capsys.readouterr().out
    assert "@salamtokyo.jp" in out and "quota 1/100" in out and TOKEN not in out


def test_erreur_api_sans_cle(repo):
    class Boom(FakeAPI):
        def get(self, url, params=None, timeout=None):
            return Resp({"error": {"message": f"bad token {TOKEN}", "code": 190}}, 400)
    with pytest.raises(IGM.IGError) as e:
        make_ig(Boom()).me()
    assert TOKEN not in str(e.value) and "190" in str(e.value)


def test_stats(repo):
    api = FakeAPI(fail_metric="follows_and_unfollows")
    api.published = [("m1", "Where to pray in Tokyo\n…")]
    assert stats.run(ig=make_ig(api), today="2026-12-01") == 0
    resume = (repo / "stats/resume.md").read_text()
    assert "@salamtokyo.jp" in resume and "Where to pray in Tokyo" in resume and "| 7 |" in resume
    assert "2026-12-01" in (repo / "stats/historique.csv").read_text()


def test_sans_cle_pas_d_echec(repo, monkeypatch):
    """Sans clé (robot en sommeil), stats et prolongation finissent en succès : pas d'e-mail."""
    import os, subprocess, sys
    env = {k: v for k, v in os.environ.items() if k != "IG_TOKEN"}
    root = Path(__file__).resolve().parent.parent
    for mod in ("robot.stats", "robot.jeton"):
        r = subprocess.run([sys.executable, "-m", mod], cwd=root, env=env, capture_output=True, text=True)
        assert r.returncode == 0 and "sommeil" in r.stdout
