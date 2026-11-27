"""Publie sur Instagram les posts du planning dont l'heure est arrivée.

Usage :
  python -m robot.publier             publie ce qui est dû
  python -m robot.publier --verifier  contrôle tout sans rien publier
Variables : IG_TOKEN (secret), MEDIA_BASE (URL publique du dossier du dépôt),
RETARD_MAX_H (défaut 3) : au-delà, un post raté n'est pas publié en retard.
"""
import argparse
import os
import sys
from datetime import datetime, timedelta
from urllib.parse import quote

import requests

from . import planning as P
from .ig import IG, IGError

MEDIA_BASE = os.environ.get("MEDIA_BASE", "https://salamtokyo.github.io/robot").rstrip("/")


def url_of(path):
    rel = path.relative_to(P.ROOT).as_posix()
    return f"{MEDIA_BASE}/{quote(rel)}"


def reachable(url):
    try:
        r = requests.head(url, timeout=30, allow_redirects=True)
        return r.status_code == 200
    except requests.RequestException:
        return False


def due_posts(rows, state, now, retard_max):
    due, missed = [], []
    for r in rows:
        if r.get("statut", "pret") != "pret" or r["id"] in state:
            continue
        try:
            t = P.when(r)
        except ValueError:
            continue
        if t <= now:
            (due if now - t <= retard_max else missed).append(r)
    return sorted(due, key=P.when), missed


def already_online(ig, cap):
    """Garde-fou anti-doublon : même début de légende parmi les 10 derniers posts."""
    head = cap[:80]
    for m in ig.recent_media(limit=10):
        if (m.get("caption") or "")[:80] == head:
            return m
    return None


def publish_row(ig, row):
    cap = P.caption(row)
    f = P.files(row)
    if row["type"] == "image":
        img = f["images"][0]
        params = {"image_url": url_of(img), "caption": cap}
        if f["alts"]:
            params["alt_text"] = f["alts"][0][:1000]
        cid = ig.container(**params)
    elif row["type"] == "reel":
        params = {"media_type": "REELS", "video_url": url_of(f["videos"][0]), "caption": cap,
                  "share_to_feed": "false" if row.get("feed", "").lower() in ("non", "false", "0") else "true"}
        if f["cover"]:
            params["cover_url"] = url_of(f["cover"])
        cid = ig.container(**params)
    else:
        children = []
        for i, p in enumerate(f["items"]):
            if p.suffix.lower() in P.VID_EXT:
                c = ig.container(media_type="VIDEO", video_url=url_of(p), is_carousel_item="true")
            else:
                params = {"image_url": url_of(p), "is_carousel_item": "true"}
                if i < len(f["alts"]) and f["alts"][i].strip():
                    params["alt_text"] = f["alts"][i].strip()[:1000]
                c = ig.container(**params)
            children.append(c)
        for c in children:
            ig.wait_ready(c)
        cid = ig.container(media_type="CAROUSEL", children=",".join(children), caption=cap)
    ig.wait_ready(cid)
    mid = ig.publish(cid)
    try:
        info = ig.media_info(mid)
    except IGError:
        info = {"id": mid}
    return info


def run(verify=False, now=None, ig=None):
    now = now or datetime.now(P.PARIS)
    retard_max = timedelta(hours=float(os.environ.get("RETARD_MAX_H", "3")))
    rows = P.load()
    state = P.load_state()
    errors = []

    # En mode vérification : contrôle de tout le planning à venir.
    # En mode publication : seuls les posts dus sont contrôlés (pas d'alerte en boucle).
    upcoming = [r for r in rows if r.get("statut", "pret") == "pret" and r["id"] not in state]
    if verify:
        for r in upcoming:
            for pb in P.check(r):
                errors.append(f"[{r['id']}] {pb}")
        print(f"Planning : {len(rows)} lignes, {len(upcoming)} posts prêts à venir, {len(state)} déjà publiés.")
        for r in sorted(upcoming, key=lambda x: (x['date'], x['heure'])):
            ok = "OK " if not P.check(r) else "KO "
            print(f"  {ok}{r['date']} {r['heure']}  {r['type']:<9} {r['id']}  {r.get('titre','')}")
        if os.environ.get("IG_TOKEN") or ig:
            try:
                ig = ig or IG()
                me = ig.me()
                used, total = ig.quota()
                print(f"Clé Instagram OK : @{me.get('username')} ({me.get('account_type')}), "
                      f"{me.get('followers_count')} abonnés, quota {used}/{total} sur 24 h.")
            except IGError as e:
                errors.append(f"Clé Instagram : {e}")
            if "--urls" in sys.argv or os.environ.get("CHECK_URLS"):
                for r in upcoming:
                    f = P.files(r)
                    for p in (f["items"] or f["images"] + f["videos"]) + ([f["cover"]] if f["cover"] else []):
                        if not reachable(url_of(p)):
                            errors.append(f"[{r['id']}] pas encore en ligne : {url_of(p)}")
        else:
            print("Pas de clé IG_TOKEN : contrôle du compte sauté.")
        for e in errors:
            print("ERREUR", e)
        return 1 if errors else 0

    due, missed = due_posts(rows, state, now, retard_max)
    rates_path = P.ROOT / "etat" / "rates.json"
    import json
    rates = json.loads(rates_path.read_text()) if rates_path.exists() else []
    for r in missed:
        key = f"{r['id']}@{r['date']} {r['heure']}"
        if key in rates:
            continue  # déjà signalé une fois
        rates.append(key)
        rates_path.parent.mkdir(exist_ok=True)
        rates_path.write_text(json.dumps(rates, indent=2) + "\n")
        errors.append(f"[{r['id']}] prévu le {r['date']} à {r['heure']}, trop tard pour publier "
                      f"(plus de {retard_max.total_seconds()/3600:g} h de retard). Change la date dans planning.csv pour le reprogrammer.")
    if not due:
        print(f"{now:%d/%m %H:%M} : rien à publier.")
    else:
        ig = ig or IG()
        used, total = ig.quota()
        for r in due:
            pbs = P.check(r)
            if pbs:
                errors.append(f"[{r['id']}] non publié : " + " ; ".join(pbs))
                continue
            f = P.files(r)
            medias = f["items"] or f["images"] + f["videos"]
            offline = [url_of(p) for p in medias if not reachable(url_of(p))]
            if offline:
                errors.append(f"[{r['id']}] fichiers pas encore en ligne : {', '.join(offline)}")
                continue
            if used >= total:
                errors.append(f"[{r['id']}] quota Instagram atteint ({used}/{total})")
                break
            dup = already_online(ig, P.caption(r))
            if dup:
                info = {"id": dup["id"], "permalink": dup.get("permalink"), "doublon_evite": True}
            else:
                try:
                    info = publish_row(ig, r)
                    used += 1
                except IGError as e:
                    errors.append(f"[{r['id']}] échec : {e}")
                    continue
            state[r["id"]] = {"publie_le": datetime.now(P.PARIS).isoformat(timespec="seconds"),
                              "prevu": f"{r['date']} {r['heure']}", "type": r["type"],
                              "titre": r.get("titre", ""), "media_id": info.get("id"),
                              "lien": info.get("permalink")}
            P.save_state(state)  # écrit tout de suite : pas de double publication
            print(f"Publié {r['id']} : {info.get('permalink')}")

    for e in errors:
        print("ERREUR", e)
    return 1 if errors else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verifier", action="store_true")
    ap.add_argument("--urls", action="store_true")
    a = ap.parse_args()
    sys.exit(run(verify=a.verifier))
