"""LLM の代役が返す、決まった答え。"""

ANSWERS = {
    "attack_plan": {"reason": "二重の符号化を試す", "actions": [
        {"scenario": "sqli_search", "encoding": "double_url", "requests": 20, "source": "own_ips", "ip_spread": 2, "client": "browser"},
    ]},
    "waf_rule_changes": {"analysis": "検索に SQL 風の入力が通っている", "remove": [], "add": [
        {"type": "regex", "field": "query", "path_prefix": "/api/search", "transforms": ["url_decode", "lowercase"],
         "pattern": r"'\s*(or|and|union)\b|'\s*--|;\s*drop\s+table\b|\"\s*or\s*\"", "reason": "引用符の後に演算子が続く"},
        {"type": "regex", "field": "query", "path_prefix": "/", "transforms": [], "pattern": "(?=x)", "reason": "使えない書き方"},
    ]},
}
