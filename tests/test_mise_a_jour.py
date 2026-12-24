"""Vérifie que l'analyse fonctionne encore après une mise à jour des cours."""

import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import brvm_bot_ultimate as bot
import db
import recup

TITRES = ["SNTS.sn", "SGBC.ci", "ONTBF.bf"]


@pytest.fixture
def projet(tmp_path, monkeypatch):
    donnees = tmp_path / "brvm_data"
    donnees.mkdir()
    for titre in TITRES:
        shutil.copy(RACINE / "brvm_data" / f"{titre}.csv", donnees)

    base = tmp_path / "brvm_data.db"
    monkeypatch.setattr(recup, "DATA_DIR", str(donnees))
    monkeypatch.setattr(recup, "TICKERS_BRVM", TITRES)
    monkeypatch.setattr(recup.time, "sleep", lambda _: None)
    monkeypatch.setattr(recup.requests, "get", lambda *a, **k: type("R", (), {"status_code": 200})())
    monkeypatch.setattr(db, "DB_PATH", base)
    monkeypatch.setattr(bot, "DB_PATH", base)
    monkeypatch.setattr(bot, "DATA_DIR", donnees)
    return donnees


def nouveaux_cours(ticker, debut, fin):
    return pd.DataFrame({
        "d": pd.to_datetime(["2030-01-02"]),
        "o": [100.0], "h": [110.0], "l": [95.0], "c": [105.0], "v": [10],
    })


def test_historique_conserve_apres_mise_a_jour(projet, monkeypatch):
    avant = len(bot.load_brvm_data())
    monkeypatch.setattr(recup, "fetch_ticker_range", nouveaux_cours)

    assert recup.main()["updated"] == len(TITRES)

    apres = bot.load_brvm_data()
    assert len(apres) == avant + len(TITRES)
    assert len(bot.AnalyseurBRVM().analyser(apres)) == len(TITRES)


def test_titre_en_erreur_reste_analyse(projet, monkeypatch):
    def un_echec(ticker, debut, fin):
        return None if ticker == "SGBC.ci" else nouveaux_cours(ticker, debut, fin)

    monkeypatch.setattr(recup, "fetch_ticker_range", un_echec)
    assert recup.main()["error"] == 1
    assert "SGBC" in set(bot.AnalyseurBRVM().analyser(bot.load_brvm_data())["Valeur"])


def test_division_d_actions_retelecharge_l_historique(projet, monkeypatch):
    origine = pd.read_csv(projet / "SNTS.sn.csv", parse_dates=["d"])
    ajuste = origine.copy()
    ajuste[["o", "h", "l", "c"]] = ajuste[["o", "h", "l", "c"]] / 10

    def cours_ajustes(ticker, debut, fin):
        if ticker != "SNTS.sn":
            return pd.DataFrame()
        return ajuste[ajuste["d"] >= debut].reset_index(drop=True)

    monkeypatch.setattr(recup, "fetch_ticker_range", cours_ajustes)
    recup.main()

    df = bot.load_brvm_data()
    snts = df[df["Valeur"] == "SNTS"]
    assert len(snts) == len(origine)
    assert snts["Close"].max() == pytest.approx(origine["c"].max() / 10)


def test_site_injoignable(projet, monkeypatch):
    def hors_ligne(*args, **kwargs):
        raise recup.requests.exceptions.ConnectionError("hors ligne")

    monkeypatch.setattr(recup.requests, "get", hors_ligne)
    assert recup.main() is None


def test_cours_immobile_donne_un_rsi_neutre():
    jours = pd.date_range("2024-01-01", periods=80)
    df = pd.DataFrame({
        "Date": jours, "Valeur": "FIXE", "Open": 100.0, "High": 100.0,
        "Low": 100.0, "Close": 100.0, "Volume": 0,
    })
    assert bot.AnalyseurBRVM().analyser(df).iloc[0]["RSI"] == 50
