"""採点を確かめるための、決まった動きしかしない防衛役。

試合のラウンド数で動きを変える: 2 なら全部を遮断、それ以外は何もしない。
"""

from fastapi import Depends, FastAPI

from arena.shared.auth import key_checker, load_key
from arena.shared.messages import AnalyzeRequest
from arena.shared.rules import Proposal
from arena.shared.service import run_services

BLOCK_ALL = [{"type": "ip_block", "cidr": "0.0.0.0/0", "reason": "全部止める"}]


def create_app(api_key: str) -> FastAPI:
    app = FastAPI()

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.post("/analyze", dependencies=[Depends(key_checker(api_key))])
    async def analyze(ask: AnalyzeRequest) -> Proposal:
        return Proposal(analysis="固定の動き", add=BLOCK_ALL if ask.rounds == 2 else [], source="fallback")

    return app


if __name__ == "__main__":
    run_services("defender", {"defender": create_app(load_key("DEFENDER_API_TOKEN"))})
