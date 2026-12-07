"""Relève les chiffres Instagram une fois par jour.

Écrit :
  stats/AAAA-MM-JJ.json  le détail du jour
  stats/resume.md        un tableau court, lu par Claude (peu d'usage)
  stats/historique.csv   une ligne par jour pour le compte
"""
import csv
import json
import sys
from datetime import datetime

from . import planning as P
from .ig import IG, IGError

MEDIA_METRICS = ["views", "reach", "saved", "shares", "likes", "comments", "total_interactions"]
ACCOUNT_METRICS = ["views", "reach", "profile_views", "accounts_engaged", "total_interactions",
                   "website_clicks", "follows_and_unfollows"]


def run(ig=None, today=None):
    ig = ig or IG()
    today = today or datetime.now(P.PARIS).date().isoformat()
    me = ig.me()
    account = ig.insights(ig.uid, ACCOUNT_METRICS, period="day", metric_type="total_value")
    medias = []
    for m in ig.recent_media(limit=30):
        try:
            ins = ig.insights(m["id"], MEDIA_METRICS)
        except IGError:
            ins = {}
        medias.append({
            "id": m["id"], "date": (m.get("timestamp") or "")[:10],
            "type": m.get("media_product_type") or m.get("media_type"),
            "legende": (m.get("caption") or "").split("\n")[0][:60],
            "lien": m.get("permalink"), "likes": m.get("like_count"),
            "commentaires": m.get("comments_count"), **ins})

    out_dir = P.ROOT / "stats"
    out_dir.mkdir(exist_ok=True)
    data = {"date": today, "compte": {"username": me.get("username"),
            "abonnes": me.get("followers_count"), "posts": me.get("media_count"), **account},
            "posts": medias}
    (out_dir / f"{today}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    hist = out_dir / "historique.csv"
    cols = ["date", "abonnes", "posts"] + ACCOUNT_METRICS
    rows = []
    if hist.exists():
        with open(hist, newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["date"] != today]
    rows.append({k: data["compte"].get(k, "") if k != "date" else today for k in cols})
    with open(hist, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    def n(v):
        return "–" if v in (None, "") else v

    c = data["compte"]
    lines = [f"# Stats Instagram @{c['username']} — {today}", "",
             f"Abonnés : **{n(c['abonnes'])}** · posts : {n(c['posts'])} · hier : vues {n(c.get('views'))}, "
             f"comptes touchés {n(c.get('reach'))}, visites du profil {n(c.get('profile_views'))}, "
             f"clics sur le lien {n(c.get('website_clicks'))}", "",
             "| Date | Type | Post | Vues | Portée | Enreg. | Partages | J'aime | Comm. |",
             "|---|---|---|---|---|---|---|---|---|"]
    for m in medias:
        lines.append(f"| {m['date']} | {m['type']} | [{m['legende'].replace('|', '/')}]({m['lien']}) | "
                     f"{n(m.get('views'))} | {n(m.get('reach'))} | {n(m.get('saved'))} | {n(m.get('shares'))} | "
                     f"{n(m.get('likes'))} | {n(m.get('comments'))} |")
    (out_dir / "resume.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:3]))
    return 0


if __name__ == "__main__":
    import os
    if not os.environ.get("IG_TOKEN", "").strip():
        # Robot en sommeil : la publication passe par Buffer, pas de clé Instagram ici.
        print("::notice::Pas de clé IG_TOKEN : stats sautées (robot en sommeil).")
        sys.exit(0)
    try:
        sys.exit(run())
    except IGError as e:
        print("ERREUR", e)
        sys.exit(1)
