"""
NetworkX ベース不正検知分析（Neo4j不要のスタンドアロン版）
========================================================
Neo4j環境がなくても分析・可視化を実行できるスクリプト。
教科書のDOS手法とNeo4jグラフギストの概念を統合実装。

出力:
  - 送金ネットワーク可視化
  - 詐欺リング検出結果
  - DOS (Degree of Suspicion) 計算結果
  - 中心性指標分析
  - コミュニティ検出
"""

import json
import sys
from pathlib import Path
from collections import defaultdict

import networkx as nx
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib import rcParams
import numpy as np

# 日本語フォント設定
rcParams['font.family'] = 'DejaVu Sans'

DATA_PATH = Path(__file__).parent.parent / "data" / "sample_data.json"
OUTPUT_DIR = Path(__file__).parent.parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)


def load_data():
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# ============================================================
# 1. グラフ構築
# ============================================================
def build_transaction_graph(data):
    """送金ネットワークグラフを構築"""
    G = nx.DiGraph()

    # 口座ノード
    customer_map = {c["id"]: c for c in data["customers"]}
    account_to_customer = {}

    for acc in data["accounts"]:
        cust = customer_map.get(acc["customer_id"], {})
        G.add_node(acc["id"], **{
            "type": "account",
            "customer_id": acc["customer_id"],
            "customer_name": cust.get("full_name", ""),
            "is_fraud": cust.get("is_fraud", False),
            "fraud_type": cust.get("fraud_type", "none"),
            "balance": acc["balance"],
            "credit_limit": acc["credit_limit"],
            "bank": acc["bank"],
        })
        account_to_customer[acc["id"]] = acc["customer_id"]

    # 送金エッジ
    for tx in data["transactions"]:
        if G.has_node(tx["from_account"]) and G.has_node(tx["to_account"]):
            if G.has_edge(tx["from_account"], tx["to_account"]):
                # 既存エッジに加算
                G[tx["from_account"]][tx["to_account"]]["weight"] += tx["amount"]
                G[tx["from_account"]][tx["to_account"]]["count"] += 1
            else:
                G.add_edge(tx["from_account"], tx["to_account"],
                           weight=tx["amount"], count=1,
                           is_fraud=tx["is_fraud"],
                           fraud_pattern=tx.get("fraud_pattern", "none"))

    return G, account_to_customer


def build_contact_graph(data):
    """連絡先共有ネットワーク（顧客間の二部グラフ）"""
    G = nx.Graph()

    for c in data["customers"]:
        G.add_node(c["id"], **{
            "type": "customer",
            "name": c["full_name"],
            "is_fraud": c["is_fraud"],
            "fraud_type": c.get("fraud_type", "none"),
        })

    for rel in data["relationships"]:
        contact_id = rel["to"]
        G.add_node(contact_id, type=rel["to_label"].lower())
        G.add_edge(rel["from"], contact_id, rel_type=rel["type"])

    return G


# ============================================================
# 2. 詐欺リング検出
# ============================================================
def detect_fraud_rings(contact_graph, data):
    """連絡先情報の共有パターンから詐欺リングを検出"""
    print("\n" + "=" * 60)
    print("【1】詐欺リング検出 - 連絡先共有パターン")
    print("=" * 60)

    # 連絡先ノードを経由して繋がる顧客を検出
    contact_types = {"phone", "address", "email"}
    rings = []

    for node in contact_graph.nodes():
        node_data = contact_graph.nodes[node]
        if node_data.get("type") in contact_types:
            # この連絡先に接続する顧客
            neighbors = [n for n in contact_graph.neighbors(node)
                         if contact_graph.nodes[n].get("type") == "customer"]
            if len(neighbors) > 1:
                rings.append({
                    "contact_id": node,
                    "contact_type": node_data["type"],
                    "members": neighbors,
                    "size": len(neighbors),
                    "member_names": [contact_graph.nodes[n]["name"] for n in neighbors],
                })

    # サイズ順にソート
    rings.sort(key=lambda x: x["size"], reverse=True)

    for ring in rings:
        print(f"\n  共有タイプ: {ring['contact_type']}")
        print(f"  リングサイズ: {ring['size']}")
        print(f"  メンバー: {', '.join(ring['member_names'])}")

    return rings


