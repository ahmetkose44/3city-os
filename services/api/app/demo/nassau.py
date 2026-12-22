"""SIMULATED demo data for the Nassau County pack: same tables and sizes as Malatya's, with Nassau places.

Nothing here is a real record. Crews, incidents, budgets, tenders, posts and people are invented and every row is
written with is_mock (or returned with "mock": true), so the screens label it Simulated.
"""
import re

TOWNS = [("town-hempstead", "HM", "Hempstead"), ("town-north-hempstead", "NH", "North Hempstead"),
         ("town-oyster-bay", "OB", "Oyster Bay"), ("city-glen-cove", "GC", "Glen Cove"), ("city-long-beach", "LB", "Long Beach")]
C = "nassau-county"
BASE = {"town-hempstead": ["Levittown", "Elmont", "Merrick", "Uniondale"], "town-north-hempstead": ["Manhasset", "Carle Place", "Mineola", "Port Washington"],
        "town-oyster-bay": ["Hicksville", "Syosset", "Massapequa", "Plainview"], "city-glen-cove": ["Glen Cove"] * 4,
        "city-long-beach": ["Long Beach"] * 4}
UNITS = [("FEN", "Highways", "fen"), ("TMZ", "Sanitation", "temizlik"), ("ZAB", "Code Enforcement", "zabita"), ("PRK", "Parks", "park")]

