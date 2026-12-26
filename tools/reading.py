"""Methodological references for each standalone paper. Code links are separate."""

RATES = r"D. Brigo and F. Mercurio (2006). \emph{Interest Rate Models---Theory and Practice}, 2nd ed. Springer."
BLACK = r"F. Black (1976). The pricing of commodity contracts. \emph{Journal of Financial Economics}, 3, 167--179."
HULL_WHITE = r"J. Hull and A. White (1990). Pricing interest-rate-derivative securities. \emph{The Review of Financial Studies}, 3(4), 573--592."
CREDIT = r"D. O'Kane (2008). \emph{Modelling Single-name and Multi-name Credit Derivatives}. Wiley."
SIMULATION = r"P. Glasserman (2004). \emph{Monte Carlo Methods in Financial Engineering}. Springer."
XVA = r"J. Gregory (2020). \emph{The xVA Challenge}, 4th ed. Wiley."
GENERAL = r"J. C. Hull (2022). \emph{Options, Futures, and Other Derivatives}, 11th ed. Pearson."
BONDS = r"B. Tuckman and A. Serrat (2011). \emph{Fixed Income Securities}, 3rd ed. Wiley."
VOLATILITY = r"J. Gatheral (2006). \emph{The Volatility Surface}. Wiley."
SOURCES = {
    RATES: "01 02 03 04 16 17 25 30",
    BLACK: "06 07 22",
    HULL_WHITE: "10 26 32 33 34",
    CREDIT: "13 28",
    SIMULATION: "14 24 31",
    XVA: "15 35 36",
    GENERAL: "05 18 19 21 23",
    BONDS: "09 11 12 38",
    VOLATILITY: "29 37",
    r"F. Jamshidian (1989). An exact bond option formula. \emph{The Journal of Finance}, 44(1), 205--209.": "08",
    r"M. B. Garman and S. W. Kohlhagen (1983). Foreign currency option values. \emph{Journal of International Money and Finance}, 2(3), 231--237.": "20",
    r"M. Giles and P. Glasserman (2006). Smoking adjoints. \emph{Risk}, 19(1), 88--92.": "27",
}
READING = {key: source for source, keys in SOURCES.items() for key in keys.split()}
