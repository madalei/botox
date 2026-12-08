"""scripts/check_coinbase_key.py : format de la clé, droits attendus, et aucun ordre possible."""
import importlib.util
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

spec = importlib.util.spec_from_file_location(
    "check_coinbase_key", Path(__file__).resolve().parents[1] / "scripts" / "check_coinbase_key.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

NAME = "organizations/0f1e-org/apiKeys/9a8b-key"
PEM = "-----BEGIN EC PRIVATE KEY-----\nMHcCAQEEI...\n-----END EC PRIVATE KEY-----\n"
ED25519 = "A" * 86 + "=="


def test_valid_ecdsa_key():
    errors, infos = check.check_key_format(NAME, PEM)
    assert errors == [] and "ECDSA" in infos[0]


def test_valid_ed25519_key():
    errors, infos = check.check_key_format("3c0f6a52-1b2c-4d5e-8f90-a1b2c3d4e5f6", ED25519)
    assert errors == [] and infos == ["clé Ed25519 (base64)"]


@pytest.mark.parametrize("name, secret, expected", [
    ("", PEM, "COINBASE_API_KEY_NAME est vide"),
    (NAME, "", "COINBASE_API_PRIVATE_KEY est vide"),
    (PEM, PEM, "contient la clé privée"),
    (NAME, PEM.replace("\n", " "), "une seule ligne"),
    (NAME, "-----BEGIN EC PRIVATE KEY-----\nMHcCAQEEI...\n", "tronquée"),
    ("my-key", PEM, "organizations/<org>/apiKeys/<id>"),
    (NAME, "not-a-key", "non reconnue"),
])
def test_key_format_errors(name, secret, expected):
    errors, _ = check.check_key_format(name, secret)
    assert any(expected in error for error in errors), errors


def test_transfer_right_is_always_a_problem():
    problems, _ = check.assess_permissions({"can_view": True, "can_trade": True, "can_transfer": True}, "server")
    assert any("Transfer" in p for p in problems)


def test_server_key_needs_view_and_trade():
    assert check.assess_permissions({"can_view": True, "can_trade": True}, "server") == ([], [])
    problems, _ = check.assess_permissions({"can_view": True, "can_trade": False}, "server")
    assert any("Trade absent" in p for p in problems)


def test_local_key_should_be_read_only():
    assert check.assess_permissions({"can_view": True, "can_trade": False}, "local") == ([], [])
    problems, warnings = check.assess_permissions({"can_view": True, "can_trade": True}, "local")
    assert problems == [] and "lecture seule" in warnings[0]
    problems, _ = check.assess_permissions({"can_view": False}, "local")
    assert any("View absent" in p for p in problems)


@pytest.mark.asyncio
async def test_run_reads_only_and_never_places_orders(monkeypatch, capsys):
    monkeypatch.setenv("COINBASE_API_KEY_NAME", NAME)
    monkeypatch.setenv("COINBASE_API_PRIVATE_KEY", PEM.replace("\n", "\\n"))  # comme dans .env
    created = {}

    def fake_adapter(api_key, secret, sandbox):
        assert sandbox is True and secret == PEM
        adapter = MagicMock()
        adapter.client.v3PrivateGetBrokerageKeyPermissions = AsyncMock(
            return_value={"can_view": True, "can_trade": False, "can_transfer": False, "portfolio_type": "DEFAULT"})
        adapter.get_balances = AsyncMock(return_value={"EUR": {"total": 100.0, "free": 100.0}})
        adapter.get_portfolio = AsyncMock(return_value={"uuid": "e517", "name": "botox-wallet", "type": "CONSUMER"})
        adapter.get_price = AsyncMock(return_value=60000.0)
        adapter.close = AsyncMock()
        created["adapter"] = adapter
        return adapter

    monkeypatch.setattr(check, "CoinbaseAdapter", fake_adapter)

    assert await check.run("local", "BTC/EUR") == 0

    adapter = created["adapter"]
    adapter.place_market_buy.assert_not_called()
    adapter.place_market_sell.assert_not_called()
    adapter.close.assert_awaited_once()
    out = capsys.readouterr().out
    assert "100.00 EUR" in out and "Clé utilisable" in out and "MHcCAQEEI" not in out
    assert "botox-wallet" in out


def test_key_must_target_the_expected_portfolio():
    assert check.check_portfolio({"name": "botox-wallet"}, None) is None
    assert check.check_portfolio({"name": "Botox-Wallet"}, "botox-wallet") is None
    assert "Primary" in check.check_portfolio({"name": "Primary"}, "botox-wallet")
    assert "?" in check.check_portfolio(None, "botox-wallet")


@pytest.mark.asyncio
async def test_run_goes_on_when_the_permissions_cannot_be_read(monkeypatch, capsys):
    # Clé reconnue mais sans le droit de lire ses permissions : le solde et le prix sont quand même testés
    monkeypatch.setenv("COINBASE_API_KEY_NAME", "3c0f6a52-1b2c-4d5e-8f90-a1b2c3d4e5f6")
    monkeypatch.setenv("COINBASE_API_PRIVATE_KEY", ED25519)
    adapter = MagicMock()
    adapter.client.v3PrivateGetBrokerageKeyPermissions = AsyncMock(
        side_effect=Exception('coinbase {"error":"unknown","message":"Missing required scopes"}'))
    adapter.get_balances = AsyncMock(side_effect=Exception('coinbase {"message":"Missing required scopes"}'))
    adapter.get_price = AsyncMock(return_value=60000.0)
    adapter.close = AsyncMock()
    monkeypatch.setattr(check, "CoinbaseAdapter", lambda **kwargs: adapter)

    assert await check.run("local", "BTC/EUR") == 1

    adapter.get_balances.assert_awaited_once()
    adapter.get_price.assert_awaited_once_with("BTC/EUR")
    adapter.close.assert_awaited_once()
    out = capsys.readouterr().out
    assert "signature acceptée" in out and "View" in out and "60000" in out


def test_error_hints():
    assert "IP" in check.explain_error(Exception("401 Unauthorized"))
    assert "View" in check.explain_error(Exception("Missing required scopes"))
