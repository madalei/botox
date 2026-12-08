"""
Vérifie une clé d'API Coinbase (CDP) SANS passer d'ordre : format de la clé, droits, solde du compte, prix BTC/EUR.

À lancer après avoir mis la clé dans backend/.env (COINBASE_API_KEY_NAME, COINBASE_API_PRIVATE_KEY) :
    python scripts/check_coinbase_key.py               # clé locale : lecture seule attendue
    python scripts/check_coinbase_key.py --role server  # clé du serveur : lecture + trading attendus
    python scripts/check_coinbase_key.py --portfolio botox-wallet  # vérifie aussi le portefeuille ciblé

Une clé Coinbase est rattachée à un seul portefeuille (choisi à sa création) : soldes lus et ordres passés sont
ceux de ce portefeuille. Le script affiche son nom.

Le script ne démarre pas le backend (aucun bot relancé) et n'appelle que des routes de lecture ; l'adaptateur est
de toute façon créé en mode simulation, un ordre ne pourrait pas partir. La clé privée n'est jamais affichée.
"""
import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.infrastructure.adapters.coinbase_adapter import CoinbaseAdapter  # noqa: E402
from app.services.wallet import read_wallet  # noqa: E402

ECDSA_NAME = re.compile(r"^organizations/[^/]+/apiKeys/[^/]+$")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)


def check_key_format(name: str, secret: str) -> tuple[list[str], list[str]]:
    """(erreurs, infos) sur le format de la clé, sans appel réseau. secret : avec de vrais retours à la ligne."""
    errors, infos = [], []
    if not name:
        errors.append("COINBASE_API_KEY_NAME est vide")
    if not secret:
        errors.append("COINBASE_API_PRIVATE_KEY est vide")
    if errors:
        return errors, infos

    if name.startswith("-----BEGIN"):
        errors.append("COINBASE_API_KEY_NAME contient la clé privée : il faut le nom (organizations/.../apiKeys/...)")
    if secret.startswith("-----BEGIN EC PRIVATE KEY-----"):
        infos.append("clé ECDSA (format PEM)")
        if not secret.rstrip().endswith("-----END EC PRIVATE KEY-----"):
            errors.append("clé privée tronquée : la ligne -----END EC PRIVATE KEY----- manque")
        if "\n" not in secret.strip():
            errors.append("clé privée sur une seule ligne sans \\n : dans .env, remplacer les retours à la ligne par \\n")
        if not ECDSA_NAME.match(name):
            errors.append("nom de clé ECDSA attendu au format organizations/<org>/apiKeys/<id>")
    elif secret.startswith("-----BEGIN"):
        errors.append("clé privée PEM d'un type non reconnu : créer une clé ECDSA (ou Ed25519)")
    elif len(secret) == 88 or secret.endswith("="):
        infos.append("clé Ed25519 (base64)")
        if not UUID.match(name):
            infos.append("nom de clé inhabituel pour une clé Ed25519 (un identifiant de type UUID est attendu)")
    else:
        errors.append("clé privée non reconnue : ni PEM ECDSA, ni Ed25519 base64 (88 caractères)")
    return errors, infos


def assess_permissions(permissions: dict, role: str) -> tuple[list[str], list[str]]:
    """
    (problèmes bloquants, avertissements) selon l'usage de la clé :
    - local : lecture seule conseillée, le backend local ne doit jamais pouvoir passer de vrais ordres ;
    - server : lecture (solde) + trading (bots réels).
    Le droit de transfert (retraits) n'est jamais nécessaire : une clé volée pourrait vider le compte.
    """
    problems, warnings = [], []
    if permissions.get("can_transfer"):
        problems.append("droit Transfer activé : inutile aux bots et dangereux (retraits) ; supprimer la clé et en "
                        "recréer une sans ce droit")
    if not permissions.get("can_view"):
        problems.append("droit View absent : ni le solde, ni le portefeuille, ni la taille des achats réels")
    if role == "server" and not permissions.get("can_trade"):
        problems.append("droit Trade absent : les bots réels du serveur ne pourront pas passer d'ordre")
    if role == "local" and permissions.get("can_trade"):
        warnings.append("droit Trade activé sur la clé locale : un bot réel lancé en local passerait de vrais ordres ; "
                        "préférer une clé locale en lecture seule (View)")
    return problems, warnings


