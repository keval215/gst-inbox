"""Made-up companies and goods for the synthetic invoices."""

import random
from dataclasses import dataclass

from app.services.gstin import STATE_CODES, make_gstin


@dataclass(frozen=True)
class Company:
    name: str
    gstin: str
    address: str

    @property
    def state_code(self) -> str:
        return self.gstin[:2]

    @property
    def state_name(self) -> str:
        return STATE_CODES[self.state_code]


@dataclass(frozen=True)
class Item:
    description: str
    hsn_sac: str
    gst_rate_bp: int  # 1800 = 18%
    min_price_paise: int
    max_price_paise: int


# The CA firm's clients (buyers on the sample invoices).
CLIENT_SPECS = [
    ("Kaveri Hardware Mart Pvt Ltd", "29", "14, 3rd Cross, Peenya Industrial Area, Bengaluru 560058"),
    ("Sabarmati Textiles LLP", "24", "Plot 22, Naroda GIDC, Ahmedabad 382330"),
    ("Deccan Office Supplies", "27", "Shop 5, Laxmi Road, Pune 411030"),
]

# Suppliers in several states, giving both intra-state and inter-state invoices.
SUPPLIER_SPECS = [
    ("Sahyadri Steel Works", "27", "Gat No. 41, Chakan MIDC, Pune 410501"),
    ("Konkan Packaging Co.", "27", "B-12, Taloja MIDC, Navi Mumbai 410208"),
    ("Malabar Electricals", "32", "XIV/221, MG Road, Kochi 682016"),
    ("Narmada Polymers Pvt Ltd", "24", "Survey 118, Vatva GIDC, Ahmedabad 382445"),
    ("Tungabhadra Tools", "29", "88, KIADB Industrial Area, Hubballi 580030"),
    ("Yamuna Paper Mills", "09", "C-7, Sector 63, Noida 201301"),
    ("Coromandel Fasteners", "33", "17, SIDCO Estate, Guindy, Chennai 600032"),
    ("Golconda IT Services", "36", "Plot 9, HITEC City, Hyderabad 500081"),
    ("Aravalli Cement Traders", "08", "E-44, Sitapura Industrial Area, Jaipur 302022"),
    ("Brahmaputra Tea Exports", "18", "GS Road, Ulubari, Guwahati 781007"),
    ("Hooghly Jute Products", "19", "12/1, Strand Road, Kolkata 700001"),
    ("Saurashtra Chemicals", "24", "GIDC Phase 2, Rajkot 360003"),
    ("Kaveri Logistics", "29", "21, Whitefield Main Road, Bengaluru 560066"),
    ("Indus Office Furniture", "07", "A-31, Okhla Phase 1, New Delhi 110020"),
    ("Western Ghats Printing Press", "30", "Verna Industrial Estate, Goa 403722"),
]

ITEMS = [
    Item("MS steel rod 12 mm", "7214", 1800, 5500_00, 7200_00),
    Item("Corrugated carton 5-ply", "4819", 1200, 18_00, 46_00),
    Item("LED panel light 18W", "9405", 1200, 420_00, 780_00),
    Item("PVC granules (per kg)", "3904", 1800, 95_00, 140_00),
    Item("Hex bolt M10 x 50 (box of 100)", "7318", 1800, 650_00, 980_00),
    Item("A4 copier paper 75 GSM (ream)", "4802", 1200, 230_00, 310_00),
    Item("Copper wire 2.5 sq mm (90 m coil)", "8544", 1800, 2100_00, 2900_00),
    Item("Cordless drill 18V", "8467", 1800, 4800_00, 7900_00),
    Item("Portland cement 53 grade (bag)", "2523", 2800, 360_00, 440_00),
    Item("Assam CTC tea (per kg)", "0902", 500, 210_00, 340_00),
    Item("Jute sacking bag", "6305", 500, 38_00, 72_00),
    Item("Office chair, mesh back", "9401", 1800, 3400_00, 6200_00),
    Item("Software support, monthly", "998314", 1800, 12000_00, 45000_00),
    Item("Goods transport service", "996511", 1200, 4500_00, 18000_00),
    Item("Printing of brochures (per 100)", "998912", 1800, 900_00, 1600_00),
    Item("Caustic soda flakes (per kg)", "2815", 1800, 42_00, 66_00),
]

_PAN_TYPES = "CFP"  # company, firm, proprietor (4th character of a PAN)


def _random_pan(rng: random.Random, name: str) -> str:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    first3 = "".join(rng.choice(letters) for _ in range(3))
    holder_type = rng.choice(_PAN_TYPES)
    initial = name[0].upper()
    digits = f"{rng.randint(0, 9999):04d}"
    return f"{first3}{holder_type}{initial}{digits}{rng.choice(letters)}"


def build_companies(seed: int) -> tuple[list[Company], list[Company]]:
    rng = random.Random(seed)
    clients = [Company(n, make_gstin(s, _random_pan(rng, n)), a) for n, s, a in CLIENT_SPECS]
    suppliers = [Company(n, make_gstin(s, _random_pan(rng, n)), a) for n, s, a in SUPPLIER_SPECS]
    return clients, suppliers
