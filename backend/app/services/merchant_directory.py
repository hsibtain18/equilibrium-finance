"""Curated directory of well-known Pakistani merchants.

Entries here are shown with a "verified" badge in merchant search: the name and
category are maintained by us rather than typed by a user. Keep `category` to a
small set of generic names so it can be matched to a user's own categories.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DirectoryMerchant:
    name: str
    category: str
    aliases: tuple[str, ...] = field(default_factory=tuple)


DIRECTORY: tuple[DirectoryMerchant, ...] = (
    # Ride hailing & transport
    DirectoryMerchant("Careem", "Transport", ("careem go", "careem bike")),
    DirectoryMerchant("Uber", "Transport"),
    DirectoryMerchant("inDrive", "Transport", ("indriver", "in drive")),
    DirectoryMerchant("Bykea", "Transport"),
    DirectoryMerchant("Daewoo Express", "Travel", ("daewoo",)),
    DirectoryMerchant("Faisal Movers", "Travel"),
    DirectoryMerchant("PIA", "Travel", ("pakistan international airlines",)),
    DirectoryMerchant("Airblue", "Travel"),
    DirectoryMerchant("SereneAir", "Travel", ("serene air",)),
    DirectoryMerchant("Pearl-Continental", "Travel", ("pc hotel", "pearl continental")),
    # Food delivery & restaurants
    DirectoryMerchant("Foodpanda", "Food", ("food panda", "pandamart")),
    DirectoryMerchant("KFC", "Food"),
    DirectoryMerchant("McDonald's", "Food", ("mcdonalds", "mcd")),
    DirectoryMerchant("Pizza Hut", "Food"),
    DirectoryMerchant("Domino's", "Food", ("dominos",)),
    DirectoryMerchant("Hardee's", "Food", ("hardees",)),
    DirectoryMerchant("Savour Foods", "Food", ("savour",)),
    DirectoryMerchant("Kababjees", "Food"),
    DirectoryMerchant("Gloria Jean's", "Food", ("gloria jeans",)),
    DirectoryMerchant("Tim Hortons", "Food"),
    # Groceries
    DirectoryMerchant("Imtiaz Super Market", "Groceries", ("imtiaz",)),
    DirectoryMerchant("Carrefour", "Groceries"),
    DirectoryMerchant("Metro Cash & Carry", "Groceries", ("metro",)),
    DirectoryMerchant("Al-Fatah", "Groceries", ("al fatah", "alfatah")),
    DirectoryMerchant("Chase Up", "Groceries", ("chaseup",)),
    DirectoryMerchant("Naheed Supermarket", "Groceries", ("naheed",)),
    # Utilities & telecom
    DirectoryMerchant("K-Electric", "Utilities", ("ke", "k electric", "kelectric")),
    DirectoryMerchant("LESCO", "Utilities"),
    DirectoryMerchant("IESCO", "Utilities"),
    DirectoryMerchant("SNGPL", "Utilities", ("sui northern",)),
    DirectoryMerchant("SSGC", "Utilities", ("sui southern",)),
    DirectoryMerchant("PTCL", "Utilities"),
    DirectoryMerchant("Nayatel", "Utilities"),
    DirectoryMerchant("StormFiber", "Utilities", ("storm fiber",)),
    DirectoryMerchant("Jazz", "Mobile", ("mobilink",)),
    DirectoryMerchant("Zong", "Mobile"),
    DirectoryMerchant("Telenor", "Mobile"),
    DirectoryMerchant("Ufone", "Mobile"),
    # Fuel
    DirectoryMerchant("PSO", "Fuel", ("pakistan state oil",)),
    DirectoryMerchant("Shell", "Fuel"),
    DirectoryMerchant("TotalEnergies Parco", "Fuel", ("total parco", "total")),
    DirectoryMerchant("Attock Petroleum", "Fuel", ("attock",)),
    # Shopping
    DirectoryMerchant("Daraz", "Shopping"),
    DirectoryMerchant("Khaadi", "Shopping"),
    DirectoryMerchant("Gul Ahmed", "Shopping", ("ideas",)),
    DirectoryMerchant("Sapphire", "Shopping"),
    DirectoryMerchant("J.", "Shopping", ("junaid jamshed",)),
    DirectoryMerchant("Outfitters", "Shopping"),
    DirectoryMerchant("Servis", "Shopping"),
    DirectoryMerchant("Bata", "Shopping"),
    # Entertainment & subscriptions
    DirectoryMerchant("Netflix", "Entertainment"),
    DirectoryMerchant("Spotify", "Entertainment"),
    DirectoryMerchant("YouTube Premium", "Entertainment", ("youtube",)),
    DirectoryMerchant("Cinepax", "Entertainment"),
    DirectoryMerchant("Nueplex", "Entertainment"),
    # Health
    DirectoryMerchant("Aga Khan University Hospital", "Health", ("aga khan", "akuh")),
    DirectoryMerchant("Shaukat Khanum", "Health"),
    DirectoryMerchant("Dawaai", "Health"),
    DirectoryMerchant("D. Watson", "Health", ("d watson",)),
)