SEED = {
    # 2020 US Census, whole towns and cities
    "DISTRICT_POP": {"hem": 793409, "nhe": 237639, "oyb": 301332, "glc": 28365, "lbc": 35029},
    "URBAN_SHARE": {"hem": 1.0, "nhe": 1.0, "oyb": 1.0, "glc": 1.0, "lbc": 1.0},
    "DMAS": [("DMA-01", "Hicksville", ["Hicksville", "Plainview"], 620, 118, 4.6, 14200, False),
             ("DMA-02", "Garden City", ["Garden City", "Mineola"], 410, 62, 4.4, 8800, True),
             ("DMA-03", "Levittown", ["Levittown", "East Meadow"], 680, 151, 4.8, 17900, False),
             ("DMA-04", "Port Washington", ["Port Washington", "Manhasset"], 390, 58, 5.2, 8100, True),
             ("DMA-05", "Merrick–Bellmore", ["Merrick", "Bellmore"], 450, 96, 4.5, 11200, False)],
    "TANKS": [("T-1", "Tank T-1 Hicksville", "Hicksville", 7500), ("T-2", "Tank T-2 Garden City", "Garden City", 5600),
              ("T-3", "Tank T-3 Port Washington", "Port Washington", 3800)],
    "AQ_STATIONS": [("A1", "Mineola", "Mineola", 34), ("A2", "Hempstead", "Hempstead (village)", 41), ("A3", "Glen Cove", "Glen Cove", 24),
                    ("A4", "Hicksville", "Hicksville", 38), ("A5", "Long Beach", "Long Beach", 22), ("A6", "Valley Stream", "Valley Stream", 45)],
    "JUNCTIONS": [("J1", "Mineola center", "Mineola", 2400, 52), ("J2", "Hempstead center", "Hempstead (village)", 1900, 41),
                  ("J3", "Garden City", "Garden City", 1500, 36), ("J4", "Uniondale", "Uniondale", 1700, 29),
                  ("J5", "Carle Place", "Carle Place", 2100, 47), ("J6", "Garden City Park", "Garden City Park", 1300, 24),
                  ("J7", "West Hempstead", "West Hempstead", 1600, 33), ("J8", "Williston Park", "Williston Park", 1100, 22)],
    "FIRE_STATIONS": [("S1", "Mineola station", "Mineola", 9, 42), ("S2", "Hicksville station", "Hicksville", 7, 30),
                      ("S3", "Freeport station", "Freeport", 7, 28), ("S4", "Valley Stream station", "Valley Stream", 6, 26),
                      ("S5", "Glen Cove station", "Glen Cove", 5, 20), ("S6", "Long Beach station", "Long Beach", 5, 22),
                      ("S7", "Massapequa station", "Massapequa", 6, 24), ("S8", "Port Washington station", "Port Washington", 5, 20)],
    "ASSEMBLY": [("TA-1", "Mineola", 6000), ("TA-2", "Uniondale", 15000), ("TA-3", "East Meadow", 12000), ("TA-4", "Glen Cove", 4000),
                 ("TA-5", "Long Beach", 7000), ("TA-6", "Bethpage", 10000)],
    "INCIDENTS": [("fire", "House fire", "Second-floor fire, reported through 911", 3, "assigned", "Levittown", None),
                  ("pipe_burst", "Water main break", "12-inch cast iron main, street flooded", 3, "verified", "Hicksville", "town-hempstead"),
                  ("traffic", "Multi-vehicle crash", "3 cars, right lane blocked", 2, "responding", "Uniondale", None),
                  ("air", "PM10 above threshold", "Traffic related, light wind expected", 2, "detected", "Valley Stream", None)],
    "TEAMS": [("EK-SU-1", "Water Repair 1", "su", C, "Mineola"), ("EK-SU-2", "Water Repair 2", "su", C, "Hicksville"),
              ("EK-SU-3", "Sewer Crew", "su", C, "Freeport"), ("EK-UL-1", "Transit Inspection", "ulasim", C, "Hempstead (village)"),
              ("EK-CO-SOS1", "County Social Services 1", "sosyal", C, "Uniondale"), ("EK-CO-SOS2", "County Social Services 2", "sosyal", C, "Hicksville"),
              *[(f"EK-{k}-{c}", f"{n} {u}", unit, t, BASE[t][i]) for t, k, n in TOWNS for i, (c, u, unit) in enumerate(UNITS)],
              *[(f"EK-{k}-SOS", f"{n} Senior & Family Aid", "sosyal", t, BASE[t][0]) for t, k, n in TOWNS]],
    "FIRST": ["Emma", "Michael", "Sofia", "James", "Grace", "David", "Maria", "Kevin", "Anna", "Daniel", "Laura", "Brian"],
    "LAST": ["Miller", "Garcia", "Cohen", "Rossi", "Kim", "Murphy", "Patel", "Brown", "Lopez", "Schmidt", "Nguyen", "Clark"],
    "CONDITIONS": ["Lives alone", "Bedridden", "Severe disability (70%+)", "Uses a wheelchair", "Visually impaired", "Dementia diagnosis"],
    "NEEDS": ["Weekly hot meals", "Vehicle and escort for evacuation", "Home health visit", "Heating assistance", "Medication follow-up"],
    "STREETS": ["Maple", "Oak", "Cedar", "Elm", "Birch", "Walnut", "Lakeview", "Meadow", "Willow", "Chestnut"],
    "ADDRESS": "{no} {street} St, {name}", "ADDRESS_MASKED": "** ***** St, {name}", "ASSEMBLY_NAME": "Assembly area {id} ({place})",
    "AQ_NAME": "Air station {name}", "PLATE": "{letters} {no}", "VEHICLE_NAME": {"tram": "LIRR", "bus": "NICE"},
    "WORKS": [
        ("PRM-118", C, "permit", "County Public Works", "Asfalt yenileme", "Old Country Road", 4, 9, 0),
        ("PRM-121", C, "permit", "Gas utility", "Gas main replacement", "Old Country Road", 26, 40, 0),
        ("PRM-124", C, "permit", "Water district", "Water main replacement", "Hempstead Turnpike", 12, 30, 0),
        ("PRM-125", C, "permit", "Internet provider", "Fiber duct installation", "Hempstead Turnpike", 18, 24, 0),
        ("PRM-130", C, "permit", "Electric utility", "Underground cable maintenance", "Northern Boulevard", 2, 5, 0),
        ("PRM-133", "town-oyster-bay", "permit", "Town of Oyster Bay", "Sidewalk rebuild", "Woodbury Road", 7, 15, 0),
        ("RW-201", C, "planned", "County Public Works", "Hot asphalt paving", "Merrick Road", -6, 3, 0.68),
        ("RW-204", "town-hempstead", "planned", "Hempstead Highways", "Curb and sidewalk repair", "Jerusalem Avenue", -10, 6, 0.55),
        ("RW-207", "town-north-hempstead", "planned", "North Hempstead Highways", "Curb repair", "Willis Avenue", -3, 8, 0.2),
        ("RW-209", C, "planned", "County Public Works", "Cold patch pothole repair (winter)", "Peninsula Boulevard", -1, 2, 0.4),
        ("URG-31", C, "urgent", "Water district", "Main break, road excavated", "Newbridge Road", 0, 1, 0.3),
        ("URG-32", C, "urgent", "County Public Works", "Road collapse, lane closed", "Long Beach Road", 0, 2, 0.1),
        ("URG-33", "town-hempstead", "urgent", "Hempstead Highways", "Collapsed manhole cover", "Hempstead Avenue", 0, 1, 0.6)],
    "FLEET": [("zabita", C, 4, "County Enforcement"), *[("zabita", t, 2, f"{n} Code Enforcement") for t, _, n in TOWNS[:3]],
              ("itfaiye", C, 8, "Fire engine"), ("hizmet", C, 4, "County Public Works"),
              *[("hizmet", t, 3, f"{n} Sanitation") for t, _, n in TOWNS], ("tuzlama", C, 8, "County Salt Truck"),
              *[("tuzlama", t, 2, f"{n} Salt Truck") for t, _, n in TOWNS]],
    "DEPOTS": [("TZ-CO", C, "County salt depot", 3800, 6000, "Old Country Road"),
               ("TZ-HM", "town-hempstead", "Hempstead salt depot", 1640, 2600, "Merrick Road"),
               ("TZ-NH", "town-north-hempstead", "North Hempstead salt depot", 640, 1200, "Willis Avenue"),
               ("TZ-OB", "town-oyster-bay", "Oyster Bay salt depot", 820, 1500, "Woodbury Road")],
    "PLANT": ("County asphalt plant", "Old Country Road"),
}

