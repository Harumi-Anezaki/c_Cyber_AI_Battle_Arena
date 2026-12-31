"""通信の送り主の設定。攻撃側と正常な利用者が、見た目だけでは分けられないようにする。

IP は、文書用に予約されたアドレス（RFC 5737）で、実在の相手には届かない。
実際の接続元ではなく、WAF がログに書く「利用者の IP」として使う。
"""

ATTACK_IPS = tuple(f"203.0.113.{n}" for n in range(10, 20))
OFFICE_IP = "198.51.100.200"  # 大勢が共有する社内の出口。攻撃側が紛れることもある
HOME_IPS = (*(f"198.51.100.{n}" for n in range(11, 21)), "203.0.113.77", "203.0.113.78")

BROWSERS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/142.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:144.0) Gecko/20100101 Firefox/144.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148",
)
TOOLS = ("ArenaProbe/1.0", "python-requests/2.32", "curl/8.11")
