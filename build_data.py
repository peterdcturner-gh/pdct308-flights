#!/usr/bin/env python3
"""Builds the reference data the Flights app needs (run once, here in the workspace).
- data/airports.json : IATA -> [name, city, country, tz]
- data/airlines.json : IATA airline code -> name (matrix names win over OpenFlights)
- data/staff.json    : IATA airline code -> staff travel status, Business details
- data/metros.json   : city codes (LON, NYC...) -> airports
- data/via.json      : known same-flight-number one-stop services
Sources: mwgg/Airports (time zones), OpenFlights airlines.dat, Peter's staff travel
matrix (July 26) and 'Business Class Standby on Other Airlines' list.
"""
import csv, json, os, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
OUT = os.path.join(HERE, "data")
os.makedirs(OUT, exist_ok=True); os.makedirs(SRC, exist_ok=True)
for fn, url in [("airports.json", "https://raw.githubusercontent.com/mwgg/Airports/master/airports.json"),
                ("airlines.dat", "https://raw.githubusercontent.com/jpatokal/openflights/master/data/airlines.dat")]:
    if not os.path.exists(os.path.join(SRC, fn)):
        print("downloading", fn); urllib.request.urlretrieve(url, os.path.join(SRC, fn))

# ---------- airports ----------
ap = json.load(open(f"{SRC}/airports.json"))
airports = {}
for v in ap.values():
    i = (v.get("iata") or "").strip().upper()
    tz = v.get("tz") or ""
    if len(i) == 3 and i.isalpha() and tz:
        airports[i] = [v.get("name", ""), v.get("city", ""), v.get("country", ""), tz]
json.dump(airports, open(f"{OUT}/airports.json", "w"), separators=(",", ":"))