# ============================================================
# 3. DOS (Degree of Suspicion) 計算
# ============================================================
def calculate_dos(tx_graph, data):
    """
    教科書の手法に基づくDOS計算:
    1. 中心性指標（次数・媒介・近接・固有ベクトル）の平均
    2. 否定的結果スコアの掛け合わせ
    3. 正規化
    """
    print("\n" + "=" * 60)
    print("【2】DOS (Degree of Suspicion) 計算")
    print("=" * 60)

    # 無向版で中心性を計算
    G_undirected = tx_graph.to_undirected()

    # 連結成分ごとに中心性を計算
    centrality_metrics = {}

    # 次数中心性
    dc = nx.degree_centrality(G_undirected)
    # 媒介中心性
    bc = nx.betweenness_centrality(G_undirected)
    # 近接中心性
    cc = nx.closeness_centrality(G_undirected)
    # 固有ベクトル中心性（最大連結成分のみ）
    try:
        ec = nx.eigenvector_centrality(G_undirected, max_iter=500)
    except nx.PowerIterationFailedConvergence:
        ec = {n: 0 for n in G_undirected.nodes()}

    for node in tx_graph.nodes():
        centrality_metrics[node] = {
            "degree": dc.get(node, 0),
            "betweenness": bc.get(node, 0),
            "closeness": cc.get(node, 0),
            "eigenvector": ec.get(node, 0),
        }
        # 4指標の平均
        vals = list(centrality_metrics[node].values())
        centrality_metrics[node]["avg_centrality"] = np.mean(vals)

    # 否定的結果スコア
    negative_scores = {}
    for node in tx_graph.nodes():
        fraud_type = tx_graph.nodes[node].get("fraud_type", "none")
        if fraud_type == "money_laundering":
            negative_scores[node] = 10
        elif fraud_type == "fraud_ring":
            negative_scores[node] = 8
        elif fraud_type not in (None, "none", ""):
            negative_scores[node] = 5
        else:
            negative_scores[node] = 0

    # DOS = (中心性平均) × (否定的結果スコア)
    dos_raw = {}
    for node in tx_graph.nodes():
        avg_c = centrality_metrics[node]["avg_centrality"]
        neg_s = negative_scores[node]

        # 近傍からの伝播（教科書の式: 1/degree * Σ w(n,nj) * DOS_normalized_j）
        neighbors = list(tx_graph.successors(node)) + list(tx_graph.predecessors(node))
        neighbors = list(set(neighbors))

        if neighbors:
            neighbor_influence = sum(negative_scores.get(n, 0) for n in neighbors) / len(neighbors)
        else:
            neighbor_influence = 0

        # 自身のスコア + 近傍からの影響
        dos_raw[node] = avg_c * neg_s + (1 - avg_c) * neighbor_influence

    # 正規化
    max_dos = max(dos_raw.values()) if dos_raw else 1
    dos_normalized = {
        node: round(val / max_dos, 4) if max_dos > 0 else 0
        for node, val in dos_raw.items()
    }

    # リスク分類
    risk_classification = {}
    for node, dos_val in dos_normalized.items():
        if dos_val == 0:
            risk_classification[node] = "risk_none"
        elif dos_val <= 0.10:
            risk_classification[node] = "risk_low"
        elif dos_val <= 0.30:
            risk_classification[node] = "risk_medium"
        else:
            risk_classification[node] = "risk_high"

    # 結果表示（DOS > 0のノードのみ）
    results = []
    for node in sorted(dos_normalized, key=dos_normalized.get, reverse=True):
        if dos_normalized[node] > 0:
            nd = tx_graph.nodes[node]
            results.append({
                "account": node,
                "customer": nd.get("customer_name", ""),
                "is_fraud": nd.get("is_fraud", False),
                "dos": dos_raw[node],
                "dos_normalized": dos_normalized[node],
                "risk": risk_classification[node],
                "centrality": centrality_metrics[node],
            })

    print(f"\n  {'口座ID':<16} {'顧客名':<12} {'DOS':>8} {'正規化':>8} {'リスク':<12} {'実際'}")
    print(f"  {'-'*75}")
    for r in results[:20]:
        risk_label = {
            "risk_none": "なし", "risk_low": "低",
            "risk_medium": "中", "risk_high": "高"
        }[r["risk"]]
        actual = "不正" if r["is_fraud"] else "正当"
        print(f"  {r['account']:<16} {r['customer']:<12} "
              f"{r['dos']:>8.4f} {r['dos_normalized']:>8.4f} "
              f"{risk_label:<12} {actual}")

    return dos_normalized, centrality_metrics, risk_classification


