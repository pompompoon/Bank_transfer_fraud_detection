"""
銀行送金ネットワーク サンプルデータ生成スクリプト
==============================================
不正検知用のリアルなサンプルデータを生成する。

データモデル:
- Customer (顧客): 口座保有者
- Account (口座): 銀行口座
- Transaction (送金): 口座間の資金移動
- Phone (電話番号): 連絡先情報
- Address (住所): 住所情報
- Email (メール): メールアドレス

不正パターン:
1. 詐欺リング (Fraud Ring): 複数の人物が連絡先情報を共有
2. 不正送金チェーン (Money Laundering Chain): 資金洗浄のための多段階送金
3. ファンアウト (Fan-out): 一つの口座から多数の口座への分散送金
4. 循環送金 (Circular Transfer): 資金がリング状に循環
"""

import json
import random
import uuid
from datetime import datetime, timedelta
from pathlib import Path

random.seed(42)

# ============================================================
# 設定
# ============================================================
NUM_LEGIT_CUSTOMERS = 50      # 正当な顧客数
NUM_FRAUD_RING_MEMBERS = 8    # 詐欺リングメンバー数
NUM_LAUNDERING_NODES = 6      # マネーロンダリングノード数
NUM_LEGIT_TRANSACTIONS = 200  # 正当な取引数


def generate_id():
    return str(uuid.uuid4())[:8]


def random_date(start_days_ago=365, end_days_ago=0):
    start = datetime.now() - timedelta(days=start_days_ago)
    end = datetime.now() - timedelta(days=end_days_ago)
    delta = end - start
    random_days = random.randint(0, delta.days)
    return (start + timedelta(days=random_days)).strftime("%Y-%m-%d %H:%M:%S")


# ============================================================
# 日本の名前・住所データ
# ============================================================
LAST_NAMES = [
    "田中", "鈴木", "佐藤", "高橋", "伊藤", "渡辺", "山本", "中村",
    "小林", "加藤", "吉田", "山田", "松本", "井上", "木村", "林",
    "斎藤", "清水", "山口", "阿部", "池田", "橋本", "石川", "前田"
]

FIRST_NAMES = [
    "太郎", "花子", "一郎", "美咲", "健太", "優子", "翔太", "愛",
    "大輝", "さくら", "拓海", "陽菜", "蓮", "結衣", "悠真", "凛",
    "陸", "葵", "新", "紬", "湊", "芽依", "朝陽", "莉子"
]

CITIES = [
    "東京都千代田区", "東京都新宿区", "東京都渋谷区", "大阪府大阪市",
    "神奈川県横浜市", "愛知県名古屋市", "福岡県福岡市", "北海道札幌市",
    "京都府京都市", "兵庫県神戸市", "埼玉県さいたま市", "千葉県千葉市"
]

STREETS = [
    "1-2-3", "4-5-6", "7-8-9", "10-11-12", "2-3-4",
    "5-6-7", "8-9-10", "11-12-13", "3-4-5", "6-7-8"
]

BANKS = ["みずほ銀行", "三菱UFJ銀行", "三井住友銀行", "りそな銀行", "ゆうちょ銀行"]

ACCOUNT_TYPES = ["普通", "当座", "定期"]


def random_phone():
    return f"0{random.randint(70,90)}-{random.randint(1000,9999)}-{random.randint(1000,9999)}"


def random_email(name):
    domains = ["gmail.com", "yahoo.co.jp", "outlook.com", "icloud.com"]
    return f"{name.lower()}_{random.randint(100,999)}@{random.choice(domains)}"


def random_address():
    return f"{random.choice(CITIES)} {random.choice(STREETS)}"


# ============================================================
# データ生成
# ============================================================
customers = []
accounts = []
transactions = []
phones = []
addresses = []
emails = []
relationships = []  # Customer <-> ContactInfo のリンク