def explain_error(error: Exception) -> str:
    """Piste de correction pour les erreurs d'authentification Coinbase les plus courantes."""
    message = str(error)
    if "Missing required scopes" in message:
        return ("signature acceptée, mais la clé n'a pas le droit demandé : dans le portail CDP, vérifier que la "
                "permission View est cochée pour l'API Advanced Trade (portefeuille Default)")
    if "401" in message or "Unauthorized" in message:
        return "clé refusée : identifiant ou clé privée erronés, clé supprimée, ou IP absente de la liste autorisée"
    return "voir le message de Coinbase ci-dessus"


def check_portfolio(portfolio: dict | None, expected: str | None) -> str | None:
    """Problème si la clé ne cible pas le portefeuille attendu (comparaison du nom, sans tenir compte de la casse)."""
    if not expected:
        return None
    name = (portfolio or {}).get("name")
    if not name or name.strip().lower() != expected.strip().lower():
        return (f"la clé cible le portefeuille « {name or '?'} », pas « {expected} » : recréer la clé en choisissant "
                f"ce portefeuille")
    return None


async def run(role: str, symbol: str, expected_portfolio: str | None = None) -> int:
    name = os.getenv("COINBASE_API_KEY_NAME", "").strip()
    secret = os.getenv("COINBASE_API_PRIVATE_KEY", "").strip().replace("\\n", "\n")

    print(f"Clé Coinbase ({role})")
    errors, infos = check_key_format(name, secret)
    for info in infos:
        print(f"  · {info}")
    if errors:
        for error in errors:
            print(f"  ✗ {error}")
        return 1
    print(f"  · nom : {name[:24]}…  (clé privée non affichée)")

    # sandbox=True : quoi qu'il arrive, aucun ordre ne peut partir d'ici
    exchange = CoinbaseAdapter(api_key=name, secret=secret, sandbox=True)
    failed = False
    try:
        print("\nDroits de la clé")
        try:
            permissions = await exchange.client.v3PrivateGetBrokerageKeyPermissions()
        except Exception as e:
            # On continue : le solde et le prix disent quand même ce que la clé sait faire
            print(f"  ✗ lecture des droits refusée : {e}")
            print(f"    {explain_error(e)}")
            failed = True
        else:
            for right in ("can_view", "can_trade", "can_transfer"):
                print(f"  · {right} : {'oui' if permissions.get(right) else 'non'}")
            try:
                portfolio = await exchange.get_portfolio()
            except Exception as e:
                portfolio = {"uuid": permissions.get("portfolio_uuid"), "name": None}
                print(f"  ! nom du portefeuille illisible : {e}")
            print(f"  · portefeuille : {portfolio.get('name') or '?'} ({portfolio.get('uuid')})")
            problems, warnings = assess_permissions(permissions, role)
            portfolio_problem = check_portfolio(portfolio, expected_portfolio)
            if portfolio_problem:
                problems.append(portfolio_problem)
            for warning in warnings:
                print(f"  ! {warning}")
            for problem in problems:
                print(f"  ✗ {problem}")
            failed = bool(problems)

        print("\nSolde du portefeuille")
        try:
            wallet = await read_wallet(exchange)
            print(f"  · total : {wallet['total_value']:.2f} {wallet['quote']}")
            for asset in wallet["assets"]:
                if asset["value"] is None or asset["value"] >= 0.01:
                    value = f"{asset['value']:.2f} {wallet['quote']}" if asset["value"] is not None else "sans prix"
                    print(f"    {asset['currency']:>6} {asset['total']:.8g}  ({value})")
        except Exception as e:
            print(f"  ✗ solde illisible : {e}")
            print(f"    {explain_error(e)}")
            failed = True

        print(f"\nPrix {symbol}")
        try:
            print(f"  · {await exchange.get_price(symbol)}")
        except Exception as e:
            print(f"  ✗ prix indisponible : {e}")
            failed = True
    finally:
        await exchange.close()

    print("\n" + ("✗ À corriger avant d'utiliser cette clé." if failed else "✓ Clé utilisable."))
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--role", choices=["local", "server"], default="local",
                        help="local : lecture seule attendue ; server : lecture + trading attendus")
    parser.add_argument("--env", default=str(BACKEND_DIR / ".env"), help="fichier .env à lire (défaut : backend/.env)")
    parser.add_argument("--symbol", default="BTC/EUR")
    parser.add_argument("--portfolio", help="nom du portefeuille Coinbase que la clé doit cibler, ex. botox-wallet")
    args = parser.parse_args()
    load_dotenv(args.env, override=True)
    sys.exit(asyncio.run(run(args.role, args.symbol, args.portfolio)))


if __name__ == "__main__":
    main()
