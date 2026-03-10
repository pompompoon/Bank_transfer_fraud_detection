"""
Neo4j データロード & 不正検知実行スクリプト
==========================================
生成されたサンプルデータをNeo4jに投入し、
各種不正検知アルゴリズムを実行する。

前提条件:
  - Neo4j が localhost:7687 で起動していること
  - Neo4j GDS (Graph Data Science) プラグインがインストール済みであること
  - pip install neo4j

使い方:
  1. python scripts/generate_sample_data.py  (データ生成)
  2. python scripts/load_to_neo4j.py         (このスクリプト)
"""

import json
import os
from pathlib import Path
from neo4j import GraphDatabase

# ============================================================
# 接続設定
# ============================================================
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "unko1234")

DATA_PATH = Path(__file__).parent.parent / "data" / "sample_data.json"


class BankFraudGraphLoader:
    """Neo4jにサンプルデータをロードするクラス"""

    def __init__(self, uri, user, password):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        print(f"Neo4j接続: {uri}")

    def close(self):
        self.driver.close()

    def run_query(self, query, parameters=None):
        with self.driver.session() as session:
            result = session.run(query, parameters or {})
            return [record.data() for record in result]

    def clear_database(self):
        """既存データを全削除"""
        print("既存データを削除中...")
        self.run_query("MATCH (n) DETACH DELETE n")
        print("  完了")

    def create_constraints(self):
        """制約・インデックス作成"""
        print("制約・インデックスを作成中...")
        constraints = [
            "CREATE CONSTRAINT customer_id IF NOT EXISTS FOR (c:Customer) REQUIRE c.id IS UNIQUE",
            "CREATE CONSTRAINT account_id IF NOT EXISTS FOR (a:Account) REQUIRE a.id IS UNIQUE",
            "CREATE CONSTRAINT transaction_id IF NOT EXISTS FOR (t:Transaction) REQUIRE t.id IS UNIQUE",
            "CREATE CONSTRAINT phone_id IF NOT EXISTS FOR (p:Phone) REQUIRE p.id IS UNIQUE",
            "CREATE CONSTRAINT address_id IF NOT EXISTS FOR (a:Address) REQUIRE a.id IS UNIQUE",
            "CREATE CONSTRAINT email_id IF NOT EXISTS FOR (e:Email) REQUIRE e.id IS UNIQUE",
        ]
        for c in constraints:
            try:
                self.run_query(c)
            except Exception as e:
                pass  # 既に存在する場合はスキップ
        print("  完了")

    def load_customers(self, customers):
        """顧客ノードを作成"""
        print(f"顧客ノードをロード中... ({len(customers)}件)")
        query = """
        UNWIND $customers AS c
        CREATE (customer:Customer {
            id: c.id,
            first_name: c.first_name,
            last_name: c.last_name,
            full_name: c.full_name,
            is_fraud: c.is_fraud,
            fraud_type: coalesce(c.fraud_type, 'none'),
            created_at: c.created_at
        })
        """
        self.run_query(query, {"customers": customers})

        # 不正顧客にラベル追加
        self.run_query("""
            MATCH (c:Customer) WHERE c.is_fraud = true
            SET c:FraudSuspect
        """)
        print("  完了")

    def load_accounts(self, accounts):
        """口座ノードを作成し顧客と関連付け"""
        print(f"口座ノードをロード中... ({len(accounts)}件)")
        query = """
        UNWIND $accounts AS a
        CREATE (account:Account {
            id: a.id,
            bank: a.bank,
            account_type: a.account_type,
            balance: a.balance,
            credit_limit: a.credit_limit,
            opened_at: a.opened_at,
            status: a.status
        })
        WITH account, a
        MATCH (c:Customer {id: a.customer_id})
        CREATE (c)-[:OWNS]->(account)
        """
        self.run_query(query, {"accounts": accounts})
        print("  完了")

    def load_contact_info(self, phones, addresses, emails):
        """連絡先情報ノードを作成"""
        print("連絡先情報をロード中...")

        if phones:
            self.run_query("""
                UNWIND $items AS item
                MERGE (p:Phone {id: item.id})
                SET p.number = item.number
            """, {"items": phones})

        if addresses:
            self.run_query("""
                UNWIND $items AS item
                MERGE (a:Address {id: item.id})
                SET a.address = item.address
            """, {"items": addresses})

        if emails:
            self.run_query("""
                UNWIND $items AS item
                MERGE (e:Email {id: item.id})
                SET e.email = item.email
            """, {"items": emails})

        print(f"  電話: {len(phones)}, 住所: {len(addresses)}, メール: {len(emails)}")

    def load_relationships(self, relationships):
        """連絡先リレーションシップを作成"""
        print(f"リレーションシップをロード中... ({len(relationships)}件)")

        # タイプ別にバッチ処理
        for rel_type in ["HAS_PHONE", "HAS_ADDRESS", "HAS_EMAIL"]:
            rels = [r for r in relationships if r["type"] == rel_type]
            if not rels:
                continue

            to_label = rels[0]["to_label"]
            query = f"""
                UNWIND $rels AS r
                MATCH (c:Customer {{id: r.from}})
                MATCH (target:{to_label} {{id: r.to}})
                CREATE (c)-[:{rel_type}]->(target)
            """
            self.run_query(query, {"rels": rels})

        print("  完了")

    def load_transactions(self, transactions):
        """送金トランザクションを作成"""
        print(f"取引データをロード中... ({len(transactions)}件)")

        # バッチサイズで分割
        batch_size = 100
        for i in range(0, len(transactions), batch_size):
            batch = transactions[i:i + batch_size]
            query = """
            UNWIND $txs AS tx
            MATCH (from_acc:Account {id: tx.from_account})
            MATCH (to_acc:Account {id: tx.to_account})
            CREATE (from_acc)-[t:SENT {
                id: tx.id,
                amount: tx.amount,
                type: tx.type,
                is_fraud: tx.is_fraud,
                fraud_pattern: coalesce(tx.fraud_pattern, 'none'),
                timestamp: datetime(tx.timestamp),
                status: tx.status
            }]->(to_acc)
            """
            self.run_query(query, {"txs": batch})

        print("  完了")