def create_customer(customer_id, first_name, last_name, is_fraud=False,
                    fraud_type=None):
    return {
        "id": customer_id,
        "first_name": first_name,
        "last_name": last_name,
        "full_name": f"{last_name} {first_name}",
        "is_fraud": is_fraud,
        "fraud_type": fraud_type,
        "created_at": random_date(730, 30)
    }


def create_account(account_id, customer_id, balance=None):
    return {
        "id": account_id,
        "customer_id": customer_id,
        "bank": random.choice(BANKS),
        "account_type": random.choice(ACCOUNT_TYPES),
        "balance": balance or round(random.uniform(10000, 5000000), 0),
        "credit_limit": round(random.uniform(100000, 3000000), 0),
        "opened_at": random_date(365, 30),
        "status": "active"
    }


def create_transaction(from_account, to_account, amount, tx_type="transfer",
                       is_fraud=False, fraud_pattern=None):
    return {
        "id": generate_id(),
        "from_account": from_account,
        "to_account": to_account,
        "amount": round(amount, 0),
        "type": tx_type,
        "is_fraud": is_fraud,
        "fraud_pattern": fraud_pattern,
        "timestamp": random_date(90, 0),
        "status": "completed"
    }


# ============================================================
# 1. 正当な顧客データの生成
# ============================================================
print("正当な顧客データを生成中...")

legit_customer_ids = []
legit_account_ids = []

for i in range(NUM_LEGIT_CUSTOMERS):
    cid = f"C{i+1:04d}"
    fn = random.choice(FIRST_NAMES)
    ln = random.choice(LAST_NAMES)

    customer = create_customer(cid, fn, ln, is_fraud=False)
    customers.append(customer)
    legit_customer_ids.append(cid)

    # 各顧客に1-2口座
    for j in range(random.randint(1, 2)):
        aid = f"A{cid}_{j+1}"
        account = create_account(aid, cid)
        accounts.append(account)
        legit_account_ids.append(aid)

    # 連絡先情報（各顧客固有）
    phone = {"id": f"PH_{cid}", "number": random_phone()}
    phones.append(phone)
    relationships.append({
        "from": cid, "to": phone["id"],
        "type": "HAS_PHONE", "from_label": "Customer", "to_label": "Phone"
    })

    addr = {"id": f"AD_{cid}", "address": random_address()}
    addresses.append(addr)
    relationships.append({
        "from": cid, "to": addr["id"],
        "type": "HAS_ADDRESS", "from_label": "Customer", "to_label": "Address"
    })

    email_addr = {"id": f"EM_{cid}", "email": random_email(fn)}
    emails.append(email_addr)
    relationships.append({
        "from": cid, "to": email_addr["id"],
        "type": "HAS_EMAIL", "from_label": "Customer", "to_label": "Email"
    })


# 正当な取引
print("正当な取引を生成中...")
for _ in range(NUM_LEGIT_TRANSACTIONS):
    from_acc = random.choice(legit_account_ids)
    to_acc = random.choice(legit_account_ids)
    while to_acc == from_acc:
        to_acc = random.choice(legit_account_ids)

    amount = round(random.lognormvariate(10, 1.5), 0)
    amount = min(amount, 1000000)  # 上限100万円

    tx = create_transaction(from_acc, to_acc, amount,
                            tx_type="transfer", is_fraud=False)
    transactions.append(tx)


# ============================================================
# 2. 詐欺リング（Fraud Ring）の生成
# ============================================================
print("詐欺リングデータを生成中...")

# 共有される連絡先情報（リングの特徴）
shared_phones = [
    {"id": "PH_SHARED_1", "number": "090-1111-2222"},
    {"id": "PH_SHARED_2", "number": "080-3333-4444"},
]
shared_addresses = [
    {"id": "AD_SHARED_1", "address": "東京都新宿区歌舞伎町1-1-1"},
    {"id": "AD_SHARED_2", "address": "東京都渋谷区道玄坂2-2-2"},
]
phones.extend(shared_phones)
addresses.extend(shared_addresses)