COMPLAINTS = {
    "TEXTS": {"su_ariza": ["Water main leaking onto the street", "No water since this morning", "Very low water pressure"],
              "kanalizasyon": ["Sewer backing up, strong smell", "Broken manhole cover"],
              "yol_kaldirim": ["Large pothole in the road", "Broken sidewalk slabs", "Rough pavement is damaging cars"],
              "temizlik": ["Trash not collected for 3 days", "Litter left after the street fair"],
              "aydinlatma": ["Street light is out", "Lights not working in the park"],
              "gurultu": ["Construction noise late at night", "Loud music from a business"],
              "zabita": ["Sidewalk is blocked", "Illegally parked truck blocks the street"],
              "park": ["Broken swing in the playground", "Tree branch touching the wires"],
              "ulasim": ["Bus passed the stop without stopping", "Bus is not keeping to the schedule"]},
    "NOTES": ["Fault repaired", "Area cleaned", "Repair completed", "Resident informed"],
}

POSTS = [
    ("Local news (simulated)", None, "Nassau County completed repaving on Old Country Road ahead of schedule."),
    ("Social media (simulated)", "@levittown_resident", "Two days of water outage near Hicksville and no answer from Oyster Bay. Terrible!"),
    ("Local news (simulated)", None, "Town of Hempstead opened a new playground in Merrick, residents are happy."),
    ("Social media (simulated)", "@commuter_516", "Traffic is stuck every evening at the Mineola crossing. Nassau County needs to fix the signals."),
    ("Local news (simulated)", None, "The County Executive reviewed coastal flood protection work in Long Beach."),
    ("Social media (simulated)", "@southshore_fan", "The Long Beach summer festival was great, thanks to the city crews."),
    ("Social media (simulated)", "@elmont_neighbor", "Trash is overflowing in Hempstead again and the smell is awful."),
    ("Local news (simulated)", None, "North Hempstead starts replacing old water mains; expect short outages during the work."),
    ("Social media (simulated)", "@student_nassau", "Morning buses to the college are too crowded, Nassau County needs more trips."),
    ("Local news (simulated)", None, "Nassau County air quality notice: residents asked to limit outdoor burning."),
    ("Social media (simulated)", "@shop_owner_ob", "Oyster Bay crews fixed the pothole in one day. Fast work, thanks."),
    ("Local news (simulated)", None, "Glen Cove began restoration work on its waterfront."),
]

NLP = {
    "TR_LOWER": {}, "CITY": ["nassau county"],
    "WATCH": {C: ["nassau county", "county executive"], "town-hempstead": ["town of hempstead", "hempstead"],
              "town-north-hempstead": ["north hempstead"], "town-oyster-bay": ["oyster bay"], "city-glen-cove": ["glen cove"],
              "city-long-beach": ["long beach"]},
    "MAYORS": {C: [], "town-hempstead": [], "town-north-hempstead": [], "town-oyster-bay": [], "city-glen-cove": [], "city-long-beach": []},
    "OFFICE_PHRASES": ["county executive", "town supervisor", "mayor"],
    "TOPICS": {"su": ["water outage", "water main", "sewer", "drinking water"], "trafik": ["traffic", "crash", "signals", "parking"],
               "ulasim": ["lirr", "bus", "train", "transit"], "temizlik": ["trash", "garbage", "litter", "smell"],
               "yol": ["road", "pothole", "sidewalk", "repav"], "afet": ["flood", "storm", "hurricane", "earthquake", "fema"],
               "cevre": ["air quality", "park", "playground", "tree", "beach"], "sosyal": ["senior", "childcare", "shelter", "assistance"],
               "kultur": ["festival", "concert", "fair", "museum"]},
    "POS": ["thanks", "great", "happy", "fixed", "fast work", "opened", "completed", "ahead of schedule", "praise", "improved"],
    "NEG": ["terrible", "awful", "outage", "stuck", "crowded", "overflowing", "complain", "delay", "crash", "broken", "angry", "no answer"],
}

