"""Prolonge la clé Instagram (valable 60 jours) et la réenregistre si elle a changé.

Lancé le 1er et le 15 de chaque mois. Si l'API renvoie une nouvelle clé et que le
secret GH_PAT existe, le workflow la réécrit dans le secret IG_TOKEN (voir jeton.yml).
La clé n'est jamais affichée.
"""
import os
import sys

from .ig import IGError, refresh_token


def main():
    old = os.environ.get("IG_TOKEN", "").strip()
    if not old:
        print("::notice::Pas de clé IG_TOKEN : rien à prolonger (robot en sommeil).")
        return 0
    try:
        new, expires = refresh_token(old)
    except IGError as e:
        print("ERREUR", e)
        return 1
    print(f"Clé prolongée : valable encore {expires // 86400} jours.")
    out = os.environ.get("GITHUB_OUTPUT")
    changed = new != old
    if out:
        with open(out, "a") as f:
            f.write(f"changed={'true' if changed else 'false'}\n")
    if changed:
        print(f"::add-mask::{new}")
        with open(os.environ.get("NEW_TOKEN_FILE", "/tmp/ig_new_token"), "w") as f:
            f.write(new)
        print("L'API a renvoyé une nouvelle clé : elle sera réenregistrée.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
