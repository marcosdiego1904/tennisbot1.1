"""Genera data/aliases.csv: código Kalshi (por liga) → nombre canónico = nombre esperado en The Odds API.

Los nombres de The Odds API son una estimación hasta el spike (SPIKE.md §7). Si uno no coincide, el emparejado
cae a 'fuzzy' → REVISAR (nunca APOSTAR) y se corrige con /alias. Reejecutar: python scripts/build_aliases.py
"""
import csv
from pathlib import Path

TEAMS = {
    "epl": {
        "ARS": "Arsenal", "AVL": "Aston Villa", "BOU": "Bournemouth", "BRE": "Brentford",
        "BRI": "Brighton and Hove Albion", "CFC": "Chelsea", "COV": "Coventry City", "CRY": "Crystal Palace",
        "EVE": "Everton", "FUL": "Fulham", "HUL": "Hull City", "IPS": "Ipswich Town", "LEE": "Leeds United",
        "LFC": "Liverpool", "MCI": "Manchester City", "MUN": "Manchester United", "NEW": "Newcastle United",
        "NFO": "Nottingham Forest", "SUN": "Sunderland", "TOT": "Tottenham Hotspur",
    },
    "laliga": {
        "ALA": "Alavés", "ATH": "Athletic Bilbao", "ATM": "Atlético Madrid", "BAR": "Barcelona",
        "DEP": "Deportivo La Coruña", "ELC": "Elche CF", "ESP": "Espanyol", "GET": "Getafe", "LEV": "Levante",
        "MCF": "Málaga", "OSA": "CA Osasuna", "RBB": "Real Betis", "RCC": "Celta Vigo", "RMA": "Real Madrid",
        "RSO": "Real Sociedad", "RVC": "Rayo Vallecano", "SAN": "Racing Santander", "SEV": "Sevilla",
        "VCF": "Valencia", "VIL": "Villarreal",
    },
    "seriea": {
        "ACM": "AC Milan", "ATA": "Atalanta BC", "BFC": "Bologna", "CAG": "Cagliari", "COM": "Como",
        "FIO": "Fiorentina", "FRO": "Frosinone", "GEN": "Genoa", "INT": "Inter Milan", "JUV": "Juventus",
        "LAZ": "Lazio", "LEC": "Lecce", "MON": "Monza", "NAP": "Napoli", "PAR": "Parma", "ROM": "AS Roma",
        "SAS": "Sassuolo", "TOR": "Torino", "UDI": "Udinese", "VEN": "Venezia",
    },
    "bundesliga": {
        "BMG": "Borussia Monchengladbach", "BMU": "Bayern Munich", "BVB": "Borussia Dortmund",
        "FCA": "FC Augsburg", "HSV": "Hamburger SV", "KOE": "1. FC Köln", "LEV": "Bayer Leverkusen",
        "M05": "FSV Mainz 05", "PAD": "SC Paderborn", "RBL": "RB Leipzig", "SCF": "SC Freiburg",
        "SCH": "FC Schalke 04", "SGE": "Eintracht Frankfurt", "SVE": "SV Elversberg", "SVW": "Werder Bremen",
        "TSG": "TSG Hoffenheim", "UNI": "Union Berlin", "VFB": "VfB Stuttgart",
    },
    "ligue1": {
        "ANG": "Angers", "ASM": "AS Monaco", "AUX": "Auxerre", "EST": "Troyes", "FCL": "Lorient",
        "HAC": "Le Havre", "LIL": "Lille", "MAN": "Le Mans", "NIC": "Nice", "OL": "Lyon", "OLM": "Marseille",
        "PAR": "Paris FC", "PSG": "Paris Saint Germain", "RCL": "RC Lens", "RCS": "Strasbourg", "REN": "Rennes",
        "STB": "Brest", "TFC": "Toulouse",
    },
    "ucl": {
        "AEK": "AEK Athens", "ARS": "Arsenal", "ASK": "LASK", "ATM": "Atlético Madrid", "AVL": "Aston Villa",
        "BAR": "Barcelona", "BMU": "Bayern Munich", "BOG": "Bodø/Glimt", "BRU": "Club Brugge",
        "BVB": "Borussia Dortmund", "COM": "Como", "FCP": "FC Porto", "FEN": "Fenerbahçe", "FEY": "Feyenoord",
        "GAL": "Galatasaray", "INT": "Inter Milan", "LFC": "Liverpool", "LIL": "Lille", "MCI": "Manchester City",
        "MUN": "Manchester United", "NAP": "Napoli", "PSG": "Paris Saint Germain", "PSV": "PSV Eindhoven",
        "RBB": "Real Betis", "RBL": "RB Leipzig", "RCL": "RC Lens", "RMA": "Real Madrid", "ROM": "AS Roma",
        "SBH": "Sabah FK", "SHA": "Shakhtar Donetsk", "SLA": "Slavia Prague", "SLO": "Slovan Bratislava",
        "SPO": "Sporting Lisbon", "VFB": "VfB Stuttgart", "VIK": "Viking FK", "VIL": "Villarreal",
    },
}

# Nombres alternativos conocidos en The Odds API (se añaden como alias del lado oddsapi).
ODDS_ALT = {
    "Brighton and Hove Albion": ["Brighton"], "Tottenham Hotspur": ["Tottenham"], "Newcastle United": ["Newcastle"],
    "Atlético Madrid": ["Atletico Madrid"], "Alavés": ["Alaves", "Deportivo Alavés"], "CA Osasuna": ["Osasuna"],
    "Elche CF": ["Elche"], "Málaga": ["Malaga", "Málaga CF"], "Deportivo La Coruña": ["Deportivo La Coruna"],
    "Racing Santander": ["Racing de Santander"], "Atalanta BC": ["Atalanta"], "AS Roma": ["Roma"],
    "Inter Milan": ["Inter", "Internazionale"], "Borussia Monchengladbach": ["Borussia Mönchengladbach"],
    "1. FC Köln": ["FC Koln", "FC Cologne"], "FSV Mainz 05": ["Mainz 05", "Mainz"], "SC Paderborn": ["SC Paderborn 07"],
    "FC Schalke 04": ["Schalke 04"], "Werder Bremen": ["SV Werder Bremen"], "TSG Hoffenheim": ["Hoffenheim"],
    "Union Berlin": ["1. FC Union Berlin"], "Paris Saint Germain": ["Paris Saint-Germain", "PSG"],
    "RC Lens": ["Lens"], "Strasbourg": ["RC Strasbourg"], "Rennes": ["Stade Rennais"], "Brest": ["Stade Brestois 29"],
    "Bodø/Glimt": ["Bodo/Glimt", "FK Bodø/Glimt"], "Fenerbahçe": ["Fenerbahce"], "Sporting Lisbon": ["Sporting CP"],
    "Shakhtar Donetsk": ["Shakhtar"], "PSV Eindhoven": ["PSV"], "Viking FK": ["Viking"], "Sabah FK": ["Sabah"],
    "Le Mans": ["Le Mans FC"], "Troyes": ["ESTAC Troyes"], "Monza": ["AC Monza"],
}


def rows():
    for league, teams in TEAMS.items():
        for code, canonical in teams.items():
            yield canonical, league, "kalshi", "code", code
            yield canonical, league, "oddsapi", "name", canonical
            for alt in ODDS_ALT.get(canonical, []):
                yield canonical, league, "oddsapi", "name", alt


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "data" / "aliases.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["canonical_name", "league", "source", "alias_kind", "alias"])
        for r in rows():
            w.writerow(r)
    print(f"escrito {out}")
