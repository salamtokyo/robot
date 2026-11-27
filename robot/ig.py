"""Client minimal pour l'API Instagram (connexion Instagram, hôte graph.instagram.com).

Doc : https://developers.facebook.com/documentation/instagram-platform/content-publishing
La clé (IG_TOKEN) n'apparaît jamais dans les journaux : elle passe par l'en-tête
Authorization et les messages d'erreur sont nettoyés.
"""
import os
import time

import requests

API_VERSION = os.environ.get("IG_API_VERSION", "v27.0")
BASE = f"https://graph.instagram.com/{API_VERSION}"


class IGError(Exception):
    pass


class IG:
    def __init__(self, token=None, session=None, sleep=time.sleep):
        self.token = token or os.environ.get("IG_TOKEN", "").strip()
        if not self.token:
            raise IGError("Clé IG_TOKEN absente (secret GitHub non configuré).")
        self.s = session or requests.Session()
        self.s.headers["Authorization"] = f"Bearer {self.token}"
        self.sleep = sleep
        self._uid = None

    # -- bas niveau -------------------------------------------------------
    def _clean(self, text):
        return str(text).replace(self.token, "***")

    def call(self, method, path, **params):
        url = path if path.startswith("http") else f"{BASE}/{path.lstrip('/')}"
        try:
            if method == "GET":
                r = self.s.get(url, params=params, timeout=60)
            else:
                r = self.s.post(url, data=params, timeout=120)
        except requests.RequestException as e:
            raise IGError(self._clean(f"Réseau : {e}")) from None
        try:
            data = r.json()
        except ValueError:
            data = {"raw": r.text[:300]}
        if r.status_code >= 400 or "error" in data:
            err = data.get("error", data)
            msg = err.get("message", err) if isinstance(err, dict) else err
            code = err.get("code", "") if isinstance(err, dict) else ""
            raise IGError(self._clean(f"API {r.status_code} {code} : {msg}"))
        return data

    # -- compte -----------------------------------------------------------
    def me(self):
        return self.call("GET", "me", fields="user_id,username,account_type,followers_count,follows_count,media_count")

    @property
    def uid(self):
        if not self._uid:
            self._uid = str(self.me()["user_id"])
        return self._uid

    def quota(self):
        d = self.call("GET", f"{self.uid}/content_publishing_limit", fields="quota_usage,config")
        row = (d.get("data") or [{}])[0]
        return row.get("quota_usage", 0), (row.get("config") or {}).get("quota_total", 100)

    # -- publication ------------------------------------------------------
    def container(self, **params):
        return self.call("POST", f"{self.uid}/media", **params)["id"]

    def wait_ready(self, cid, timeout=900, every=15):
        """Attend que le conteneur soit FINISHED (vidéos : traitement asynchrone)."""
        waited = 0
        while True:
            st = self.call("GET", cid, fields="status_code,status").get("status_code")
            if st in ("FINISHED", "PUBLISHED"):
                return st
            if st in ("ERROR", "EXPIRED"):
                detail = self.call("GET", cid, fields="status").get("status", "")
                raise IGError(f"Conteneur {st} : {detail}")
            if waited >= timeout:
                raise IGError(f"Conteneur toujours {st} après {timeout} s")
            self.sleep(every)
            waited += every

    def publish(self, cid):
        return self.call("POST", f"{self.uid}/media_publish", creation_id=cid)["id"]

    def media_info(self, mid):
        return self.call("GET", mid, fields="id,permalink,timestamp,media_type,media_product_type")

    def recent_media(self, limit=25):
        fields = "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count"
        return self.call("GET", f"{self.uid}/media", fields=fields, limit=limit).get("data", [])

    def insights(self, obj, metrics, **extra):
        """Demande les métriques ensemble, puis une par une si l'API en refuse une."""
        out = {}
        try:
            d = self.call("GET", f"{obj}/insights", metric=",".join(metrics), **extra)
            rows = d.get("data", [])
        except IGError:
            rows = []
            for m in metrics:
                try:
                    rows += self.call("GET", f"{obj}/insights", metric=m, **extra).get("data", [])
                except IGError:
                    pass
        for row in rows:
            if "total_value" in row:
                out[row["name"]] = row["total_value"].get("value")
            elif row.get("values"):
                out[row["name"]] = row["values"][-1].get("value")
        return out


def refresh_token(token, session=None):
    """Prolonge une clé longue durée de 60 jours (clé âgée d'au moins 24 h)."""
    s = session or requests.Session()
    r = s.get("https://graph.instagram.com/refresh_access_token",
              params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=60)
    data = r.json() if r.content else {}
    if r.status_code >= 400 or "access_token" not in data:
        msg = str(data.get("error", data)).replace(token, "***")
        raise IGError(f"Renouvellement refusé : {msg}")
    return data["access_token"], int(data.get("expires_in", 0))