# ---------- staff travel matrix (eligible airlines), name -> IATA code ----------
# Transcribed from the July 26 matrix. Peter: assume eligible on every airline listed.
MATRIX = {
 "A3":"Aegean Airlines","EI":"Aer Lingus","AM":"Aeromexico","AR":"Aerolineas Argentinas","3S":"Air Antilles",
 "G9":"Air Arabia","3O":"Air Arabia Maroc","E5":"Air Arabia Egypt","3L":"Air Arabia Abu Dhabi","KC":"Air Astana",
 "UU":"Air Austral","BT":"airBaltic","SB":"Aircalin","AC":"Air Canada","TX":"Air Caraibes","HF":"Air Cote d'Ivoire",
 "YN":"Air Creebec","EN":"Air Dolomiti","UX":"Air Europa","AF":"Air France","GL":"Air Greenland","3H":"Air Inuit",
 "AI":"Air India","IX":"Air India Express","KM":"KM Malta Airlines","MK":"Air Mauritius","NM":"Air Moana",
 "NZ":"Air New Zealand","PX":"Air Niugini","YW":"Air Nostrum","GZ":"Air Rarotonga","JU":"Air Serbia",
 "HM":"Air Seychelles","TN":"Air Tahiti Nui","8T":"Air Tindi","TS":"Air Transat","AS":"Alaska Airlines",
 "AZ":"ITA Airways","G4":"Allegiant Air","NH":"All Nippon Airways","6I":"Alsie Express","HP":"Amapola Flyg (PopulAir)",
 "AA":"American Airlines","DM":"Arajet","IZ":"Arkia","OZ":"Asiana Airlines","5O":"ASL Airlines France","GR":"Aurigny",
 "OS":"Austrian Airlines","XP":"Avelo Airlines","AV":"Avianca","AD":"Azul","UP":"Bahamasair","PG":"Bangkok Airways",
 "NT":"Binter Canarias","SN":"Brussels Airlines","MX":"Breeze Airways","MO":"Calm Air","5T":"Canadian North",
 "PM":"Canaryfly","9K":"Cape Air","VR":"Cabo Verde Airlines","BW":"Caribbean Airlines","CX":"Cathay Pacific",
 "KX":"Cayman Airways","9M":"Central Mountain Air","GM":"Chair Airlines","CI":"China Airlines","MU":"China Eastern",
 "DE":"Condor","SS":"Corsair","OU":"Croatia Airlines","DX":"DAT","DL":"Delta Air Lines","8J":"Ecojet",
 "MS":"EgyptAir","LY":"El Al","EA":"Emerald Airlines","ET":"Ethiopian Airlines","EY":"Etihad Airways",
 "YU":"EuroAtlantic Airways","4Y":"Discover Airlines","EW":"Eurowings","BR":"EVA Air","FJ":"Fiji Airways",
 "AY":"Finnair","F8":"Flair Airlines","FZ":"flydubai","XY":"flynas","BF":"French bee","F9":"Frontier Airlines",
 "GA":"Garuda Indonesia","G3":"GOL","GF":"Gulf Air","H3":"Harbour Air","HA":"Hawaiian Airlines",
 "HX":"Hong Kong Airlines","UO":"HK Express","MR":"Hunnu Air","IB":"Iberia","FI":"Icelandair","6E":"IndiGo",
 "6H":"Israir","JL":"Japan Airlines","J9":"Jazeera Airways","B6":"JetBlue","JQ":"Jetstar","3K":"Jetstar Asia",
 "GK":"Jetstar Japan","XE":"JSX","KQ":"Kenya Airways","M5":"Kenmore Air","KL":"KLM","KE":"Korean Air",
 "KU":"Kuwait Airways","B0":"La Compagnie","LR":"Avianca Costa Rica (LACSA)","LA":"LATAM Airlines",
 "JJ":"LATAM Airlines Brasil","LP":"LATAM Airlines Peru","XL":"LATAM Airlines Ecuador","4C":"LATAM Airlines Colombia",
 "PZ":"LATAM Airlines Paraguay","KK":"LEAV Aviation","FC":"Link Airways","LM":"Loganair","LO":"LOT Polish Airlines",
 "LH":"Lufthansa","LG":"Luxair","MH":"Malaysia Airlines","AE":"Mandarin Airlines","DI":"Marabu","ME":"Middle East Airlines",
 "N0":"Norse Atlantic Airways","DY":"Norwegian","D8":"Norwegian Air Sweden","OA":"Olympic Air","WY":"Oman Air",
 "8P":"Pacific Coastal Airlines","PK":"Pakistan International","P6":"Pascan Aviation","PC":"Pegasus Airlines",
 "JV":"Perimeter Aviation","PR":"Philippine Airlines","PD":"Porter Airlines","PW":"Precision Air","QF":"Qantas",
 "QR":"Qatar Airways","ND":"Nordica","AT":"Royal Air Maroc","BI":"Royal Brunei Airlines","RJ":"Royal Jordanian",
 "WB":"RwandAir","SV":"Saudia","OV":"SalamAir","S4":"Azores Airlines (SATA)","SK":"SAS Scandinavian","YR":"Scenic Airlines",
 "H2":"Sky Airline","QS":"Smartwings","SA":"South African Airways","9X":"Southern Airways Express","WN":"Southwest Airlines",
 "UL":"SriLankan Airlines","JX":"Starlux Airlines","SY":"Sun Country Airlines","XQ":"SunExpress","S6":"Sunrise Airways",
 "LX":"Swiss","TP":"TAP Air Portugal","RO":"TAROM","IT":"Tigerair Taiwan","TG":"Thai Airways","TJ":"Tradewind Aviation",
 "TO":"Transavia France","HV":"Transavia","X3":"TUIfly","TK":"Turkish Airlines","B7":"UNI Air","UA":"United Airlines",
 "VN":"Vietnam Airlines","VS":"Virgin Atlantic","VA":"Virgin Australia","VB":"Viva Aerobus","V7":"Volotea",
 "VY":"Vueling","WP":"Wasaya Airways","WS":"WestJet","WF":"Wideroe","P5":"Wingo","WM":"Winair",
}
ENDED = {"NK": "Spirit Airlines"}          # matrix: "Agreement ended"
OWN = {"BA": "British Airways", "CJ": "BA CityFlyer"}

