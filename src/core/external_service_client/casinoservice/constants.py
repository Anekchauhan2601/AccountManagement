from enum import StrEnum


class CasinoServiceURLs(StrEnum):
    CASINO_SETTLED_MARKETS = "/settled/games"
    CASINO_SETTLED_TOTAL_PNL = "/settled/games/total-pnl"