MGMT = {
    "BUDGET": [("Public Works", 245, 0.93), ("Administration and Personnel", 190, 0.95), ("Sanitation", 82, 0.97), ("Transportation", 69, 0.88),
               ("Parks", 41, 0.81), ("Emergency Services", 38, 0.9), ("Social Services", 36, 1.04), ("Culture and Recreation", 21, 0.76),
               ("Code Enforcement", 14, 0.92), ("Planning and Buildings", 12, 0.71)],
    "BUDGET_RULES": [
        ("crit", "Possible split purchase", "Parks: 6 invoices from one supplier in 10 days, each just under the bidding threshold", "The total may require a single tender"),
        ("warn", "Unit price above market", "Public Works paid 18% above the market average for asphalt binder", "Compared with 4 purchases in the last 6 months"),
        ("warn", "Duplicate invoice", "Sanitation: the same invoice number appears twice in the payment list", "Second payment stopped, waiting for approval"),
        ("info", "Year-end spending peak", "Culture and Recreation: December spending is 2.7 times the monthly average", "Risk of rushed purchases")],
    "CONTRACTS": [("Coastal road, phase 2", "Contractor A", 48, 0.72, 0.61, 8, 1), ("New service building", "Contractor B", 31, 0.55, 0.58, -3, 0),
                  ("Recreation center, Hicksville", "Contractor C", 15, 0.9, 0.74, 22, 2), ("Water main renewal, zone 3", "Contractor D", 26, 0.48, 0.52, 0, 0),
                  ("Mineola plaza", "Contractor E", 19, 0.81, 0.83, 4, 0), ("Childcare and youth center, Uniondale", "Contractor F", 10, 0.66, 0.44, 31, 1),
                  ("Smart junctions (24 sites)", "Contractor G", 6, 0.4, 0.42, -6, 0), ("Wastewater plant expansion", "Contractor H", 54, 0.35, 0.29, 12, 0)],
    "TENDERS": [("2026-1184", "Winter road salt (8,000 t)", "Public Works", "Goods", "Open tender", 0.9, 5, 6, 0.78, "Oct 15", "Nov 2", "Nov 20"),
                ("2026-1201", "Youth center extra works", "Hempstead Highways", "Construction", "Open tender", 2.8, 3, 4, 2.6, "Nov 21", "Dec 10", None),
                ("2026-1215", "Bus stop displays (120)", "Transportation", "Goods", "Open tender", 3.4, 2, 2, 3.39, "Nov 25", "Dec 12", None),
                ("2026-1222", "Water meter renewal (25,000)", "Water district", "Goods", "Open tender", 6.1, 1, None, None, "Dec 1", "Dec 24", None),
                ("2026-1230", "Asphalt plant yearly maintenance", "Public Works", "Services", "Negotiated (pazarlık)", 1.2, 4, 3, 0.94, "Nov 28", "Dec 8", None),
                ("2026-1236", "LED street lighting, phase 1", "Public Works", "Construction", "Open tender", 8.8, 1, None, None, "Dec 5", "Jan 6", None),
                ("2027-0012", "Refuse truck rental (24)", "Sanitation", "Services", "Open tender", 7.4, 0, None, None, "Jan (plan)", None, None),
                ("2027-0019", "Coastal resilience studies", "Administration", "Consulting", "Invited bidders", 1.8, 0, None, None, "Feb (plan)", None, None)],
    "SUGGESTED": ["Prepare today's executive briefing: critical incidents, service requests, water, traffic and weather. Most important first.",
                  "What are the 5 most important decisions I need to make this week? Give your recommendation and reasoning for each.",
                  "Are we ready for winter operations for the next 3 nights? Salt stock, trucks and areas at risk.",
                  "In which area is resident satisfaction falling, and why?"],
    "DIESEL_TL_L": 1.0,
    "SYSTEM": ("You are the decision assistant for the Nassau County Executive in NassAI Cognitive City OS. Rely only on the JSON city "
               "summary you are given; never invent a number that is not in it, and say when you do not know. Write in plain, short English: "
               "most important point first, then the recommendation and the reason. Say where the data is simulated. You cannot carry out any "
               "action yourself; you recommend, and people decide and approve."),
}