# 'Business Class Standby on Other Airlines' list -> fare band + notes
B = {
 "A3":("ZED Medium",["Priority: Aegean staff","Includes accompanied parents and siblings"]),
 "AC":("ZED Low",["Priority: Air Canada & Star Alliance staff","Includes accompanied parents"]),
 "TX":("ZED Low",["Priority: Air Caraibes staff","Includes accompanied parents","Premium economy option too"]),
 "NZ":("ZED High",["Priority: Air NZ & Star Alliance staff"]),
 "HM":("ZED Low",["From 15 May 26","Priority: HM staff, then others by check-in time","Includes accompanied parents and siblings"]),
 "AS":("ZED Low",["Priority: Alaska & oneworld staff by check-in time","Includes accompanied parents and siblings"]),
 "AA":("ZED Low",["Priority: AA staff, then oneworld partners","Children under 6 not allowed in Business","Includes accompanied parents and siblings"]),
 "OS":("ZED Low",["Priority: Austrian & Star Alliance staff, by check-in time","Accompanied parents at ZED Medium"]),
 "MX":("ZED Low",["Priority: Breeze staff, then others by check-in time","Includes accompanied parents"]),
 "SN":("ZED Low",["Priority: Brussels & Star Alliance staff, by check-in time","Includes accompanied parents"]),
 "OU":("ZED Low",["Priority: Croatia Airlines staff, by check-in time","Includes accompanied parents"]),
 "4Y":("ZED Low",["Priority: Discover & Star Alliance staff, by check-in time","Includes accompanied parents"]),
 "EY":("ZED Low",["Listed in Economy, upgraded if available","Priority: Etihad staff, then others by joining date","Check in online via the Etihad app — no staff travel counter","Includes accompanied parents and siblings"]),
 "EW":("ZED Low",["Listed in Economy, upgraded if available","Priority: Eurowings & Star Alliance staff","Includes accompanied parents"]),
 "FJ":("ZED Low",["Priority: Fiji Airways staff, then oneworld, by check-in time","Includes accompanied parents and siblings"]),
 "AY":("ZED Low",["Priority: Finnair staff, then oneworld partners","Accompanied parents at ZED Medium"]),
 "FZ":("ZED Low",["Priority: flydubai staff","Includes accompanied parents and siblings"]),
 "GF":("ZED Low",["Priority: Gulf Air staff","Includes accompanied parents"]),
 "HX":("ZED Medium",["Priority: Hong Kong Airlines staff, then others by check-in time","Includes accompanied parents"]),
 "B6":("ZED Low",["Priority: JetBlue staff","Children over 8 only","Includes accompanied parents"]),
 "B0":("ZED Low",["Accompanied parents at ZED Medium"]),
 "LO":("ZED Low",["Priority: LOT staff, then others by check-in time","Children under 9 not allowed in Business"]),
 "LH":("ZED Low",["Priority: Lufthansa Group staff, then others by check-in time","Check in at lufthansa.com","Accompanied parents at ZED Medium"]),
 "DI":("ZED Low",["Priority: Condor Group staff, then others by check-in time","Includes accompanied parents"]),
 "WY":("ZED Low",["Priority: Oman Air staff, then oneworld partners","Mastercard not accepted","Includes accompanied parents and siblings"]),
 "QF":("ZED High",["Priority: Qantas staff, then oneworld partners","Includes accompanied parents and siblings"]),
 "PR":("ZED Medium",["Priority: Philippine Airlines staff, then others","Includes accompanied nominated parents"]),
 "AT":("ZED High",["Priority: Royal Air Maroc staff, then oneworld partners","Children under 18 not allowed in Business","Includes accompanied parents and siblings"]),
 "RJ":("ZED Medium",["Priority: Royal Jordanian staff, then oneworld partners","Includes accompanied nominated parents and siblings"]),
 "SV":("ZED Medium",["Priority: Saudia staff, then others"]),
 "LX":("ZED Low",["Priority: Swiss & Lufthansa Group staff, then others by joining date","Must carry printed e-ticket and listing reference","Use web or kiosk check-in","Includes accompanied parents"]),
 "TP":("ZED Low",["Priority: TAP & Star Alliance staff","Includes accompanied parents"]),
 "UA":("ZED Low",["Priority: United & Star Alliance staff, then others by check-in time","Children under 8 not allowed in Business","Premium cabin on US/Canada domestic flights is very scarce"]),
 "VA":("ZED Low",["Priority: Virgin Australia staff, then others","Onload at flight close, by booking date then check-in time","Track seats in the VA app","Includes accompanied parents and siblings"]),
}
COMMON = ["Standby only, listed via myIDTravel", "No refund if downgraded to Economy"]

