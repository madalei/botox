"""
Compatibilité des bots enregistrés avec le code actuel : après un déploiement (git pull + docker compose up --build),
restore_bots() recharge chaque bot en cours depuis ses params et son state en base (build_bot_from_orm).

SAVED_BOTS fige ce que les versions déployées ont écrit en base. Si un changement de stratégie (champ renommé ou
supprimé, champ obligatoire sans valeur par défaut, classe renommée, extra="forbid"...) empêche de recharger ces
bots, ces tests échouent AVANT le déploiement, au lieu d'un « Bot ... not restored » dans les logs du serveur et
d'une position qui n'est plus surveillée.

Règles :
- nouvelle stratégie : ajouter ici un bot enregistré par elle (le test du registre l'exige) ;
- ne jamais modifier un enregistrement existant pour faire passer un test : c'est ce qui est en base sur le serveur.
  Si un changement est voulu, prévoir la conversion de l'ancien format dans load_state() / la stratégie.
"""
from types import SimpleNamespace

import pytest

from app.bots.base import BaseBot
from app.bots.bot_factory import STRATEGY_REGISTRY, build_bot_from_orm
from app.repositories.bot_repository import BotRepository

# Clés de params propres au bot (BaseBot), pas à la stratégie
BOT_KEYS = {"check_interval", "paper_trading", "capital"}

SAVED_BOTS = {
    "MovingAverageCrossoverStrategy": {
        # Version 2026-12 (paper trading par bot) : position ouverte avec stop suiveur
        "2026-12": (
            {"name": "MovingAverageCrossoverStrategy", "designation": "1d 50/200", "symbol": "BTC/EUR",
             "timeframe": "1d", "short_window": 50, "long_window": 200, "risk_per_trade": 0.01, "stop_loss_pct": 0.2,
             "take_profit_pct": 0.04, "trend_window": 0, "trailing_stop_pct": 0.0, "buy_while_trend": False,
             "exit_on_crossover": True, "check_interval": 900, "paper_trading": False, "capital": 1000.0},
            {"is_position_open": True, "entry_price": 61250.5, "position_size": 0.000163, "stop_loss": 49000.4,
             "take_profit": 63700.52, "highest_price": 62010.0, "entry_candle_time": "2026-11-20T00:00:00",
             "last_signal": "BUY", "last_candle_time": 1764547200000, "exit_candle_time": None},
        ),
        # Bot créé avant le paper trading par bot et la gestion de la bougie en cours : ni paper_trading ni capital,
        # état réduit à la position
        "before paper trading": (
            {"name": "MovingAverageCrossoverStrategy", "designation": "Default", "symbol": "BTC/EUR",
             "timeframe": "1h", "short_window": 20, "long_window": 50, "risk_per_trade": 0.02, "stop_loss_pct": 0.02,
             "take_profit_pct": 0.04, "check_interval": 900},
            {"is_position_open": True, "entry_price": 60000.0, "position_size": 0.001, "stop_loss": 58800.0,
             "take_profit": 62400.0, "highest_price": 60500.0, "entry_candle_time": "2026-10-01T00:00:00"},
        ),
    },
    "TrendVolatilityStrategy": {
        "2026-12": (
            {"name": "TrendVolatilityStrategy", "designation": "Donchian 55/20 · vol 40 %", "symbol": "ETH/EUR",
             "timeframe": "1d", "signal": "donchian", "entry_window": 55, "exit_window": 20, "target_vol": 0.4,
             "vol_window": 30, "risk_per_trade": 0.01, "check_interval": 900, "paper_trading": True, "capital": 1000.0},
            {"is_position_open": True, "entry_price": 2245.1, "position_size": 0.0044, "last_signal": 1,
             "last_candle_time": 1764547200000},
        ),
    },
}

CASES = [
    pytest.param(strategy, params, state, id=f"{strategy}-{version}")
    for strategy, versions in SAVED_BOTS.items()
    for version, (params, state) in versions.items()
]


def test_every_registered_strategy_has_a_saved_bot():
    # Une stratégie ajoutée au registre doit avoir son enregistrement figé ici
    assert set(STRATEGY_REGISTRY) == set(SAVED_BOTS)


@pytest.mark.parametrize("strategy, params, state", CASES)
def test_saved_bot_is_restored_with_its_parameters_and_position(strategy, params, state):
    db_bot = SimpleNamespace(id="saved-bot", strategy=strategy, params=dict(params), state=dict(state), status="R")

    bot = build_bot_from_orm(db_bot)

    # Paramètres de la stratégie : aucun perdu ni changé
    dumped = bot.strategy.model_dump()
    for key, value in params.items():
        if key not in BOT_KEYS:
            assert dumped.get(key) == value, f"param {key} not restored"
    # Paramètres du bot (anciens bots : réel, capital 1000 par défaut)
    assert bot.check_interval == params.get("check_interval", 900)
    assert bot.paper_trading == params.get("paper_trading", False)
    assert bot.capital == params.get("capital", 1000.0)
    # Position : sans elle, les cryptos achetées avant le redémarrage ne seraient jamais revendues
    restored = bot.strategy.get_state()
    for key, value in state.items():
        assert restored.get(key) == value, f"state {key} not restored"


@pytest.mark.parametrize("strategy, params, state", [case for case in CASES if "2026-12" in case.id])
def test_bot_saved_by_the_current_code_survives_a_restart(test_db, strategy, params, state):
    # Aller-retour complet par la base, comme un redémarrage : create_bot() puis get_bots_to_restore()
    original = build_bot_from_orm(SimpleNamespace(id="roundtrip-bot", strategy=strategy, params=dict(params),
                                                  state=dict(state), status="R"))
    repository = BotRepository(test_db)
    repository.create_bot(BaseBot(bot_id="roundtrip-bot", strategy=original.strategy,
                                  capital=original.capital, check_interval=original.check_interval,
                                  paper_trading=original.paper_trading))

    [db_bot] = [b for b in repository.get_bots_to_restore() if b.id == "roundtrip-bot"]
    restored = build_bot_from_orm(db_bot)

    assert restored.strategy.model_dump() == original.strategy.model_dump()
    assert restored.strategy.get_state() == original.strategy.get_state()
    assert (restored.paper_trading, restored.capital, restored.check_interval) == (
        original.paper_trading, original.capital, original.check_interval)
