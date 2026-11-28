"""Generate 10,000,000 rows of legacy shop data as TSV files for LOAD DATA.

1,000,000 users + 50,000 products + 3,000,000 orders + 5,950,000 order_items = 10,000,000 rows.
Deliberately includes the awkward bits real MySQL data has: mixed-case emails, accented names,
emoji, zero dates, unsigned values above 32,767 and JSON.
Usage: python3 generate_data.py OUTDIR
"""
import random, sys, json, datetime as dt
from pathlib import Path

random.seed(42)
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
N_USERS, N_PRODUCTS, N_ORDERS, N_ITEMS = 1_000_000, 50_000, 3_000_000, 5_950_000
FIRST = ["Maria", "John", "José", "Zoë", "Amina", "Wei", "Olga", "Kwame", "Siobhán", "Lukas", "Nguyễn", "Priya",
         "Ahmed", "Sofia", "Chloé", "Mateo", "Aiko", "Fatuma", "Björn", "Grace"]
LAST = ["Garcia", "Smith", "Müller", "Otieno", "Kowalski", "Chen", "Dubois", "Mensah", "O'Brien", "Rossi",
        "Tanaka", "Njoroge", "Silva", "Novák", "Haddad", "Andersson", "Kariuki", "López", "Ivanova", "Patel"]
DOMAINS = ["example.com", "Example.com", "mail.test", "EXAMPLE.org"]
COUNTRIES = ["KE", "DE", "US", "IN", "BR", "NG", "FR", "GB", "JP", "ZA"]
NOUNS = ["Mug", "Backpack", "Lamp", "Notebook", "Headphones", "Kettle", "Jacket", "Sneakers", "Chair", "Bottle"]
ADJ = ["Classic", "Eco", "Compact", "Deluxe", "Travel", "Smart", "Vintage", "Pro", "Mini", "Ultra"]
EMOJI = [" ☕", " 🎒", " 💡", " 🎧", " 🔥", " 🌱"]
STATUS = ["pending", "paid", "shipped", "delivered", "cancelled"]
START = dt.datetime(2019, 1, 1)


def ts(days_max=2500):
    return (START + dt.timedelta(seconds=random.randint(0, days_max * 86400))).strftime("%Y-%m-%d %H:%M:%S")


def esc(s):
    return s.replace("\\", "\\\\").replace("\t", " ").replace("\n", " ")


with open(out / "users.tsv", "w", encoding="utf-8") as f:
    for i in range(1, N_USERS + 1):
        fn, ln = random.choice(FIRST), random.choice(LAST)
        local = f"{fn}.{ln}{i}".replace("'", "")
        email = f"{local}@{random.choice(DOMAINS)}" if random.random() < 0.3 else f"{local}@example.com".lower()
        r = random.random()
        last_login = "\\N" if r < 0.10 else ("0000-00-00 00:00:00" if r < 0.12 else ts())
        f.write(f"{i}\t{esc(email)}\t{esc(fn + ' ' + ln)}\t{1 if random.random() < 0.9 else 0}\t"
                f"{random.choice(COUNTRIES)}\t{last_login}\t{ts()}\n")

with open(out / "products.tsv", "w", encoding="utf-8") as f:
    for i in range(1, N_PRODUCTS + 1):
        name = f"{random.choice(ADJ)} {random.choice(NOUNS)} {i}" + (random.choice(EMOJI) if random.random() < 0.05 else "")
        attrs = "\\N" if random.random() < 0.3 else esc(json.dumps(
            {"color": random.choice(["black", "white", "red", "green"]), "weight_g": random.randint(50, 5000)}))
        f.write(f"{i}\tSKU-{i:06d}\t{esc(name)}\t{random.randint(199, 49999) / 100:.2f}\t{random.randint(0, 65535)}\t{attrs}\n")

with open(out / "orders.tsv", "w", encoding="utf-8") as f:
    for i in range(1, N_ORDERS + 1):
        created = ts()
        f.write(f"{i}\t{random.randint(1, N_USERS)}\t{random.choices(STATUS, [5, 20, 15, 55, 5])[0]}\t"
                f"{random.randint(500, 99999) / 100:.2f}\t{1 if random.random() < 0.08 else 0}\t{created}\t{created}\n")

with open(out / "order_items.tsv", "w", encoding="utf-8") as f:
    for i in range(1, N_ITEMS + 1):
        order_id = i if i <= N_ORDERS else random.randint(1, N_ORDERS)   # every order has at least one item
        f.write(f"{i}\t{order_id}\t{random.randint(1, N_PRODUCTS)}\t{random.randint(1, 5)}\t{random.randint(199, 49999) / 100:.2f}\n")

print("rows:", N_USERS + N_PRODUCTS + N_ORDERS + N_ITEMS)