# ============================================================
# 4. コミュニティ検出
# ============================================================
def detect_communities(tx_graph):
    """Louvainコミュニティ検出"""
    print("\n" + "=" * 60)
    print("【3】コミュニティ検出")
    print("=" * 60)

    G_undirected = tx_graph.to_undirected()

    try:
        from networkx.algorithms.community import louvain_communities
        communities = louvain_communities(G_undirected, seed=42)
    except ImportError:
        from networkx.algorithms.community import greedy_modularity_communities
        communities = greedy_modularity_communities(G_undirected)

    communities = [list(c) for c in communities]

    community_map = {}
    for i, comm in enumerate(communities):
        for node in comm:
            community_map[node] = i

    # コミュニティ別の不正率
    for i, comm in enumerate(communities):
        if len(comm) < 2:
            continue
        fraud_count = sum(1 for n in comm if tx_graph.nodes[n].get("is_fraud", False))
        fraud_pct = fraud_count / len(comm) * 100
        status = "⚠️  要注意" if fraud_pct > 30 else "正常"
        print(f"  コミュニティ {i}: サイズ={len(comm)}, "
              f"不正ノード={fraud_count}, 不正率={fraud_pct:.1f}% {status}")

    return communities, community_map


# ============================================================
# 5. 可視化
# ============================================================
def visualize_transaction_network(tx_graph, dos_normalized, community_map):
    """送金ネットワークの可視化"""
    print("\n可視化を生成中...")

    fig, axes = plt.subplots(2, 2, figsize=(24, 20))

    # --- (a) 全体ネットワーク: 不正/正当の色分け ---
    ax = axes[0, 0]
    pos = nx.spring_layout(tx_graph, k=0.8, iterations=50, seed=42)

    node_colors = []
    for node in tx_graph.nodes():
        if tx_graph.nodes[node].get("fraud_type") == "fraud_ring":
            node_colors.append("#e74c3c")   # 赤: 詐欺リング
        elif tx_graph.nodes[node].get("fraud_type") == "money_laundering":
            node_colors.append("#e67e22")   # オレンジ: 資金洗浄
        elif tx_graph.nodes[node].get("is_fraud"):
            node_colors.append("#f39c12")   # 黄: その他の不正
        else:
            node_colors.append("#3498db")   # 青: 正当

    edge_colors = ["#e74c3c" if tx_graph[u][v].get("is_fraud") else "#bdc3c7"
                   for u, v in tx_graph.edges()]
    edge_widths = [0.8 if tx_graph[u][v].get("is_fraud") else 0.3
                   for u, v in tx_graph.edges()]

    nx.draw_networkx_nodes(tx_graph, pos, ax=ax, node_color=node_colors,
                           node_size=60, alpha=0.8)
    nx.draw_networkx_edges(tx_graph, pos, ax=ax, edge_color=edge_colors,
                           width=edge_widths, alpha=0.4, arrows=True,
                           arrowsize=5)
    ax.set_title("(a) Transaction Network - Fraud Classification",
                 fontsize=14, fontweight="bold")

    legend_elements = [
        mpatches.Patch(color="#3498db", label="Legitimate"),
        mpatches.Patch(color="#e74c3c", label="Fraud Ring"),
        mpatches.Patch(color="#e67e22", label="Money Laundering"),
    ]
    ax.legend(handles=legend_elements, loc="upper left", fontsize=9)
    ax.axis("off")

    # --- (b) DOS ヒートマップ ---
    ax = axes[0, 1]
    dos_values = [dos_normalized.get(n, 0) for n in tx_graph.nodes()]
    max_dos = max(dos_values) if dos_values else 1

    node_colors_dos = plt.cm.YlOrRd([v / max_dos if max_dos > 0 else 0
                                      for v in dos_values])
    node_sizes_dos = [max(30, v * 500) for v in dos_values]

    nx.draw_networkx_nodes(tx_graph, pos, ax=ax, node_color=node_colors_dos,
                           node_size=node_sizes_dos, alpha=0.8)
    nx.draw_networkx_edges(tx_graph, pos, ax=ax, edge_color="#cccccc",
                           width=0.3, alpha=0.3, arrows=True, arrowsize=5)

    sm = plt.cm.ScalarMappable(cmap=plt.cm.YlOrRd,
                                norm=plt.Normalize(0, max_dos))
    sm.set_array([])
    plt.colorbar(sm, ax=ax, shrink=0.6, label="DOS (Degree of Suspicion)")
    ax.set_title("(b) Degree of Suspicion (DOS) Heatmap",
                 fontsize=14, fontweight="bold")
    ax.axis("off")

    # --- (c) コミュニティ検出結果 ---
    ax = axes[1, 0]
    num_communities = max(community_map.values()) + 1 if community_map else 1
    cmap = plt.cm.get_cmap("tab20", num_communities)

    comm_colors = [cmap(community_map.get(n, 0)) for n in tx_graph.nodes()]

    nx.draw_networkx_nodes(tx_graph, pos, ax=ax, node_color=comm_colors,
                           node_size=60, alpha=0.8)
    nx.draw_networkx_edges(tx_graph, pos, ax=ax, edge_color="#cccccc",
                           width=0.3, alpha=0.3, arrows=True, arrowsize=5)
    ax.set_title("(c) Community Detection (Louvain)",
                 fontsize=14, fontweight="bold")
    ax.axis("off")

    # --- (d) 中心性比較（サブグラフ: 上位ノード） ---
    ax = axes[1, 1]

    # 上位20ノードの中心性
    dc = nx.degree_centrality(tx_graph.to_undirected())
    bc = nx.betweenness_centrality(tx_graph.to_undirected())

    top_nodes = sorted(dc, key=dc.get, reverse=True)[:20]
    x = np.arange(len(top_nodes))
    width = 0.35

    dc_vals = [dc[n] for n in top_nodes]
    bc_vals = [bc[n] for n in top_nodes]

    bars1 = ax.bar(x - width/2, dc_vals, width, label="Degree", color="#3498db", alpha=0.8)
    bars2 = ax.bar(x + width/2, bc_vals, width, label="Betweenness", color="#e74c3c", alpha=0.8)

    # 不正ノードに★マーク
    for i, node in enumerate(top_nodes):
        if tx_graph.nodes[node].get("is_fraud"):
            ax.annotate("★", (x[i], max(dc_vals[i], bc_vals[i]) + 0.005),
                        ha="center", fontsize=10, color="red")

    ax.set_xlabel("Account Node (Top 20 by Degree)")
    ax.set_ylabel("Centrality Score")
    ax.set_title("(d) Centrality Analysis (★ = Fraud)",
                 fontsize=14, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels([n[:8] for n in top_nodes], rotation=45, ha="right", fontsize=7)
    ax.legend()

    plt.tight_layout()
    output_path = OUTPUT_DIR / "fraud_detection_analysis.png"
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  保存: {output_path}")
    return output_path


def visualize_fraud_ring_detail(contact_graph, data):
    """詐欺リングの詳細可視化"""
    fig, ax = plt.subplots(1, 1, figsize=(14, 10))

    # 不正顧客とその連絡先のサブグラフを抽出
    fraud_nodes = [c["id"] for c in data["customers"] if c["is_fraud"]]
    relevant_contacts = set()
    for node in fraud_nodes:
        if node in contact_graph:
            relevant_contacts.update(contact_graph.neighbors(node))

    subgraph_nodes = set(fraud_nodes) | relevant_contacts
    # 共有連絡先に接続する正当顧客も含める
    for contact in relevant_contacts:
        for neighbor in contact_graph.neighbors(contact):
            if contact_graph.nodes[neighbor].get("type") == "customer":
                subgraph_nodes.add(neighbor)

    sub = contact_graph.subgraph(subgraph_nodes)
    pos = nx.spring_layout(sub, k=1.5, iterations=100, seed=42)

    # ノードの色分け
    node_colors = []
    node_sizes = []
    for node in sub.nodes():
        ntype = sub.nodes[node].get("type", "")
        if ntype == "customer":
            if sub.nodes[node].get("is_fraud"):
                node_colors.append("#e74c3c")
                node_sizes.append(400)
            else:
                node_colors.append("#3498db")
                node_sizes.append(300)
        elif ntype == "phone":
            node_colors.append("#2ecc71")
            node_sizes.append(200)
        elif ntype == "address":
            node_colors.append("#9b59b6")
            node_sizes.append(200)
        else:
            node_colors.append("#95a5a6")
            node_sizes.append(150)

    nx.draw_networkx_nodes(sub, pos, ax=ax, node_color=node_colors,
                           node_size=node_sizes, alpha=0.85)
    nx.draw_networkx_edges(sub, pos, ax=ax, edge_color="#7f8c8d",
                           width=1.0, alpha=0.5)

    # ラベル
    labels = {}
    for node in sub.nodes():
        ntype = sub.nodes[node].get("type", "")
        if ntype == "customer":
            name = sub.nodes[node].get("name", node)
            labels[node] = f"{node}\n{name}"
        elif ntype == "phone":
            for p in data["phones"]:
                if p["id"] == node:
                    labels[node] = p["number"]
                    break
        elif ntype == "address":
            for a in data["addresses"]:
                if a["id"] == node:
                    addr = a["address"]
                    labels[node] = addr[:12] + "..."
                    break

    nx.draw_networkx_labels(sub, pos, labels=labels, ax=ax,
                            font_size=6, font_weight="bold")

    legend_elements = [
        mpatches.Patch(color="#e74c3c", label="Fraud Customer"),
        mpatches.Patch(color="#3498db", label="Legitimate Customer"),
        mpatches.Patch(color="#2ecc71", label="Phone"),
        mpatches.Patch(color="#9b59b6", label="Address"),
    ]
    ax.legend(handles=legend_elements, loc="upper left", fontsize=10)
    ax.set_title("Fraud Ring - Shared Contact Information Analysis",
                 fontsize=16, fontweight="bold")
    ax.axis("off")

    plt.tight_layout()
    output_path = OUTPUT_DIR / "fraud_ring_detail.png"
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  保存: {output_path}")
    return output_path


def generate_summary_report(data, dos_normalized, risk_classification, tx_graph):
    """分析サマリーレポート"""
    print("\n" + "=" * 60)
    print("【分析サマリー】")
    print("=" * 60)

    total_accounts = len(data["accounts"])
    total_tx = len(data["transactions"])
    fraud_tx = sum(1 for t in data["transactions"] if t["is_fraud"])

    high_risk = sum(1 for v in risk_classification.values() if v == "risk_high")
    medium_risk = sum(1 for v in risk_classification.values() if v == "risk_medium")
    low_risk = sum(1 for v in risk_classification.values() if v == "risk_low")

    # 検出精度（既知ラベルとの比較）
    tp = sum(1 for n in tx_graph.nodes()
             if risk_classification.get(n) in ("risk_high", "risk_medium")
             and tx_graph.nodes[n].get("is_fraud"))
    fp = sum(1 for n in tx_graph.nodes()
             if risk_classification.get(n) in ("risk_high", "risk_medium")
             and not tx_graph.nodes[n].get("is_fraud"))
    fn = sum(1 for n in tx_graph.nodes()
             if risk_classification.get(n) in ("risk_none", "risk_low")
             and tx_graph.nodes[n].get("is_fraud"))
    tn = sum(1 for n in tx_graph.nodes()
             if risk_classification.get(n) in ("risk_none", "risk_low")
             and not tx_graph.nodes[n].get("is_fraud"))

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0

    report = f"""
  データ概要:
    口座数:      {total_accounts}
    取引数:      {total_tx} (うち不正: {fraud_tx})

  DOS リスク分類:
    高リスク:    {high_risk} 口座
    中リスク:    {medium_risk} 口座
    低リスク:    {low_risk} 口座

  検出精度 (既知ラベルとの比較):
    True Positive:  {tp}
    False Positive: {fp}
    True Negative:  {tn}
    False Negative: {fn}
    Precision:      {precision:.3f}
    Recall:         {recall:.3f}
    F1-Score:       {f1:.3f}
"""
    print(report)
    return report


# ============================================================
# メイン実行
# ============================================================
def main():
    print("=" * 60)
    print("銀行送金ネットワーク不正検知分析")
    print("=" * 60)

    # データロード
    data = load_data()
    print(f"データ読み込み完了: {DATA_PATH}")
    print(f"  顧客: {len(data['customers'])}, 口座: {len(data['accounts'])}, "
          f"取引: {len(data['transactions'])}")

    # グラフ構築
    tx_graph, acc_to_cust = build_transaction_graph(data)
    contact_graph = build_contact_graph(data)
    print(f"  送金グラフ: ノード={tx_graph.number_of_nodes()}, "
          f"エッジ={tx_graph.number_of_edges()}")

    # 分析実行
    rings = detect_fraud_rings(contact_graph, data)
    dos_normalized, centrality, risk_class = calculate_dos(tx_graph, data)
    communities, comm_map = detect_communities(tx_graph)

    # 可視化
    viz_path1 = visualize_transaction_network(tx_graph, dos_normalized, comm_map)
    viz_path2 = visualize_fraud_ring_detail(contact_graph, data)

    # サマリー
    report = generate_summary_report(data, dos_normalized, risk_class, tx_graph)

    print(f"\n出力ファイル:")
    print(f"  {viz_path1}")
    print(f"  {viz_path2}")
    print("\n完了!")


if __name__ == "__main__":
    main()