fraud_ring_customer_ids = []
fraud_ring_account_ids = []

for i in range(NUM_FRAUD_RING_MEMBERS):
    cid = f"FR{i+1:04d}"
    fn = random.choice(FIRST_NAMES)
    ln = random.choice(LAST_NAMES)

    customer = create_customer(cid, fn, ln, is_fraud=True,
                               fraud_type="fraud_ring")
    customers.append(customer)
    fraud_ring_customer_ids.append(cid)

    # 口座（クレジットカード + 無担保ローン）
    for j, atype in enumerate(["普通", "クレジット"]):
        aid = f"A{cid}_{j+1}"
        account = create_account(aid, cid,
                                 balance=round(random.uniform(500000, 3000000), 0))
        account["account_type"] = atype
        accounts.append(account)
        fraud_ring_account_ids.append(aid)

    # 連絡先情報の共有パターン
    # 各メンバーは共有電話番号のうち1-2個を使用
    for sp in random.sample(shared_phones, k=random.randint(1, 2)):
        relationships.append({
            "from": cid, "to": sp["id"],
            "type": "HAS_PHONE", "from_label": "Customer", "to_label": "Phone"
        })

    # 一部は共有住所を使用
    if random.random() < 0.6:
        sa = random.choice(shared_addresses)
        relationships.append({
            "from": cid, "to": sa["id"],
            "type": "HAS_ADDRESS", "from_label": "Customer", "to_label": "Address"
        })
    else:
        addr = {"id": f"AD_{cid}", "address": random_address()}
        addresses.append(addr)
        relationships.append({
            "from": cid, "to": addr["id"],
            "type": "HAS_ADDRESS", "from_label": "Customer", "to_label": "Address"
        })

    # 個別のメールも持つ
    email_addr = {"id": f"EM_{cid}", "email": random_email(fn)}
    emails.append(email_addr)
    relationships.append({
        "from": cid, "to": email_addr["id"],
        "type": "HAS_EMAIL", "from_label": "Customer", "to_label": "Email"
    })


# 詐欺リング内の取引（メンバー間で頻繁に送金）
for _ in range(30):
    from_acc = random.choice(fraud_ring_account_ids)
    to_acc = random.choice(fraud_ring_account_ids)
    while to_acc == from_acc:
        to_acc = random.choice(fraud_ring_account_ids)

    amount = round(random.uniform(100000, 2000000), 0)
    tx = create_transaction(from_acc, to_acc, amount,
                            is_fraud=True, fraud_pattern="fraud_ring")
    transactions.append(tx)

# バストアウト（信用枠を使い切る）
for aid in fraud_ring_account_ids:
    if random.random() < 0.4:
        # 外部口座への大口送金
        to_acc = random.choice(legit_account_ids)
        amount = round(random.uniform(1000000, 5000000), 0)
        tx = create_transaction(aid, to_acc, amount,
                                is_fraud=True, fraud_pattern="bust_out")
        tx["timestamp"] = random_date(7, 0)  # 直近7日以内
        transactions.append(tx)


# ============================================================
# 3. マネーロンダリングチェーンの生成
# ============================================================
print("マネーロンダリングチェーンデータを生成中...")

laundering_customer_ids = []
laundering_account_ids = []

for i in range(NUM_LAUNDERING_NODES):
    cid = f"ML{i+1:04d}"
    fn = random.choice(FIRST_NAMES)
    ln = random.choice(LAST_NAMES)

    customer = create_customer(cid, fn, ln, is_fraud=True,
                               fraud_type="money_laundering")
    customers.append(customer)
    laundering_customer_ids.append(cid)

    aid = f"A{cid}_1"
    account = create_account(aid, cid)
    accounts.append(account)
    laundering_account_ids.append(aid)

    # 連絡先（個別）
    phone = {"id": f"PH_{cid}", "number": random_phone()}
    phones.append(phone)
    relationships.append({
        "from": cid, "to": phone["id"],
        "type": "HAS_PHONE", "from_label": "Customer", "to_label": "Phone"
    })

    addr = {"id": f"AD_{cid}", "address": random_address()}
    addresses.append(addr)
    relationships.append({
        "from": cid, "to": addr["id"],
        "type": "HAS_ADDRESS", "from_label": "Customer", "to_label": "Address"
    })