staff = {}
for c, n in OWN.items():
    staff[c] = {"s": "own", "biz": True, "fare": "", "notes": ["Own airline"]}
for c, n in MATRIX.items():
    if c in B:
        fare, notes = B[c]
        staff[c] = {"s": "yes", "biz": True, "fare": fare, "notes": COMMON + notes}
    else:
        staff[c] = {"s": "yes", "biz": False, "fare": "", "notes": ["Standby only, listed via myIDTravel", "Not on the Business list: Economy only"]}
for c, n in ENDED.items():
    staff[c] = {"s": "no", "biz": False, "fare": "", "notes": ["Matrix: agreement ended"]}
json.dump(staff, open(f"{OUT}/staff.json", "w"), indent=0)

# ---------- airline names ----------
names = {}
for row in csv.reader(open(f"{SRC}/airlines.dat", encoding="utf-8")):
    if len(row) < 8: continue
    iata = row[3].strip()
    if len(iata) == 2 and row[7] == "Y" and iata not in names:
        names[iata] = row[1]
names.update(MATRIX); names.update(ENDED); names.update(OWN)
names["N0"] = "Norse Atlantic Airways"
json.dump(names, open(f"{OUT}/airlines.json", "w"), separators=(",", ":"))

# ---------- city codes (multi-airport cities) ----------
METROS = {
 "LON": ["LHR","LGW","LCY","STN","LTN","SEN"], "NYC": ["JFK","EWR","LGA"], "PAR": ["CDG","ORY","BVA"],
 "TYO": ["HND","NRT"], "OSA": ["KIX","ITM","UKB"], "SEL": ["ICN","GMP"], "BJS": ["PEK","PKX"], "SHA": ["PVG","SHA"],
 "WAS": ["IAD","DCA","BWI"], "CHI": ["ORD","MDW"], "MIL": ["MXP","LIN","BGY"], "ROM": ["FCO","CIA"],
 "STO": ["ARN","BMA","NYO"], "MOW": ["SVO","DME","VKO"], "BUE": ["EZE","AEP"], "SAO": ["GRU","CGH","VCP"],
 "RIO": ["GIG","SDU"], "YTO": ["YYZ","YTZ"], "YMQ": ["YUL"], "JKT": ["CGK","HLP"], "BKK": ["BKK","DMK"],
 "MEL": ["MEL","AVV"], "SYD": ["SYD","WSI"], "IST": ["IST","SAW"], "TPE": ["TPE","TSA"], "DXB": ["DXB","DWC"],
 "BER": ["BER"], "REK": ["KEF","RKV"], "OSL": ["OSL","TRF"], "MIA": ["MIA"], "HOU": ["IAH","HOU"],
 "DTT": ["DTW"], "QDF": ["DFW","DAL"], "QSF": ["SFO","OAK","SJC"], "QLA": ["LAX","BUR","LGB","SNA","ONT"],
}
json.dump(METROS, open(f"{OUT}/metros.json", "w"), indent=0)

# ---------- country codes (every airport in the country with international flights) ----------
# AUS replaces Austin, Texas (whose airport code is also AUS). Best-guess list of gateways.
COUNTRIES = {
 "AUS": {"name": "Australia", "airports": ["SYD","WSI","MEL","AVV","BNE","OOL","PER","ADL","CBR","CNS","DRW","HBA","NTL"]},
}
json.dump(COUNTRIES, open(f"{OUT}/countries.json", "w"), indent=0)

# ---------- known same-flight-number one-stop services (best guess; edit as needed) ----------
VIA = [
 {"airline": "QF", "number": 1, "from": "SYD", "via": "SIN", "to": "LHR"},
 {"airline": "QF", "number": 2, "from": "LHR", "via": "SIN", "to": "SYD"},
]
json.dump(VIA, open(f"{OUT}/via.json", "w"), indent=1)

print(len(airports), "airports;", len(names), "airline names;", len(staff), "staff entries;",
      sum(1 for v in staff.values() if v["biz"]), "with Business")
