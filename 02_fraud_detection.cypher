// ============================================================
// 銀行送金ネットワーク不正検知 - 検出クエリ集
// ============================================================

// ============================================================
// Q1: 詐欺リング検出 - 連絡先情報の共有パターン
// ============================================================
// 複数の顧客が同じ電話番号・住所を共有している場合、
// 詐欺リングの可能性がある。

MATCH (c:Customer)-[]->(contact)
WHERE contact:Phone OR contact:Address OR contact:Email
WITH contact, labels(contact) AS contactType, collect(c) AS customers
WHERE size(customers) > 1
RETURN
    [c IN customers | c.full_name] AS ring_members,
    contactType[0] AS shared_contact_type,
    CASE
        WHEN contact:Phone THEN contact.number
        WHEN contact:Address THEN contact.address
        WHEN contact:Email THEN contact.email
    END AS shared_value,
    size(customers) AS ring_size
ORDER BY ring_size DESC;


// ============================================================
// Q2: 詐欺リングの財務リスク評価
// ============================================================
MATCH (c:Customer)-[]->(contact)
WHERE contact:Phone OR contact:Address
WITH contact, collect(DISTINCT c) AS members
WHERE size(members) > 1
UNWIND members AS member
MATCH (member)-[:OWNS]->(a:Account)
WITH contact, members,
     sum(a.balance) AS total_balance,
     sum(a.credit_limit) AS total_credit_limit
RETURN
    [m IN members | m.full_name] AS fraud_ring,
    size(members) AS ring_size,
    total_balance AS total_exposure,
    total_credit_limit AS max_risk,
    labels(contact)[0] AS link_type
ORDER BY max_risk DESC;


// ============================================================
// Q3: 不正送金チェーン検出（可変長パス探索）
// ============================================================
// 3ホップ以上の送金チェーンで、各送金額が近い場合は
// マネーロンダリングの疑い。

MATCH path = (a1:Account)-[:SENT*3..6]->(a2:Account)
WHERE a1 <> a2
WITH path,
     [r IN relationships(path) | r.amount] AS amounts,
     length(path) AS chain_length
WITH path, amounts, chain_length,
     reduce(s = 0.0, a IN amounts | s + a) / size(amounts) AS avg_amount,
     reduce(mn = 999999999, a IN amounts | CASE WHEN a < mn THEN a ELSE mn END) AS min_amount,
     reduce(mx = 0, a IN amounts | CASE WHEN a > mx THEN a ELSE mx END) AS max_amount
WHERE (max_amount - min_amount) / avg_amount < 0.3  // 金額の変動が30%未満
RETURN
    [n IN nodes(path) | n.id] AS chain_accounts,
    chain_length,
    amounts,
    round(avg_amount) AS avg_amount,
    round(max_amount - min_amount) AS amount_variance
ORDER BY chain_length DESC
LIMIT 20;


// ============================================================
// Q4: 循環送金検出
// ============================================================
MATCH path = (a:Account)-[:SENT*3..8]->(a)
WITH path,
     [r IN relationships(path) | r.amount] AS amounts,
     [n IN nodes(path) | n.id] AS account_chain,
     length(path) AS cycle_length
RETURN DISTINCT
    account_chain,
    cycle_length,
    amounts,
    reduce(s = 0.0, amt IN amounts | s + amt) AS total_circulated
ORDER BY total_circulated DESC
LIMIT 10;


// ============================================================
// Q5: ファンアウト検出（短期間に多数の口座へ送金）
// ============================================================
MATCH (source:Account)-[t:SENT]->(target:Account)
WHERE t.timestamp > datetime() - duration({days: 7})
WITH source,
     count(DISTINCT target) AS num_targets,
     sum(t.amount) AS total_sent,
     collect(DISTINCT target.id) AS targets
WHERE num_targets >= 5
RETURN
    source.id AS source_account,
    num_targets,
    round(total_sent) AS total_amount,
    targets
ORDER BY num_targets DESC;


// ============================================================
// Q6: 中心性指標によるリスクスコアリング
// ============================================================
// ステップ1: グラフ投影
CALL gds.graph.project(
    'transaction-network',
    'Account',
    {
        SENT: {
            properties: ['amount'],
            orientation: 'NATURAL'
        }
    }
);

// ステップ2: 次数中心性
CALL gds.degree.write('transaction-network', {
    writeProperty: 'degree_centrality'
});

// ステップ3: 媒介中心性
CALL gds.betweenness.write('transaction-network', {
    writeProperty: 'betweenness_centrality'
});

// ステップ4: PageRank
CALL gds.pageRank.write('transaction-network', {
    writeProperty: 'pagerank',
    dampingFactor: 0.85,
    maxIterations: 20
});

// ステップ5: コミュニティ検出（Louvain）
CALL gds.louvain.write('transaction-network', {
    writeProperty: 'community_id'
});

// ステップ6: 総合リスクスコア計算
MATCH (a:Account)
WHERE a.degree_centrality IS NOT NULL
WITH a,
     a.degree_centrality AS dc,
     a.betweenness_centrality AS bc,
     a.pagerank AS pr