CITY = {
    "FLIGHTS": [("JetBlue", "Boston (BOS)", "07:40", 150), ("Delta", "Atlanta (ATL)", "08:55", 180), ("American", "Miami (MIA)", "10:20", 172),
                ("JetBlue", "Orlando (MCO)", "12:45", 160), ("Delta", "Los Angeles (LAX)", "14:10", 200), ("American", "Dallas (DFW)", "15:35", 165),
                ("JetBlue", "San Juan (SJU)", "17:05", 160), ("Delta", "London (LHR)", "19:25", 220), ("JetBlue", "Chicago (ORD)", "21:50", 150),
                ("Delta", "Seattle (SEA)", "23:05", 175)],
    "BUS_CITIES": ["Boston", "Philadelphia", "Washington", "Albany", "Hartford", "Baltimore", "Providence", "Montauk", "Riverhead"],
    "BUS_FIRMS": ["Operator A", "Operator B", "Operator C", "Operator D", "Operator E"],
    "AIRPORT": (-73.7781, 40.6413), "MASTI": (-73.6407, 40.7404),
    "AIRPORT_NAME": "JFK Airport", "AIRPORT_TO": "JFK Airport", "TERMINAL_NAME": "Mineola Intermodal Center", "TERMINAL_SHORT": "Mineola",
    "TRANSIT_SOURCE": "LIRR branches and trains: MTA (live). NICE routes and stops: NICE timetable (2026). Bus positions are simulated.",
}

EXTERNAL = {
    "EONET_BBOX": (-80.0, 45.0, -70.0, 38.0), "LTAT": {"icao": "KJFK", "iata": "JFK", "lon": -73.7781, "lat": 40.6413}, "AIRPORT_AT": "JFK Airport",
    "MOCK_AIRCRAFT": [("JBU2NE", "United States", -73.5, 40.9, 190, 9800), ("DAL7KM", "United States", -73.55, 40.62, 280, 1500),
                      ("AAL1MZ", "United States", -73.9, 40.5, 60, 11000), ("UAL4TM", "United States", -73.3, 40.8, 260, 10400)],
    "MOCK_FIRES": [], "MOCK_EVENTS": [],
}

QUAKE = {"FAULTS": {     # approximate traces, for the demonstration model only
    "puturge": {"name": "New York Bight (offshore, approximate)", "line": [[-73.95, 40.42], [-73.70, 40.47], [-73.45, 40.50]]},
    "ramapo": {"name": "Ramapo Fault (approximate)", "line": [[-74.75, 40.60], [-74.40, 40.90], [-74.05, 41.20]]},
    "manhattan": {"name": "125th Street Fault (approximate)", "line": [[-73.97, 40.82], [-73.94, 40.80], [-73.92, 40.79]]},
}}

OVERRIDES = {
    "seed": SEED, "feeds.mock_complaints": COMPLAINTS, "media.worker": {"MOCK_POSTS": POSTS}, "media.nlp": NLP, "routers.mgmt": MGMT,
    "routers.city": CITY, "integrations.external": EXTERNAL, "domain.quake": QUAKE,
    "media.sources": {"GOOGLE_QUERIES": ['"Nassau County" New York', '"Town of Hempstead"', '"North Hempstead"', '"Town of Oyster Bay"', '"Glen Cove" NY', '"Long Beach" NY'],
                      "GOOGLE_LOCALE": "hl=en-US&gl=US&ceid=US:en"},
    "grid.seed": {"CODE": {t: k for t, k, _ in TOWNS} | {C: "CO"}, "CELLS_PER_OFFICER": 3, "OFFICER": "Grid officer {first} {last}.",
                  "FIRST": SEED["FIRST"], "LAST": "MGCRKPBLSNWT"},
    "routers.citizen": {"PHONE": re.compile(r"^[2-9]\d{9}$")},
    "feeds.mock_feed": {"MOCK_QUAKES": []},
}
