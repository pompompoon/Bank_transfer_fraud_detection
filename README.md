# 銀行送金ネットワーク不正検知システム

Neo4j グラフデータベースとグラフマイニング手法を活用した銀行送金ネットワークの不正検知システム。

## 概要

本システムは、以下の不正パターンを検出します：

| パターン | 説明 | 検出手法 |
|---------|------|---------|
| **詐欺リング** (Fraud Ring) | 複数人が連絡先を共有し架空IDで口座開設 | エンティティリンク分析 |
| **マネーロンダリング** (Layering) | 多段階の送金チェーンによる資金洗浄 | 可変長パス探索 |
| **ファンアウト** (Fan-out) | 1口座から多数の口座への分散送金 | アウト次数分析 |
| **循環送金** (Circular) | リング状の資金循環 | サイクル検出 |
| **スマーフィング** (Structuring) | 報告閾値以下への送金分割 | 時系列異常検出 |

## アーキテクチャ

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────────┐
│  サンプルデータ    │───▶│   Neo4j Graph DB  │───▶│  不正検知エンジン     │
│  generate_       │    │  - Customer       │    │  - リング検出         │
│  sample_data.py  │    │  - Account        │    │  - DOS計算           │
│                  │    │  - Transaction    │    │  - コミュニティ検出    │
│  (JSON出力)      │    │  - Phone/Address  │    │  - 中心性分析         │
└─────────────────┘    └──────────────────┘    └─────────────────────┘
```

## データモデル

```
(:Customer)-[:OWNS]->(:Account)
(:Customer)-[:HAS_PHONE]->(:Phone)
(:Customer)-[:HAS_ADDRESS]->(:Address)
(:Customer)-[:HAS_EMAIL]->(:Email)
(:Account)-[:SENT {amount, timestamp}]->(:Account)
```

## セットアップ

### 前提条件

- Python 3.9+
- Neo4j 5.x（GDS プラグイン推奨）

### インストール

```bash
pip install neo4j networkx matplotlib numpy

# Neo4jの起動（Docker使用の場合）
docker run -d \
  --name neo4j-fraud \
  -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/password \
  -e NEO4J_PLUGINS='["graph-data-science"]' \
  neo4j:5-community
```

### 実行

```bash
# 1. サンプルデータ生成
python scripts/generate_sample_data.py

# 2. Neo4jにロード＆不正検知実行
export NEO4J_PASSWORD=password
python scripts/load_to_neo4j.py

# 3. スタンドアロン分析（Neo4j不要）
python scripts/analyze_standalone.py
```
##結果

<img width="622" height="444" alt="image" src="https://github.com/user-attachments/assets/c80b566f-5adf-4d37-9652-026120488713" />
<img width="539" height="442" alt="image" src="https://github.com/user-attachments/assets/ce1f85df-56f9-4f50-9f8a-693b70357971" />


## 不正検知アルゴリズム

### DOS (Degree of Suspicion)

教科書の監視塔手法に基づく疑惑度スコア：

1. 4つの中心性指標（次数・媒介・近接・固有ベクトル）を計算
2. 否定的結果スコア（犯罪の重大度）を付与
3. 近傍ノードからの伝播を加味してDOSを算出
4. 正規化後、リスクレベルに分類

```
DOS_k = (1/degree_k) × Σ w(n, n_j) × DOS_normalized_j
```

| DOS値 | リスク分類 |
|-------|----------|
| DOS = 0 | リスクなし |
| 0 < DOS ≤ 0.10 | 低リスク |
| 0.10 < DOS ≤ 0.30 | 中リスク |
| DOS > 0.30 | 高リスク |

### Cypherクエリ例

```cypher
-- 詐欺リング検出
MATCH (c:Customer)-[]->(contact)
WHERE contact:Phone OR contact:Address
WITH contact, collect(c) AS customers
WHERE size(customers) > 1
RETURN [c IN customers | c.full_name] AS ring,
       size(customers) AS ring_size
ORDER BY ring_size DESC;
```

## ファイル構成

```
bank-fraud-detection/
├── README.md
├── data/
│   └── sample_data.json        # 生成されたサンプルデータ
├── scripts/
│   ├── generate_sample_data.py # データ生成
│   ├── load_to_neo4j.py        # Neo4jロード＆検知
│   └── analyze_standalone.py   # NetworkX版分析
├── cypher/
│   ├── 01_schema.cypher        # スキーマ定義
│   └── 02_fraud_detection.cypher # 検出クエリ集
└── output/
    ├── fraud_detection_analysis.png
    └── fraud_ring_detail.png
```

## 参考資料

- Neo4j Graph Gist: Bank Fraud Detection (Kenny Bastani)
- グラフアルゴリズム 第5章 ケーススタディ：不正分析
- Neo4j Graph Data Science Library