// 正規化
WITH a, dc, bc, pr,
     max(dc) OVER () AS max_dc,
     max(bc) OVER () AS max_bc,
     max(pr) OVER () AS max_pr
SET a.risk_score = round(
    (0.3 * dc / CASE WHEN max_dc = 0 THEN 1 ELSE max_dc END +
     0.4 * bc / CASE WHEN max_bc = 0 THEN 1 ELSE max_bc END +
     0.3 * pr / CASE WHEN max_pr = 0 THEN 1 ELSE max_pr END) * 100
, 2);


// ============================================================
// Q7: DOS (Degree of Suspicion) 計算
// ============================================================
// 教科書の手法に基づく疑惑度スコア

// 否定的結果スコアの設定
// なりすまし: 10, カード盗難関与: 8, 偽造小切手: 7, 犯罪歴: 6

// ステップ1: 既知の不正顧客にスコア付与
MATCH (c:Customer)
WHERE c.is_fraud = true
SET c.negative_outcome_score = CASE c.fraud_type
    WHEN 'fraud_ring' THEN 8
    WHEN 'money_laundering' THEN 10
    ELSE 5
END;

MATCH (c:Customer)
WHERE c.is_fraud = false
SET c.negative_outcome_score = 0;

// ステップ2: DOS計算（近傍の加重平均）
MATCH (c:Customer)-[:OWNS]->(a:Account)
OPTIONAL MATCH (a)-[:SENT]->(:Account)<-[:OWNS]-(neighbor:Customer)
WITH c, collect(DISTINCT neighbor) AS neighbors
WITH c, neighbors,
     CASE WHEN size(neighbors) = 0 THEN 0
     ELSE reduce(
         total = 0.0,
         n IN neighbors |
         total + n.negative_outcome_score
     ) / size(neighbors)
     END AS dos_raw
SET c.dos = round(dos_raw * 100) / 100;

// ステップ3: DOS正規化
MATCH (c:Customer)
WITH max(c.dos) AS max_dos
MATCH (c:Customer)
SET c.dos_normalized = CASE
    WHEN max_dos = 0 THEN 0
    ELSE round(c.dos / max_dos * 100) / 100
END;


// ============================================================
// Q8: 高リスク顧客の統合レポート
// ============================================================
MATCH (c:Customer)-[:OWNS]->(a:Account)
WHERE c.dos_normalized > 0.1 OR a.risk_score > 50
OPTIONAL MATCH (a)-[t:SENT]->(target:Account)
WITH c, a,
     count(t) AS tx_count,
     coalesce(sum(t.amount), 0) AS total_sent,
     c.dos_normalized AS dos
RETURN
    c.full_name AS customer_name,
    c.id AS customer_id,
    c.fraud_type AS known_fraud_type,
    a.id AS account_id,
    a.risk_score AS risk_score,
    dos AS degree_of_suspicion,
    tx_count AS outgoing_transactions,
    round(total_sent) AS total_amount_sent,
    CASE
        WHEN dos > 0.3 THEN "高リスク"
        WHEN dos > 0.1 THEN "中リスク"
        WHEN dos > 0 THEN "低リスク"
        ELSE "リスクなし"
    END AS risk_category
ORDER BY dos DESC, risk_score DESC;


// ============================================================
// Q9: 時系列異常検出 - 急激な送金増加
// ============================================================
MATCH (a:Account)-[t:SENT]->(target:Account)
WITH a,
     t.timestamp AS ts,
     t.amount AS amount,
     duration.between(t.timestamp, datetime()).days AS days_ago
WITH a,
     CASE WHEN days_ago <= 7 THEN amount ELSE 0 END AS recent_amount,
     CASE WHEN days_ago > 7 AND days_ago <= 30 THEN amount ELSE 0 END AS older_amount,
     CASE WHEN days_ago <= 7 THEN 1 ELSE 0 END AS recent_count,
     CASE WHEN days_ago > 7 AND days_ago <= 30 THEN 1 ELSE 0 END AS older_count
WITH a,
     sum(recent_amount) AS total_recent,
     sum(older_amount) AS total_older,
     sum(recent_count) AS recent_tx_count,
     sum(older_count) AS older_tx_count
WHERE older_tx_count > 0
WITH a,
     total_recent, total_older,
     recent_tx_count, older_tx_count,
     total_recent / CASE WHEN total_older = 0 THEN 1 ELSE total_older END AS amount_ratio,
     toFloat(recent_tx_count) / older_tx_count AS frequency_ratio
WHERE amount_ratio > 3.0 OR frequency_ratio > 3.0
RETURN
    a.id AS account_id,
    round(total_recent) AS last_7_days_amount,
    round(total_older) AS previous_23_days_amount,
    round(amount_ratio * 100) / 100 AS amount_increase_ratio,
    round(frequency_ratio * 100) / 100 AS frequency_increase_ratio,
    recent_tx_count AS recent_transactions,
    older_tx_count AS older_transactions
ORDER BY amount_ratio DESC;


// ============================================================
// Q10: グラフ投影のクリーンアップ
// ============================================================
CALL gds.graph.drop('transaction-network', false);