class FraudDetector:
    """不正検知アルゴリズムの実行"""

    def __init__(self, driver):
        self.driver = driver

    def run_query(self, query, parameters=None):
        with self.driver.session() as session:
            result = session.run(query, parameters or {})
            return [record.data() for record in result]

    def detect_fraud_rings(self):
        """Q1: 連絡先共有による詐欺リング検出"""
        print("\n" + "=" * 60)
        print("【Q1】詐欺リング検出 - 連絡先共有パターン")
        print("=" * 60)

        query = """
        MATCH (c:Customer)-[]->(contact)
        WHERE contact:Phone OR contact:Address
        WITH contact, labels(contact) AS contactType, collect(c) AS customers
        WHERE size(customers) > 1
        RETURN
            [c IN customers | c.full_name + ' (' + c.id + ')'] AS ring_members,
            contactType[0] AS shared_type,
            CASE
                WHEN contact:Phone THEN contact.number
                WHEN contact:Address THEN contact.address
            END AS shared_value,
            size(customers) AS ring_size
        ORDER BY ring_size DESC
        """
        results = self.run_query(query)
        for r in results:
            print(f"\n  リングサイズ: {r['ring_size']}")
            print(f"  共有情報タイプ: {r['shared_type']}")
            print(f"  共有値: {r['shared_value']}")
            print(f"  メンバー: {', '.join(r['ring_members'])}")
        return results

    def assess_financial_risk(self):
        """Q2: 詐欺リングの財務リスク評価"""
        print("\n" + "=" * 60)
        print("【Q2】詐欺リング財務リスク評価")
        print("=" * 60)

        query = """
        MATCH (c:Customer)-[]->(contact)
        WHERE contact:Phone OR contact:Address
        WITH contact, collect(DISTINCT c) AS members
        WHERE size(members) > 1
        UNWIND members AS member
        MATCH (member)-[:OWNS]->(a:Account)
        WITH contact, members,
             sum(a.balance) AS total_balance,
             sum(a.credit_limit) AS total_credit
        RETURN
            [m IN members | m.full_name] AS ring,
            size(members) AS size,
            round(total_balance) AS exposure,
            round(total_credit) AS max_risk,
            labels(contact)[0] AS link_type
        ORDER BY max_risk DESC
        LIMIT 10
        """
        results = self.run_query(query)
        for r in results:
            print(f"\n  リング: {r['ring']}")
            print(f"  サイズ: {r['size']}")
            print(f"  現在のエクスポージャー: ¥{r['exposure']:,.0f}")
            print(f"  最大リスク（信用枠合計）: ¥{r['max_risk']:,.0f}")
        return results

    def detect_fan_out(self):
        """Q5: ファンアウト検出"""
        print("\n" + "=" * 60)
        print("【Q5】ファンアウト検出（短期間の多数口座送金）")
        print("=" * 60)

        query = """
        MATCH (source:Account)-[t:SENT]->(target:Account)
        WITH source,
             count(DISTINCT target) AS num_targets,
             sum(t.amount) AS total_sent,
             collect(DISTINCT target.id)[..5] AS sample_targets
        WHERE num_targets >= 3
        RETURN
            source.id AS source_account,
            num_targets,
            round(total_sent) AS total_amount,
            sample_targets
        ORDER BY num_targets DESC
        LIMIT 10
        """
        results = self.run_query(query)
        for r in results:
            print(f"\n  送金元: {r['source_account']}")
            print(f"  送金先数: {r['num_targets']}")
            print(f"  合計金額: ¥{r['total_amount']:,.0f}")
            print(f"  送金先サンプル: {r['sample_targets']}")
        return results

    def calculate_dos(self):
        """Q7: DOS（疑惑度）計算 - 教科書手法の実装"""
        print("\n" + "=" * 60)
        print("【Q7】DOS (Degree of Suspicion) 計算")
        print("=" * 60)

        # ステップ1: 否定的結果スコアの付与
        self.run_query("""
            MATCH (c:Customer)
            SET c.negative_score = CASE
                WHEN c.fraud_type = 'money_laundering' THEN 10
                WHEN c.fraud_type = 'fraud_ring' THEN 8
                ELSE 0
            END
        """)

        # ステップ2: 中心性指標の計算（GDSなしの簡易版）
        self.run_query("""
            MATCH (c:Customer)-[:OWNS]->(a:Account)
            OPTIONAL MATCH (a)-[t:SENT]-()
            WITH c, count(t) AS degree
            SET c.degree_centrality = degree
        """)

        # ステップ3: DOS計算
        self.run_query("""
            MATCH (c:Customer)-[:OWNS]->(a:Account)
            OPTIONAL MATCH (a)-[:SENT]->(:Account)<-[:OWNS]-(neighbor:Customer)
            WITH c,
                 collect(DISTINCT neighbor) AS neighbors,
                 c.degree_centrality AS dc
            WITH c, neighbors, dc,
                 CASE WHEN size(neighbors) = 0 THEN 0
                 ELSE reduce(
                     total = 0.0,
                     n IN neighbors |
                     total + n.negative_score
                 ) / size(neighbors)
                 END AS dos_raw
            SET c.dos = round(dos_raw * 100) / 100
        """)

        # ステップ4: 正規化
        max_dos = self.run_query("MATCH (c:Customer) RETURN max(c.dos) AS max_dos")[0]["max_dos"]
        if max_dos and max_dos > 0:
            self.run_query("""
                MATCH (c:Customer)
                SET c.dos_normalized = round(c.dos / $max_dos * 100) / 100
            """, {"max_dos": max_dos})

        # 結果表示
        query = """
        MATCH (c:Customer)
        WHERE c.dos > 0
        RETURN
            c.full_name AS name,
            c.id AS id,
            c.fraud_type AS fraud_type,
            c.dos AS dos,
            c.dos_normalized AS dos_normalized,
            c.degree_centrality AS degree,
            CASE
                WHEN c.dos_normalized > 0.3 THEN '高リスク'
                WHEN c.dos_normalized > 0.1 THEN '中リスク'
                WHEN c.dos_normalized > 0 THEN '低リスク'
                ELSE 'リスクなし'
            END AS risk_level
        ORDER BY c.dos DESC
        LIMIT 20
        """
        results = self.run_query(query)

        print(f"\n  {'名前':<15} {'ID':<10} {'DOS':>6} {'正規化DOS':>10} {'次数':>6} {'リスク'}")
        print(f"  {'-'*70}")
        for r in results:
            print(f"  {r['name']:<15} {r['id']:<10} {r['dos']:>6.2f} "
                  f"{r.get('dos_normalized', 0):>10.2f} {r['degree']:>6} {r['risk_level']}")
        return results

    def detect_circular_transfers(self):
        """Q4: 循環送金検出"""
        print("\n" + "=" * 60)
        print("【Q4】循環送金パターン検出")
        print("=" * 60)

        query = """
        MATCH path = (a:Account)-[:SENT*3..6]->(a)
        WITH path,
             [r IN relationships(path) | r.amount] AS amounts,
             [n IN nodes(path) | n.id] AS chain,
             length(path) AS cycle_len
        RETURN DISTINCT
            chain,
            cycle_len,
            amounts,
            reduce(s = 0.0, amt IN amounts | s + amt) AS total
        ORDER BY total DESC
        LIMIT 5
        """
        results = self.run_query(query)
        for r in results:
            print(f"\n  サイクル長: {r['cycle_len']}")
            print(f"  口座チェーン: {' → '.join(r['chain'])}")
            print(f"  金額: {r['amounts']}")
            print(f"  循環合計: ¥{r['total']:,.0f}")
        return results

    def generate_risk_report(self):
        """統合リスクレポート"""
        print("\n" + "=" * 60)
        print("【統合リスクレポート】")
        print("=" * 60)

        query = """
        MATCH (c:Customer)-[:OWNS]->(a:Account)
        OPTIONAL MATCH (a)-[t:SENT]->(target:Account)
        WITH c, a,
             count(t) AS tx_out,
             coalesce(sum(t.amount), 0) AS total_sent
        OPTIONAL MATCH (source:Account)-[t2:SENT]->(a)
        WITH c, a, tx_out, total_sent,
             count(t2) AS tx_in,
             coalesce(sum(t2.amount), 0) AS total_received
        WHERE c.dos > 0 OR tx_out > 5 OR total_sent > 1000000
        RETURN
            c.full_name AS name,
            c.id AS customer_id,
            a.id AS account_id,
            c.fraud_type AS known_type,
            coalesce(c.dos, 0) AS dos,
            tx_out AS outgoing_tx,
            round(total_sent) AS total_sent,
            tx_in AS incoming_tx,
            round(total_received) AS total_received,
            round(total_sent - total_received) AS net_flow
        ORDER BY dos DESC, total_sent DESC
        LIMIT 30
        """
        results = self.run_query(query)

        print(f"\n  {'名前':<12} {'口座':>14} {'DOS':>6} "
              f"{'出金件数':>8} {'出金額':>14} {'入金額':>14} {'純流出':>14}")
        print(f"  {'-'*90}")
        for r in results:
            print(f"  {r['name']:<12} {r['account_id']:>14} {r['dos']:>6.2f} "
                  f"{r['outgoing_tx']:>8} ¥{r['total_sent']:>12,.0f} "
                  f"¥{r['total_received']:>12,.0f} ¥{r['net_flow']:>12,.0f}")
        return results

    def run_gds_community_detection(self):
        """GDSプラグインを使用したコミュニティ検出（利用可能な場合）"""
        print("\n" + "=" * 60)
        print("【コミュニティ検出】(GDS プラグイン使用)")
        print("=" * 60)

        try:
            # グラフ投影
            self.run_query("""
                CALL gds.graph.project(
                    'tx-network',
                    'Account',
                    {SENT: {properties: ['amount'], orientation: 'NATURAL'}}
                )
            """)

            # Louvain コミュニティ検出
            self.run_query("""
                CALL gds.louvain.write('tx-network', {
                    writeProperty: 'community_id'
                })
            """)

            # PageRank
            self.run_query("""
                CALL gds.pageRank.write('tx-network', {
                    writeProperty: 'pagerank',
                    dampingFactor: 0.85
                })
            """)

            # コミュニティ別の不正率
            results = self.run_query("""
                MATCH (a:Account)<-[:OWNS]-(c:Customer)
                WITH a.community_id AS community,
                     count(*) AS size,
                     sum(CASE WHEN c.is_fraud THEN 1 ELSE 0 END) AS fraud_count,
                     avg(a.pagerank) AS avg_pagerank
                WHERE size > 1
                RETURN community, size, fraud_count,
                       round(toFloat(fraud_count) / size * 100, 1) AS fraud_pct,
                       round(avg_pagerank, 4) AS avg_pagerank
                ORDER BY fraud_pct DESC
            """)

            for r in results:
                status = "⚠️ 要注意" if r['fraud_pct'] > 30 else "✓ 正常"
                print(f"  コミュニティ {r['community']}: "
                      f"サイズ={r['size']}, 不正率={r['fraud_pct']}%, "
                      f"PageRank平均={r['avg_pagerank']} {status}")

            # クリーンアップ
            self.run_query("CALL gds.graph.drop('tx-network', false)")
            return results

        except Exception as e:
            print(f"  GDS未対応またはエラー: {e}")
            print("  → GDSなしの基本的な分析で代替します")
            return None