# チェーン送金パターン（A→B→C→D→E→F、金額を少しずつ減らす）
base_amount = 5000000
for i in range(len(laundering_account_ids) - 1):
    amount = base_amount * (0.95 ** i)  # 各段階で5%減少（手数料・目くらまし）
    # 短期間内に連続送金
    tx = create_transaction(
        laundering_account_ids[i],
        laundering_account_ids[i + 1],
        amount,
        is_fraud=True,
        fraud_pattern="layering"
    )
    tx["timestamp"] = random_date(14, 0)
    transactions.append(tx)

# スマーフィング（分割送金）- 1つの大口送金を複数の小口に分割
source_acc = laundering_account_ids[0]
for _ in range(8):
    target = random.choice(laundering_account_ids[1:])
    amount = round(random.uniform(80000, 95000), 0)  # 10万円未満に分割
    tx = create_transaction(source_acc, target, amount,
                            is_fraud=True, fraud_pattern="structuring")
    tx["timestamp"] = random_date(7, 0)
    transactions.append(tx)


# ============================================================
# 4. 循環送金パターンの生成
# ============================================================
print("循環送金パターンを生成中...")

# 正当な顧客の一部を巻き込んだ循環パターン
circular_accounts = random.sample(legit_account_ids, 4)
circular_amount = 800000

for i in range(len(circular_accounts)):
    from_acc = circular_accounts[i]
    to_acc = circular_accounts[(i + 1) % len(circular_accounts)]
    tx = create_transaction(from_acc, to_acc, circular_amount,
                            is_fraud=True, fraud_pattern="circular")
    tx["timestamp"] = random_date(3, 0)
    transactions.append(tx)


# ============================================================
# 5. ファンアウトパターンの生成
# ============================================================
print("ファンアウトパターンを生成中...")

fan_source = fraud_ring_account_ids[0]
for _ in range(12):
    target = random.choice(legit_account_ids + laundering_account_ids)
    amount = round(random.uniform(50000, 200000), 0)
    tx = create_transaction(fan_source, target, amount,
                            is_fraud=True, fraud_pattern="fan_out")
    tx["timestamp"] = random_date(5, 0)
    transactions.append(tx)


# ============================================================
# データの保存
# ============================================================
output_dir = Path(__file__).parent.parent / "data"
output_dir.mkdir(exist_ok=True)

data = {
    "customers": customers,
    "accounts": accounts,
    "transactions": transactions,
    "phones": phones,
    "addresses": addresses,
    "emails": emails,
    "relationships": relationships
}

output_path = output_dir / "sample_data.json"
with open(output_path, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

# 統計表示
print(f"\n{'='*60}")
print(f"サンプルデータ生成完了")
print(f"{'='*60}")
print(f"顧客数:        {len(customers)}")
print(f"  - 正当:      {sum(1 for c in customers if not c['is_fraud'])}")
print(f"  - 詐欺リング: {sum(1 for c in customers if c.get('fraud_type') == 'fraud_ring')}")
print(f"  - 資金洗浄:   {sum(1 for c in customers if c.get('fraud_type') == 'money_laundering')}")
print(f"口座数:        {len(accounts)}")
print(f"取引数:        {len(transactions)}")
print(f"  - 正当:      {sum(1 for t in transactions if not t['is_fraud'])}")
print(f"  - 不正:      {sum(1 for t in transactions if t['is_fraud'])}")
print(f"電話番号:      {len(phones)}")
print(f"住所:          {len(addresses)}")
print(f"メール:        {len(emails)}")
print(f"関係性:        {len(relationships)}")
print(f"\n出力: {output_path}")