# ============================================================
# メイン実行
# ============================================================
def main():
    # データ読み込み
    print(f"サンプルデータを読み込み中: {DATA_PATH}")
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Neo4j接続
    loader = BankFraudGraphLoader(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)

    try:
        # データロード
        loader.clear_database()
        loader.create_constraints()
        loader.load_customers(data["customers"])
        loader.load_accounts(data["accounts"])
        loader.load_contact_info(data["phones"], data["addresses"], data["emails"])
        loader.load_relationships(data["relationships"])
        loader.load_transactions(data["transactions"])

        # 統計確認
        stats = loader.run_query("""
            MATCH (n)
            RETURN labels(n)[0] AS label, count(n) AS count
            ORDER BY count DESC
        """)
        print("\n--- グラフ統計 ---")
        for s in stats:
            print(f"  {s['label']}: {s['count']}")

        rel_stats = loader.run_query("""
            MATCH ()-[r]->()
            RETURN type(r) AS type, count(r) AS count
            ORDER BY count DESC
        """)
        for s in rel_stats:
            print(f"  [{s['type']}]: {s['count']}")

        # 不正検知実行
        detector = FraudDetector(loader.driver)
        detector.detect_fraud_rings()
        detector.assess_financial_risk()
        detector.detect_fan_out()
        detector.calculate_dos()
        detector.detect_circular_transfers()
        detector.generate_risk_report()
        detector.run_gds_community_detection()

        print("\n" + "=" * 60)
        print("全ての不正検知分析が完了しました")
        print("=" * 60)

    finally:
        loader.close()


if __name__ == "__main__":
    main()
